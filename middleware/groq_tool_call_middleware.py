import logging
import re
import time
from collections.abc import Callable, Sequence

from groq import BadRequestError
from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage


logger = logging.getLogger(__name__)
CHANNEL_SUFFIX = "<|channel|>commentary"
MAX_RETRIES = 2
RETRY_DELAY_SECONDS = 0.3


def _is_malformed_tool_call_error(
    error: BadRequestError,
    registered_tool_names: frozenset[str],
) -> bool:
    message = _tool_use_error_message(error)
    if message is None:
        return False

    commentary_match = re.search(r"attempted to call tool '([^']+)'", message)
    if commentary_match is not None:
        name = commentary_match.group(1)
        if (
            name.endswith(CHANNEL_SUFFIX)
            and name.removesuffix(CHANNEL_SUFFIX) in registered_tool_names
        ):
            return True

    schema_match = re.search(
        r"parameters for tool ([\w-]+) did not match schema",
        message,
        re.IGNORECASE,
    )
    return (
        schema_match is not None
        and schema_match.group(1) in registered_tool_names
    )


def _tool_use_error_message(error: BadRequestError) -> str | None:
    body = error.body
    if not isinstance(body, dict):
        return None
    details = body.get("error")
    if not isinstance(details, dict) or details.get("code") != "tool_use_failed":
        return None
    message = details.get("message")
    if (
        not isinstance(message, str)
        or "tool call validation failed" not in message.casefold()
    ):
        return None
    return message


def _is_output_parse_failed_error(error: BadRequestError) -> bool:
    body = error.body
    if not isinstance(body, dict):
        return False
    details = body.get("error")
    return (
        isinstance(details, dict)
        and details.get("code") == "output_parse_failed"
    )


def _is_malformed_json_tool_call_error(
    error: BadRequestError,
    registered_tool_names: frozenset[str],
) -> bool:
    body = error.body
    if not isinstance(body, dict):
        return False
    details = body.get("error")
    if (
        not isinstance(details, dict)
        or details.get("code") != "tool_use_failed"
    ):
        return False
    message = details.get("message")
    failed_generation = details.get("failed_generation")
    if (
        not isinstance(message, str)
        or "failed to parse tool call arguments as json" not in message.casefold()
        or not isinstance(failed_generation, str)
    ):
        return False
    match = re.search(r'"name"\s*:\s*"([^"]+)"', failed_generation)
    return match is not None and match.group(1) in registered_tool_names


def _unregistered_tool_name(error: BadRequestError) -> str | None:
    message = _tool_use_error_message(error)
    if message is None:
        return None
    match = re.search(
        r"attempted to call tool '([^']+)' which was not in request\.tools",
        message,
        re.IGNORECASE,
    )
    return match.group(1) if match is not None else None


def _request_with_tool_name_correction(
    request: ModelRequest,
    invalid_tool_name: str,
    registered_tool_names: frozenset[str],
) -> ModelRequest:
    available_names = ", ".join(sorted(registered_tool_names))
    correction = (
        f"The tool name {invalid_tool_name!r} is not available. "
        f"Use only these exact registered tool names: {available_names}. "
        "Do not invent tool names. If no listed tool applies, answer without "
        "calling a tool."
    )
    return request.override(
        messages=[
            *request.messages,
            HumanMessage(content=f"<system>\n{correction}\n</system>"),
        ],
    )


def _normalize_response(
    response: ModelResponse,
    registered_tool_names: frozenset[str],
) -> ModelResponse:
    normalized_messages = []
    response_changed = False

    for message in response.result:
        if not isinstance(message, AIMessage) or not message.tool_calls:
            normalized_messages.append(message)
            continue

        normalized_tool_calls = []
        message_changed = False
        for tool_call in message.tool_calls:
            name = tool_call["name"]
            if name.endswith(CHANNEL_SUFFIX):
                candidate = name.removesuffix(CHANNEL_SUFFIX)
                if candidate in registered_tool_names:
                    logger.warning(
                        "Removed leaked commentary channel from Groq tool name %r.",
                        name,
                    )
                    normalized_tool_calls.append({**tool_call, "name": candidate})
                    message_changed = True
                    continue
            normalized_tool_calls.append(tool_call)

        if message_changed:
            message = message.model_copy(update={"tool_calls": normalized_tool_calls})
            response_changed = True
        normalized_messages.append(message)

    if not response_changed:
        return response
    return ModelResponse(
        result=normalized_messages,
        structured_response=response.structured_response,
    )


class GroqToolCallRecoveryMiddleware(AgentMiddleware):
    def __init__(self, registered_tool_names: Sequence[str]) -> None:
        self._registered_tool_names = frozenset(registered_tool_names)

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse:
        retry_request = request
        for attempt in range(MAX_RETRIES + 1):
            try:
                return _normalize_response(
                    handler(retry_request),
                    self._registered_tool_names,
                )
            except BadRequestError as error:
                if attempt == MAX_RETRIES:
                    raise

                if _is_malformed_tool_call_error(
                    error,
                    self._registered_tool_names,
                ):
                    retry_request = request
                    logger.warning(
                        "Groq rejected a malformed tool call; retrying model "
                        "request (attempt %d of %d).",
                        attempt + 1,
                        MAX_RETRIES,
                    )
                elif _is_malformed_json_tool_call_error(
                    error,
                    self._registered_tool_names,
                ):
                    retry_request = request
                    logger.warning(
                        "Groq could not parse registered tool call arguments "
                        "as JSON; retrying model request (attempt %d of %d).",
                        attempt + 1,
                        MAX_RETRIES,
                    )
                elif _is_output_parse_failed_error(error):
                    retry_request = request
                    logger.warning(
                        "Groq returned an unparseable generation; retrying "
                        "model request (attempt %d of %d).",
                        attempt + 1,
                        MAX_RETRIES,
                    )
                else:
                    invalid_tool_name = _unregistered_tool_name(error)
                    if invalid_tool_name is None:
                        raise
                    retry_request = _request_with_tool_name_correction(
                        request,
                        invalid_tool_name,
                        self._registered_tool_names,
                    )
                    logger.warning(
                        "Groq rejected unknown tool name %r; retrying with "
                        "registered tool names (attempt %d of %d).",
                        invalid_tool_name,
                        attempt + 1,
                        MAX_RETRIES,
                    )
                time.sleep(RETRY_DELAY_SECONDS * (attempt + 1))
        raise RuntimeError("Groq model retry loop ended without a response.")

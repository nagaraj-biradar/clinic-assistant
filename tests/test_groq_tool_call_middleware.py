import os
import unittest
from unittest.mock import patch

os.environ["GROQ_API_KEY"] = "test"

import httpx
from groq import BadRequestError
from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from middleware.groq_tool_call_middleware import (
    GroqToolCallRecoveryMiddleware,
    _normalize_response,
)


class GroqToolCallRecoveryMiddlewareTests(unittest.TestCase):
    def test_removes_commentary_suffix_from_registered_tool(self) -> None:
        malformed_name = "save_intake_answer<|channel|>commentary"
        response = ModelResponse(
            result=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": malformed_name,
                            "args": {"question_key": "chief_complaint"},
                            "id": "call_1",
                            "type": "tool_call",
                        }
                    ],
                )
            ]
        )

        normalized = _normalize_response(
            response,
            frozenset({"save_intake_answer"}),
        )

        normalized_message = normalized.result[0]
        original_message = response.result[0]
        assert isinstance(normalized_message, AIMessage)
        assert isinstance(original_message, AIMessage)
        self.assertEqual(
            normalized_message.tool_calls[0]["name"],
            "save_intake_answer",
        )
        self.assertEqual(original_message.tool_calls[0]["name"], malformed_name)

    def test_leaves_unknown_malformed_tool_name_unchanged(self) -> None:
        malformed_name = "unknown_tool<|channel|>commentary"
        response = ModelResponse(
            result=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": malformed_name,
                            "args": {},
                            "id": "call_2",
                            "type": "tool_call",
                        }
                    ],
                )
            ]
        )

        normalized = _normalize_response(
            response,
            frozenset({"save_intake_answer"}),
        )

        self.assertIs(normalized, response)
        normalized_message = normalized.result[0]
        assert isinstance(normalized_message, AIMessage)
        self.assertEqual(normalized_message.tool_calls[0]["name"], malformed_name)

    def test_retries_provider_rejection_for_malformed_registered_tool_call(self) -> None:
        error = BadRequestError(
            "Error code: 400",
            response=httpx.Response(
                400,
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
            ),
            body={
                "error": {
                    "message": (
                        "Tool call validation failed: attempted to call tool "
                        "'save_intake_answer<|channel|>commentary' which was not "
                        "in request.tools"
                    ),
                    "code": "tool_use_failed",
                }
            },
        )
        request = ModelRequest(
            model=ChatGroq(model="openai/gpt-oss-20b"),
            messages=[],
        )
        response = ModelResponse(result=[AIMessage(content="Recovered.")])
        calls = 0

        def handler(_: ModelRequest) -> ModelResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise error
            return response

        middleware = GroqToolCallRecoveryMiddleware(["save_intake_answer"])
        with patch("middleware.groq_tool_call_middleware.time.sleep"):
            result = middleware.wrap_model_call(request, handler)

        self.assertIs(result, response)
        self.assertEqual(calls, 2)

    def test_retries_unregistered_tool_name_with_correction(self) -> None:
        error = BadRequestError(
            "Error code: 400",
            response=httpx.Response(
                400,
                request=httpx.Request(
                    "POST",
                    "https://api.groq.com/openai/v1/chat/completions",
                ),
            ),
            body={
                "error": {
                    "message": (
                        "tool call validation failed: attempted to call tool "
                        "'book harass appointment' which was not in request.tools"
                    ),
                    "code": "tool_use_failed",
                    "failed_generation": (
                        "<tool_call><function=book harass appointment>"
                        "<parameter=calendar_id>2</parameter>"
                        "<parameter=reason>Chest pain</parameter>"
                        "</function></tool_call>"
                    ),
                }
            },
        )
        request = ModelRequest(
            model=ChatGroq(model="openai/gpt-oss-20b"),
            messages=[],
            system_message=SystemMessage(content="Clinic assistant."),
        )
        response = ModelResponse(result=[AIMessage(content="Recovered.")])
        routed_requests: list[ModelRequest] = []

        def handler(retry_request: ModelRequest) -> ModelResponse:
            routed_requests.append(retry_request)
            if len(routed_requests) == 1:
                raise error
            return response

        middleware = GroqToolCallRecoveryMiddleware(
            ["book_appointment", "cancel_appointment"],
        )
        with patch("middleware.groq_tool_call_middleware.time.sleep"):
            result = middleware.wrap_model_call(request, handler)

        self.assertIs(result, response)
        self.assertEqual(len(routed_requests), 2)
        self.assertIs(routed_requests[1].system_message, request.system_message)
        self.assertEqual(routed_requests[1].messages[:-1], request.messages)
        correction_message = routed_requests[1].messages[-1]
        self.assertIsInstance(correction_message, HumanMessage)
        self.assertIn("book harass appointment", correction_message.content)
        self.assertIn("book_appointment, cancel_appointment", correction_message.content)

    def test_retries_malformed_parameter_tag_for_registered_tool(self) -> None:
        error = BadRequestError(
            "Error code: 400",
            response=httpx.Response(
                400,
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
            ),
            body={
                "error": {
                    "message": (
                        "tool call validation failed: parameters for tool "
                        "save_intake_answer did not match schema: errors: "
                        "[missing properties: 'user_answer']"
                    ),
                    "code": "tool_use_failed",
                    "failed_generation": (
                        "<tool_call><function=save_intake_answer>"
                        "<parameter=question_key>medications</parameter>"
                        "< parameter=\"user_answer\">No medication</parameter>"
                        "</function></tool_call>"
                    ),
                }
            },
        )
        request = ModelRequest(
            model=ChatGroq(model="openai/gpt-oss-20b"),
            messages=[],
        )
        response = ModelResponse(result=[AIMessage(content="Recovered.")])
        calls = 0

        def handler(_: ModelRequest) -> ModelResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise error
            return response

        middleware = GroqToolCallRecoveryMiddleware(["save_intake_answer"])
        with patch("middleware.groq_tool_call_middleware.time.sleep"):
            result = middleware.wrap_model_call(request, handler)

        self.assertIs(result, response)
        self.assertEqual(calls, 2)

    def test_retries_registered_tool_when_parameter_tag_name_is_malformed(self) -> None:
        error = BadRequestError(
            "Error code: 400",
            response=httpx.Response(
                400,
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
            ),
            body={
                "error": {
                    "message": (
                        "tool call validation failed: parameters for tool "
                        "save_intake_response did not match schema: errors: "
                        "[missing properties: 'question_key']"
                    ),
                    "code": "tool_use_failed",
                    "failed_generation": (
                        "I'm sorry to hear you're dealing with chest pain.\n\n"
                        "<tool_call><function=save_intake_response>"
                        "<question_key>chief_complaint</parameter>"
                        "<parameter=question_text>What is the main reason for your visit?"
                        "</parameter><parameter=user_answer>Chest pain</parameter>"
                        "</function></tool_call>"
                    ),
                }
            },
        )
        request = ModelRequest(
            model=ChatGroq(model="openai/gpt-oss-20b"),
            messages=[],
        )
        response = ModelResponse(result=[AIMessage(content="Recovered.")])
        calls = 0

        def handler(_: ModelRequest) -> ModelResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise error
            return response

        middleware = GroqToolCallRecoveryMiddleware(["save_intake_response"])
        with patch("middleware.groq_tool_call_middleware.time.sleep"):
            result = middleware.wrap_model_call(request, handler)

        self.assertIs(result, response)
        self.assertEqual(calls, 2)

    def test_retries_output_parse_failed_error(self) -> None:
        error = BadRequestError(
            "Error code: 400",
            response=httpx.Response(
                400,
                request=httpx.Request(
                    "POST",
                    "https://api.groq.com/openai/v1/chat/completions",
                ),
            ),
            body={
                "error": {
                    "message": "Parsing failed.",
                    "type": "invalid_request_error",
                    "code": "output_parse_failed",
                    "failed_generation": "",
                }
            },
        )
        request = ModelRequest(
            model=ChatGroq(model="openai/gpt-oss-20b"),
            messages=[HumanMessage(content="Hello")],
        )
        response = ModelResponse(result=[AIMessage(content="Recovered.")])
        calls = 0

        def handler(_: ModelRequest) -> ModelResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise error
            return response

        middleware = GroqToolCallRecoveryMiddleware(["book_appointment"])
        with patch("middleware.groq_tool_call_middleware.time.sleep"):
            result = middleware.wrap_model_call(request, handler)

        self.assertIs(result, response)
        self.assertEqual(calls, 2)

    def test_retries_registered_tool_when_arguments_are_not_json(self) -> None:
        error = BadRequestError(
            "Error code: 400",
            response=httpx.Response(
                400,
                request=httpx.Request(
                    "POST",
                    "https://api.groq.com/openai/v1/chat/completions",
                ),
            ),
            body={
                "error": {
                    "message": "Failed to parse tool call arguments as JSON",
                    "type": "invalid_request_error",
                    "code": "tool_use_failed",
                    "failed_generation": (
                        '{"name": "get_doctors", "arguments": {""}"}'
                    ),
                }
            },
        )
        request = ModelRequest(
            model=ChatGroq(model="openai/gpt-oss-20b"),
            messages=[],
        )
        response = ModelResponse(result=[AIMessage(content="Recovered.")])
        calls = 0

        def handler(_: ModelRequest) -> ModelResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise error
            return response

        middleware = GroqToolCallRecoveryMiddleware(["get_doctors"])
        with patch("middleware.groq_tool_call_middleware.time.sleep"):
            result = middleware.wrap_model_call(request, handler)

        self.assertIs(result, response)
        self.assertEqual(calls, 2)

    def test_does_not_retry_other_bad_requests(self) -> None:
        error = BadRequestError(
            "Error code: 400",
            response=httpx.Response(
                400,
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
            ),
            body={"error": {"message": "Invalid tool schema", "code": "invalid_request_error"}},
        )
        request = ModelRequest(
            model=ChatGroq(model="openai/gpt-oss-20b"),
            messages=[],
        )
        calls = 0

        def handler(_: ModelRequest) -> ModelResponse:
            nonlocal calls
            calls += 1
            raise error

        middleware = GroqToolCallRecoveryMiddleware(["save_intake_answer"])
        with self.assertRaises(BadRequestError):
            middleware.wrap_model_call(request, handler)

        self.assertEqual(calls, 1)


if __name__ == "__main__":
    unittest.main()

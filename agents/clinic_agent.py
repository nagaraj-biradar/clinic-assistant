from langchain.agents import create_agent

from collections.abc import Sequence
from threading import Lock, local
from typing import Any, Literal, NotRequired, TypedDict, cast

from langchain.chat_models import init_chat_model
from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command, GraphOutput

from config.database import get_checkpoint_pool
from config.groq_models import GPT_OSS_MODEL
from middleware import clinic_middlewares
from middleware.groq_tool_call_middleware import GroqToolCallRecoveryMiddleware
from middleware.groq_model_router_middleware import GroqModelRouterMiddleware
from models.user_memory import ClinicUser
from prompts.prompts import SYSTEM_PROMPT
from tools import clinic_tools
from util.token_usage import get_token_usage


class _AgentLocal(local):
    agent: Any | None = None


_agent_local = _AgentLocal()
_checkpointer_setup_lock = Lock()
_checkpointer_setup_complete = False


def _create_agent(checkpointer: PostgresSaver) -> Any:
    return create_agent(
        model=init_chat_model(
            "groq:openai/gpt-oss-20b",
            model_kwargs={"parallel_tool_calls": False},
        ),
        tools=clinic_tools,
        system_prompt=SYSTEM_PROMPT,
        context_schema=ClinicUser,
        middleware=cast(
            Sequence[AgentMiddleware[AgentState[Any], ClinicUser, Any]],
            [
                GroqModelRouterMiddleware(GPT_OSS_MODEL),
                GroqToolCallRecoveryMiddleware([tool.name for tool in clinic_tools]),
                *clinic_middlewares,
            ],
        ),
        checkpointer=checkpointer,
    )


def _get_agent() -> Any:
    global _checkpointer_setup_complete
    if _agent_local.agent is not None:
        return _agent_local.agent

    checkpointer = PostgresSaver(cast(Any, get_checkpoint_pool()))
    with _checkpointer_setup_lock:
        if not _checkpointer_setup_complete:
            checkpointer.setup()
            _checkpointer_setup_complete = True

    _agent_local.agent = _create_agent(checkpointer)
    return _agent_local.agent


class ToolCallResult(TypedDict):
    name: str
    args: dict[str, Any]
    result: str
    status: Literal["success", "error"]


class AgentTurnResult(TypedDict):
    reply: str
    tool_calls: list[ToolCallResult]
    input_tokens: int
    output_tokens: int
    paused: dict[str, Any] | None
    intent: NotRequired[str | None]
    judge_reason: NotRequired[str | None]
    rejected_response: Any | None
    new_response: Any | None


PAUSED_REPLY = (
    "I've sent this to the front desk for a quick check. "
    "I'll reply here as soon as they answer."
)


def build_result(result: GraphOutput[Any]) -> AgentTurnResult:
    # Builds an AgentTurnResult from the GraphOutput returned by the agent's invoke method.
    state = result.value
    if not isinstance(state, dict):
        raise RuntimeError("Agent returned an invalid state.")
    messages = state.get("messages")
    if not isinstance(messages, list) or not messages:
        raise RuntimeError("Agent returned no messages.")

    last_human_index = max(
        (
            index
            for index, message in enumerate(messages)
            if isinstance(message, HumanMessage)
        ),
        default=-1,
    )
    turn_messages = messages[last_human_index + 1 :]
    results_by_call_id = {
        message.tool_call_id: message
        for message in turn_messages
        if isinstance(message, ToolMessage)
    }

    tool_calls: list[ToolCallResult] = []
    for message in turn_messages:
        if not isinstance(message, AIMessage):
            continue
        for tool_call in message.tool_calls:
            call_id = tool_call["id"]
            if call_id is None or call_id not in results_by_call_id:
                continue
            tool_result = results_by_call_id[call_id]
            tool_calls.append(
                {
                    "name": tool_call["name"],
                    "args": tool_call["args"],
                    "result": str(tool_result.content),
                    "status": tool_result.status,
                }
            )

    paused: dict[str, Any] | None = None
    if result.interrupts:
        interrupt_value = result.interrupts[0].value
        action_requests = interrupt_value["action_requests"]
        if not action_requests:
            raise RuntimeError("Approval interrupt contained no action request.")
        action = action_requests[0]
        paused = {"tool_name": action["name"], "args": action["args"]}

    last_message = messages[-1]
    reply = PAUSED_REPLY if paused else str(last_message.content)
    token_usage = get_token_usage(messages)
    guardrail = state.get("guardrail")
    intent = state.get("intent")
    judge_reason = state.get("judge_reason")
    if isinstance(guardrail, dict):
        intent = intent or guardrail.get("intent")
        judge_reason = judge_reason or guardrail.get("reason")

    return {
        "reply": reply,
        "tool_calls": tool_calls,
        "input_tokens": token_usage["input_tokens"],
        "output_tokens": token_usage["output_tokens"],
        "paused": paused,
        "intent": intent if isinstance(intent, str) else None,
        "judge_reason": judge_reason if isinstance(judge_reason, str) else None,
        "rejected_response": state.get("rejected_response"),
        "new_response": state.get("new_response"),
    }


def ask_with_tools(
    question: str,
    clinic_user: ClinicUser,
    thread_id: str,
) -> AgentTurnResult:
    """Return the response and tool calls produced during this turn."""
    result = _get_agent().invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={"configurable": {"thread_id": thread_id}},
        context=clinic_user,
        version="v2",
    )
    return build_result(result)


def resume(
    decision: dict[str, Any],
    clinic_user: ClinicUser,
    thread_id: str,
) -> AgentTurnResult:
    # Resume the agent's execution after a pause, using the provided decision and context.
    result = _get_agent().invoke(
        Command(resume={"decisions": [decision]}),
        config={"configurable": {"thread_id": thread_id}},
        context=clinic_user, # Pass the clinic_user context to ensure the agent has access to the necessary user information during the resume operation
        version="v2", # Use the same version as ask_with_tools to ensure consistent behavior
    )
    return build_result(result)

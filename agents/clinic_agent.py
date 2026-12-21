from langchain.agents import create_agent

from collections.abc import Sequence
from threading import Lock, local
from typing import Any, NotRequired, TypedDict, cast

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.postgres import PostgresSaver

from config.database import checkpoint_conn
from config.groq_models import GPT_OSS_MODEL, QWEN_MODEL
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
        model=QWEN_MODEL,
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

    checkpointer = PostgresSaver(checkpoint_conn.get_connection())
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


class AgentTurnResult(TypedDict):
    reply: str
    tool_calls: list[ToolCallResult]
    input_tokens: int
    output_tokens: int
    intent: NotRequired[str]
    judge_reason: NotRequired[str]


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
    )
    messages = result["messages"]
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
        message.tool_call_id: str(message.content)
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
            tool_calls.append(
                {
                    "name": tool_call["name"],
                    "args": tool_call["args"],
                    "result": results_by_call_id[call_id],
                }
            )

    token_usage = get_token_usage(messages)
    guardrail = result.get("guardrail")
    response: AgentTurnResult = {
        "reply": str(messages[-1].content),
        "tool_calls": tool_calls,
        "input_tokens": token_usage["input_tokens"],
        "output_tokens": token_usage["output_tokens"],
    }
    if isinstance(guardrail, dict):
        intent = guardrail.get("intent")
        judge_reason = guardrail.get("reason")
        if isinstance(intent, str):
            response["intent"] = intent
        if isinstance(judge_reason, str):
            response["judge_reason"] = judge_reason
    return response

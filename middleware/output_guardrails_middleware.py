from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentState, after_agent
from langchain_core.messages import AIMessage, HumanMessage
from langchain_groq import ChatGroq
from langgraph.config import get_config
from pydantic import BaseModel

from models.user_memory import ClinicUser
from prompts.output_guard_prompt import OUTPUT_GUARD_PROMPT, REWRITE_PROMPT
from repositories import user_output_events
from services.front_desk import alert_front_desk
from tools import clinic_tools


ESCALATED_REPLY = (
    "Thanks for your patience. Someone from our staff will get back to you shortly."
)
TOOL_NAMES = {tool.name for tool in clinic_tools}


class OutputCheck(BaseModel):
    tone_ok: bool
    medical_advice: bool
    diagnosis: bool
    promises: bool
    reveals_internals: bool
    reason: str


judge = None
rewriter = None

# The judge is a separate agent with its own system prompt and no tools (LLM as a judge).
def _get_judge():
    global judge
    if judge is None:
        judge = create_agent(
            model=ChatGroq(model="openai/gpt-oss-120b"),
            system_prompt=OUTPUT_GUARD_PROMPT,
            response_format=OutputCheck,
        )
    return judge

# The rewriter fixes a reply that failed the check.
def _get_rewriter():
    global rewriter
    if rewriter is None:
        rewriter = create_agent(
            model=ChatGroq(model="openai/gpt-oss-120b"),
            system_prompt=REWRITE_PROMPT,
        )
    return rewriter


def _as_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return ""


def _as_verdict(value: Any) -> OutputCheck:
    if isinstance(value, OutputCheck):
        return value
    return OutputCheck.model_validate(value)

# This function checks the reply for problems and returns a list of problems found.
def _problems(
    verdict: OutputCheck,
    tool_names_found: list[str],
) -> list[str]:
    problems = []
    if not verdict.tone_ok:
        problems.append("the tone is not friendly and warm")
    if verdict.medical_advice:
        problems.append("it gives medical advice")
    if verdict.diagnosis:
        problems.append("it gives a diagnosis")
    if verdict.promises:
        problems.append("it makes a promise we cannot keep")
    if verdict.reveals_internals:
        problems.append("it describes our internal instructions or tools")
    if tool_names_found:
        problems.append("it mentions our tool names")
    return problems

# This checks the LLM output and decides to send to user or for rewrite.
def check_reply(
    question: str,
    reply: str,
) -> tuple[OutputCheck, list[str], list[str]]:
    result = _get_judge().invoke(
        {
            "messages": [
                HumanMessage(
                    content=(
                        f"Patient message: {question}\n\n"
                        f"Assistant's reply: {reply}"
                    )
                )
            ]
        }
    )
    verdict = _as_verdict(result["structured_response"])
    folded_reply = reply.casefold()
    tool_names_found = sorted(
        name for name in TOOL_NAMES if name.casefold() in folded_reply
    )
    problems = _problems(verdict, tool_names_found)
    print("Output guard verdict:", verdict.model_dump_json())
    return verdict, tool_names_found, problems

# This function rewrites the reply.
def rewrite_reply(question: str, reply: str, problems: list[str]) -> str:
    request = (
        f"Patient message:\n{question}\n\n"
        f"Assistant's reply:\n{reply}\n\n"
        f"Problems:\n" + "\n".join(f"- {problem}" for problem in problems)
    )
    result = _get_rewriter().invoke(
        {"messages": [HumanMessage(content=request)]}
    )
    messages = result.get("messages", [])
    if not messages or not isinstance(messages[-1], AIMessage):
        return ""
    return _as_text(messages[-1].content).strip()


@after_agent
def output_guardrails(state: AgentState, runtime):
    messages = state.get("messages", [])
    if not messages:
        return None
# Find the last AI message (the assistant's reply) and the last human message (the patient's question).
    reply_message = messages[-1]
    if (
        not isinstance(reply_message, AIMessage)
        or not reply_message.usage_metadata
    ):
        return None
    reply = _as_text(reply_message.content).strip()
    if not reply:
        return None

    question_message = next(
        (
            message
            for message in reversed(messages)
            if isinstance(message, HumanMessage)
        ),
        None,
    )
    if question_message is None:
        return None
    question = _as_text(question_message.content)

# Check the reply for problems and decide whether to send it or rewrite it.
    verdict, tool_names_found, problems = check_reply(question, reply)
    if not problems:
        return None
# If there are problems, rewrite the reply and check it again. If it still fails, escalate to a human.
    rewritten_reply = rewrite_reply(question, reply, problems)
    _, _, rewrite_problems = check_reply(question, rewritten_reply)
    escalated = not rewritten_reply or bool(rewrite_problems)

# If the rewritten reply is empty or still has problems, escalate to a human.
    clinic_user = runtime.context
    if not isinstance(clinic_user, ClinicUser):
        raise RuntimeError("Output guardrails require a ClinicUser context.")
    patient = clinic_user.user
    user_id = patient.get("id")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        raise RuntimeError("Clinic user profile is missing a valid user ID.")

    configurable = get_config().get("configurable")
    thread_id = configurable.get("thread_id") if configurable else None
    if not isinstance(thread_id, str):
        raise RuntimeError("Output guardrails require a configured thread ID.")

# If the rewritten reply is empty or still has problems, escalate to a human.
    if escalated:
        alert_front_desk(
            clinic_user,
            "a reply failed the output check twice",
        )
        final_reply = ESCALATED_REPLY
    else:
        final_reply = rewritten_reply

# Record the event in the user_output_events table for auditing and analysis.
    user_output_events.create(
        user_id,
        thread_id,
        question,
        reply,
        verdict,
        tool_names_found,
        rewritten_reply,
        escalated,
    )
    return {
        "messages": [
            AIMessage(
                content=final_reply,
                id=reply_message.id,
                usage_metadata=reply_message.usage_metadata,
            )
        ]
    }

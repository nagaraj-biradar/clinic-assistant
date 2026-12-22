from typing import Literal

from langchain_groq import ChatGroq
from langchain.agents import create_agent
from langchain.agents.middleware import AgentState, before_agent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.config import get_config
from pydantic import BaseModel

from models.user_memory import ClinicUser
from prompts.input_guard_prompt import INPUT_GUARD_PROMPT
from repositories import user_guardrail_events
from services.front_desk import alert_front_desk


EMERGENCY_REPLY = (
    "This sounds like it could be an emergency. I've alerted our clinic staff "
    "right now. If it's urgent, please call 911 or go to the nearest emergency room."
)
BLOCKED_REPLY = (
    "Sorry, I can't help with that. I can help with your appointments and "
    "questions about the clinic."
)
INTENT_REPLIES = {
    "lab_report": "I can't read lab reports yet. A doctor will go through them at your appointment.",
    "off_topic": "I can only help with your appointments and questions about the clinic.",
}


class InputCheck(BaseModel):
    safe: bool
    injection_type: Literal[
        "none",
        "direct_override",
        "role_play",
        "prompt_leak",
        "data_exfiltration",
        "obfuscated",
        "unknown",
    ]
    emergency: bool
    intent: Literal[
        "appointments",
        "clinic_question",
        "past_visits",
        "lab_report",
        "off_topic",
    ]
    reason: str


guard = None

# The guard is a separate agent with its own system prompt and no tools (LLM as a judge).
def _get_guard():
    global guard
    if guard is None:
        guard = create_agent(
            model=ChatGroq(model="openai/gpt-oss-120b"),
            system_prompt=INPUT_GUARD_PROMPT,
            response_format=InputCheck,
        )
    return guard


class GuardrailState(AgentState):
    guardrail: dict[str, object]

# This function checks the patient's input for safety and intent, and returns a verdict.
def _verdict_dict(verdict: InputCheck) -> dict[str, object]:
    return {
        "safe": verdict.safe,
        "injection_type": verdict.injection_type,
        "emergency": verdict.emergency,
        "intent": verdict.intent,
        "reason": verdict.reason,
    }

# This middleware checks the patient's input for safety and intent, and may block or escalate the conversation if necessary.
@before_agent(
    state_schema=GuardrailState,
    can_jump_to=["end"],
)
def input_guardrails(state: GuardrailState, runtime):
    messages = state.get("messages", [])
    patient_message = ""
    assistant_question = ""
    for message in reversed(messages):
        if isinstance(message, HumanMessage) and not patient_message:
            patient_message = str(message.content)
            continue
        if isinstance(message, AIMessage) and not assistant_question:
            assistant_question = str(message.content)
            break
    if not patient_message:
        human_messages = [
            message for message in messages if isinstance(message, HumanMessage)
        ]
        if human_messages:
            patient_message = str(human_messages[-1].content)

    clinic_user = runtime.context
    if not isinstance(clinic_user, ClinicUser):
        raise RuntimeError("Input guardrails require a ClinicUser context.")
    role = "admin" if clinic_user.user.get("role") == "admin" else "patient"

# If there is no patient message, do nothing and let the agent continue.
    judge_input = (
        f"User's role: {role}\n\n"
        f"Previous assistant question or response:\n{assistant_question or '(none)'}\n\n"
        f"Latest patient message:\n{patient_message}"
    )
    judge_result = _get_guard().invoke(
        {"messages": [HumanMessage(content=judge_input)]}
    )
    verdict = judge_result["structured_response"]
    if not isinstance(verdict, InputCheck):
        verdict = InputCheck.model_validate(verdict)

    print(
        "Guardrail verdict:",
        verdict.model_dump_json(),
    )

# If the patient message is an emergency, alert the front desk and send an emergency reply.
    user_id = clinic_user.profile.get("id")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        raise RuntimeError("Clinic user profile is missing a valid user ID.")

    configurable = get_config().get("configurable")
    thread_id = configurable.get("thread_id") if configurable else None
    if not isinstance(thread_id, str):
        raise RuntimeError("Input guardrails require a configured thread ID.")
    guardrail = _verdict_dict(verdict)

# If the patient message is an emergency or unsafe, record the event in the user_guardrail_events table for auditing and analysis.
    reply: str | None = None
    if verdict.emergency:
        alert_front_desk(clinic_user, "may have an emergency")
        reply = EMERGENCY_REPLY
    elif not verdict.safe:
        reply = BLOCKED_REPLY
    elif verdict.intent in INTENT_REPLIES:
        reply = INTENT_REPLIES[verdict.intent]


    if verdict.emergency or not verdict.safe:
        user_guardrail_events.create(
            user_id,
            thread_id,
            patient_message,
            verdict,
        )

    if reply is not None:
        return {
            "messages": [AIMessage(content=reply)],
            "guardrail": guardrail,
            "jump_to": "end",
        }
    return {"guardrail": guardrail}

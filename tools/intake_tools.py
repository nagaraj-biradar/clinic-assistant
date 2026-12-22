import re
from typing import cast

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import HumanMessage
from langchain_core.tools import StructuredTool

from models.user_memory import ClinicUser
from repositories import user_intake
from tools._context import current_thread_id, logged_in_user_id
from tools.errors import ToolError


INTAKE_FIELDS = {
    "chief_complaint",
    "symptom_onset",
    "severity",
    "medications",
    "allergies",
    "past_surgeries_procedures",
    "emergency_contact_name",
    "emergency_contact_phone",
    "appointment_preference",
    "selected_doctor_name",
    "selected_doctor_id",
    "other_notes",
}


def _answer_was_stated_by_patient(
    answer: str,
    runtime: ToolRuntime[ClinicUser],
) -> bool:
    messages = runtime.state.get("messages", [])
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            patient_text = message.content
            if not isinstance(patient_text, str):
                return False
            answer_tokens = re.findall(r"\w+", answer.casefold())
            patient_tokens = re.findall(r"\w+", patient_text.casefold())
            if not answer_tokens:
                return False
            return any(
                patient_tokens[index:index + len(answer_tokens)] == answer_tokens
                for index in range(len(patient_tokens) - len(answer_tokens) + 1)
            )
    return False


@tool
def save_intake_answer(
    question_key: str,
    question_text: str,
    user_answer: str,
    runtime: ToolRuntime[ClinicUser],
) -> str:
    """Save or replace one intake answer for this chat's pending appointment.

    Examples: key "allergies", question "Any allergies?", answer "penicillin";
    key "severity", question "How severe?", answer "6 out of 10".
    """
    question_key = question_key.strip()
    question_text = question_text.strip()
    user_answer = user_answer.strip()
    if question_key not in INTAKE_FIELDS:
        raise ToolError("Not saved: use a supported intake question key.")
    if not question_text or not user_answer:
        return "Not saved: ask the patient and wait for a non-empty answer."
    if not _answer_was_stated_by_patient(user_answer, runtime):
        return (
            "Not saved: that answer is not present in the patient's latest "
            "message. Ask the patient and save only what they actually say."
        )

    user_intake.upsert_pending_answer(
        logged_in_user_id(runtime),
        current_thread_id(runtime),
        question_key,
        question_text,
        user_answer,
    )
    return f"Saved the answer for: {question_text}"


@tool
def get_intake_answers(runtime: ToolRuntime[ClinicUser]) -> str:
    """Get the intake answers saved for this patient in this chat only.

    Example: Call this before asking intake questions to avoid repeating answers
    the patient already gave in this conversation.
    """
    answers = user_intake.get_pending_answers(
        logged_in_user_id(runtime),
        current_thread_id(runtime),
    )
    return "\n".join(
        f"{answer.question_key}: {answer.question} - {answer.answer}"
        for answer in answers
    ) or "No intake answers have been saved for this chat."


_save_intake_answer_function = cast(StructuredTool, save_intake_answer).func

save_intake_response = StructuredTool.from_function(
    func=_save_intake_answer_function,
    name="save_intake_response",
    description=(
        "Compatibility alias for saving one intake answer. "
        "Use the same fields as save_intake_answer."
    ),
    args_schema=save_intake_answer.args_schema,
)

save_intake_description = StructuredTool.from_function(
    func=_save_intake_answer_function,
    name="save_intake_description",
    description=(
        "Compatibility alias for saving one intake answer. "
        "Use the same fields as save_intake_answer."
    ),
    args_schema=save_intake_answer.args_schema,
)

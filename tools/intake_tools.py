from langchain.tools import ToolRuntime, tool

from models.user_memory import ClinicUser
from repositories import user_intake
from tools._context import current_thread_id, logged_in_user_id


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
        raise ValueError("Unsupported intake question key.")
    if not question_text or not user_answer:
        raise ValueError("Intake question text and answer cannot be empty.")

    user_intake.upsert_pending_answer(
        logged_in_user_id(runtime),
        current_thread_id(runtime),
        question_key,
        user_answer,
    )
    return f"Saved the answer for: {question_text}"


@tool
def get_intake_answers(runtime: ToolRuntime[ClinicUser]) -> dict[str, object]:
    """Get the intake answers saved for this patient in this chat only.

    Example: Call this before asking intake questions to avoid repeating answers
    the patient already gave in this conversation.
    """
    return user_intake.get_pending_answers(
        logged_in_user_id(runtime),
        current_thread_id(runtime),
    )

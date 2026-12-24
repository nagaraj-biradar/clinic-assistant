from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from models.user_approval import UserApproval
from models.user_memory import ClinicUser
from repositories import (
    appointments,
    doctor_calendar,
    user_approvals,
    user_chat_messages,
    users,
)
from services.auth import load_clinic_user
from tools.notification_tools import email_subject
from agents.clinic_agent import resume


CLINIC_TZ = ZoneInfo("America/Los_Angeles")
ApprovalDecision = Literal["approve", "edit", "reject"]


class ApprovalNotFound(Exception):
    pass


class AlreadyDecided(Exception):
    pass


class ResumeFailed(Exception):
    pass


def clinic_time(value: datetime) -> str:
    return value.astimezone(CLINIC_TZ).strftime("%Y-%m-%d %I:%M %p %Z")


def approval_details(
    user_id: int,
    tool_name: str,
    args: dict[str, Any],
) -> dict[str, Any] | None:
    if tool_name == "book_appointment":
        calendar_id = args.get("calendar_id")
        reason = args.get("reason")
        if (
            not isinstance(calendar_id, int)
            or isinstance(calendar_id, bool)
            or not isinstance(reason, str)
        ):
            return None
        slot = doctor_calendar.find_slot_details(calendar_id)
        if slot is None:
            return None
        starts_at = slot["starts_at"]
        if not isinstance(starts_at, datetime):
            raise RuntimeError("Calendar returned an invalid slot time.")
        return {
            "doctor_name": slot["doctor_name"],
            "speciality": slot["speciality"],
            "starts_at": starts_at,
            "starts_at_display": clinic_time(starts_at),
            "reason": reason,
        }

    if tool_name == "send_email":
        booking_code = args.get("booking_code")
        if not isinstance(booking_code, str):
            return None
        appointment = appointments.find_details_by_booking_code(
            user_id,
            booking_code,
        )
        if appointment is None:
            return None
        starts_at = appointment["starts_at"]
        if not isinstance(starts_at, datetime):
            raise RuntimeError("Appointment returned an invalid start time.")
        return {
            **appointment,
            "starts_at_display": clinic_time(starts_at),
            "subject": email_subject(booking_code),
        }

    return None


def list_pending() -> list[dict[str, Any]]:
    pending = user_approvals.find_pending()
    return [
        {
            "id": item["id"],
            "patient_name": item["patient_name"],
            "tool_name": item["tool_name"],
            "args": item["args"],
            "details": approval_details(
                item["user_id"],
                item["tool_name"],
                item["args"],
            ),
            "created_at": item["created_at"],
        }
        for item in pending
    ]


def _admin_id(admin: ClinicUser) -> int:
    user_id = admin.user.get("id")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        raise ValueError("Admin profile is missing a valid user ID.")
    if admin.user.get("role") != "admin":
        raise PermissionError("Only the front desk can decide approvals.")
    return user_id


def decide_approval(
    approval_id: int,
    decision: ApprovalDecision,
    args: dict[str, Any] | None,
    reason: str | None,
    admin: ClinicUser,
) -> dict[str, Any]:
    approval: UserApproval | None = user_approvals.find_by_id(approval_id)
    if approval is None:
        raise ApprovalNotFound

    admin_id = _admin_id(admin)
    decision_payload: dict[str, Any]
    edited_args: dict[str, Any] | None = None
    reject_reason: str | None = None
    status: Literal["approved", "edited", "rejected"]

    if decision == "approve":
        status = "approved"
        decision_payload = {"type": "approve"}
    elif decision == "edit":
        if args is None:
            raise ValueError("Edited arguments are required.")
        status = "edited"
        edited_args = {**approval.args, **args}
        decision_payload = {
            "type": "edit",
            "edited_action": {
                "name": approval.tool_name,
                "args": edited_args,
            },
        }
    elif decision == "reject":
        if reason is None or not reason.strip():
            raise ValueError("A rejection reason is required.")
        status = "rejected"
        reject_reason = reason.strip()
        decision_payload = {
            "type": "reject",
            "message": (
                "The clinic's front desk did not approve this. "
                f"Their reason: {reject_reason}"
            ),
        }
    else:
        raise ValueError("Unsupported approval decision.")

    if not user_approvals.decide(
        approval_id,
        status,
        edited_args,
        reject_reason,
        admin_id,
    ):
        raise AlreadyDecided

    try:
        patient = users.find_by_id(approval.user_id)
        if patient is None:
            raise RuntimeError("The patient for this approval no longer exists.")
        patient_context = load_clinic_user(patient)
        result = resume(
            decision_payload,
            patient_context,
            approval.thread_id,
        )
    except Exception as exc:
        print(f"Could not resume approval {approval_id}: {exc}")
        user_approvals.reopen(approval_id)
        raise ResumeFailed from exc

    paused = result.get("paused")
    if paused is not None:
        user_approvals.create(
            approval.user_id,
            approval.thread_id,
            approval.chat_message_id,
            paused["tool_name"],
            paused["args"],
        )
        return {
            "reply": result["reply"],
            "tool_calls": result["tool_calls"],
            "waiting_for_approval": True,
        }

    user_chat_messages.save_answer(
        approval.chat_message_id,
        result["reply"],
        result["input_tokens"],
        result["output_tokens"],
        approval.user_id,
        updated_by=admin_id,
    )
    return {
        "reply": result["reply"],
        "tool_calls": result["tool_calls"],
        "waiting_for_approval": False,
    }

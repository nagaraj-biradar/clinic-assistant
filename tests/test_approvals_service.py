import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from models.user import User
from models.user_approval import UserApproval
from models.user_memory import ClinicUser
from services import approvals


def _approval(tool_name: str = "send_email") -> UserApproval:
    now = datetime.now(timezone.utc)
    args = {"booking_code": "APT-770470"}
    return UserApproval(
        id=12,
        user_id=7,
        thread_id="thread-7",
        chat_message_id=42,
        tool_name=tool_name,
        args=args,
        status="pending",
        edited_args=None,
        reject_reason=None,
        decided_by=None,
        decided_at=None,
        created_at=now,
        created_by=7,
        updated_at=now,
        updated_by=7,
        void_sw=False,
    )


def _user(user_id: int = 7, role: str = "patient") -> User:
    now = datetime.now(timezone.utc)
    return User(
        id=user_id,
        role=role,
        full_name="Example User",
        email="example@example.com",
        phone="555-0100",
        date_of_birth=None,
        insurance_plan_id=None,
        insurance_member_id=None,
        insurance_plan_name=None,
        insurance_plan_accepted=None,
        password_hash="",
        created_at=now,
        created_by=None,
        updated_at=now,
        updated_by=None,
        void_sw=False,
    )


class ApprovalServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.admin = ClinicUser(
            profile={"id": 99, "role": "admin"},
            facts=[],
            notes=[],
            preferences=[],
        )
        self.patient = ClinicUser(
            profile={"id": 7, "role": "patient"},
            facts=[],
            notes=[],
            preferences=[],
        )

    def test_book_details_include_local_display_time_and_reason(self) -> None:
        starts_at = datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc)
        with patch(
            "services.approvals.doctor_calendar.find_slot_details",
            return_value={
                "calendar_id": 45,
                "doctor_name": "Dr. Rao",
                "speciality": "orthopedics",
                "starts_at": starts_at,
            },
        ):
            details = approvals.approval_details(
                7,
                "book_appointment",
                {"calendar_id": 45, "reason": "knee pain"},
            )

        self.assertEqual(details["doctor_name"], "Dr. Rao")
        self.assertEqual(details["speciality"], "orthopedics")
        self.assertEqual(details["starts_at_display"], "2026-12-22 10:30 AM PST")
        self.assertEqual(details["reason"], "knee pain")

    def test_email_details_include_subject(self) -> None:
        starts_at = datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc)
        with patch(
            "services.approvals.appointments.find_details_by_booking_code",
            return_value={
                "booking_code": "APT-770470",
                "doctor_name": "Dr. Rao",
                "speciality": "orthopedics",
                "starts_at": starts_at,
                "reason": "knee pain",
            },
        ):
            details = approvals.approval_details(
                7,
                "send_email",
                {"booking_code": "APT-770470"},
            )

        self.assertEqual(details["subject"], "Your appointment APT-770470")
        self.assertEqual(details["starts_at_display"], "2026-12-22 10:30 AM PST")

    def test_edit_merges_admin_changes_and_saves_reply_as_admin(self) -> None:
        approval = _approval()
        tool_calls = [
            {"name": "send_email", "args": {}, "result": "sent", "status": "success"}
        ]
        with (
            patch("services.approvals.user_approvals.find_by_id", return_value=approval),
            patch("services.approvals.user_approvals.decide", return_value=True),
            patch("services.approvals.users.find_by_id", return_value=_user()),
            patch("services.approvals.load_clinic_user", return_value=self.patient),
            patch(
                "services.approvals.resume",
                return_value={
                    "reply": "Your appointment is confirmed.",
                    "tool_calls": tool_calls,
                    "input_tokens": 10,
                    "output_tokens": 4,
                    "paused": None,
                },
            ) as resume,
            patch("services.approvals.user_chat_messages.save_answer") as save_answer,
        ):
            result = approvals.decide_approval(
                12,
                "edit",
                {"note": "Please bring your knee X-ray."},
                None,
                self.admin,
            )

        self.assertEqual(result["waiting_for_approval"], False)
        self.assertEqual(result["tool_calls"], tool_calls)
        resume.assert_called_once_with(
            {
                "type": "edit",
                "edited_action": {
                    "name": "send_email",
                    "args": {
                        "booking_code": "APT-770470",
                        "note": "Please bring your knee X-ray.",
                    },
                },
            },
            self.patient,
            "thread-7",
        )
        save_answer.assert_called_once_with(
            42,
            "Your appointment is confirmed.",
            10,
            4,
            7,
            updated_by=99,
        )

    def test_resume_failure_reopens_approval(self) -> None:
        with (
            patch("services.approvals.user_approvals.find_by_id", return_value=_approval()),
            patch("services.approvals.user_approvals.decide", return_value=True),
            patch("services.approvals.users.find_by_id", return_value=_user()),
            patch("services.approvals.load_clinic_user", return_value=self.patient),
            patch("services.approvals.resume", side_effect=RuntimeError("model unavailable")),
            patch("services.approvals.user_approvals.reopen") as reopen,
        ):
            with self.assertRaises(approvals.ResumeFailed):
                approvals.decide_approval(
                    12,
                    "approve",
                    None,
                    None,
                    self.admin,
                )

        reopen.assert_called_once_with(12)

    def test_second_pause_creates_approval_for_same_chat_turn(self) -> None:
        approval = _approval()
        tool_calls = [
            {
                "name": "book_appointment",
                "args": {"calendar_id": 45},
                "result": "booked",
                "status": "success",
            }
        ]
        paused = {
            "tool_name": "send_email",
            "args": {"booking_code": "APT-770470"},
        }
        with (
            patch("services.approvals.user_approvals.find_by_id", return_value=approval),
            patch("services.approvals.user_approvals.decide", return_value=True),
            patch("services.approvals.users.find_by_id", return_value=_user()),
            patch("services.approvals.load_clinic_user", return_value=self.patient),
            patch(
                "services.approvals.resume",
                return_value={
                    "reply": "I've sent this to the front desk.",
                    "tool_calls": tool_calls,
                    "paused": paused,
                    "input_tokens": 10,
                    "output_tokens": 4,
                },
            ),
            patch("services.approvals.user_approvals.create") as create,
            patch("services.approvals.user_chat_messages.save_answer") as save_answer,
        ):
            result = approvals.decide_approval(
                12,
                "approve",
                None,
                None,
                self.admin,
            )

        self.assertTrue(result["waiting_for_approval"])
        self.assertEqual(result["tool_calls"], tool_calls)
        create.assert_called_once_with(
            7,
            "thread-7",
            42,
            "send_email",
            {"booking_code": "APT-770470"},
        )
        save_answer.assert_not_called()


if __name__ == "__main__":
    unittest.main()

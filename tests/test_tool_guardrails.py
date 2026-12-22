import os
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, Mock, patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from middleware import output_guardrails_middleware as output_guard
from middleware.tool_errors_middleware import GENERIC_TOOL_ERROR, handle_tool_errors
from models.user_memory import ClinicUser
from repositories import appointments
from tools.admin_tools import get_all_bookings
from tools.doctor_tools import get_open_slots_for_doctor
from tools.errors import ToolError


class ToolErrorMiddlewareTests(unittest.TestCase):
    def setUp(self) -> None:
        self.request = Mock()
        self.request.tool_call = {
            "id": "call-1",
            "name": "get_doctors",
        }

    def test_expected_tool_error_becomes_error_tool_message(self) -> None:
        result = handle_tool_errors.wrap_tool_call(
            self.request,
            Mock(side_effect=ToolError("No doctors were found.")),
        )

        self.assertEqual(result.content, "No doctors were found.")
        self.assertEqual(result.status, "error")
        self.assertEqual(result.tool_call_id, "call-1")

    def test_unexpected_error_is_reported_and_does_not_escape(self) -> None:
        with patch("builtins.print") as print_error:
            result = handle_tool_errors.wrap_tool_call(
                self.request,
                Mock(side_effect=RuntimeError("database unavailable")),
            )

        self.assertEqual(result.content, GENERIC_TOOL_ERROR)
        self.assertEqual(result.status, "error")
        print_error.assert_called_once()

    def test_successful_tool_message_has_success_status(self) -> None:
        result = ToolMessage(
            content="Doctor list",
            tool_call_id="call-1",
            status="error",
        )

        normalized = handle_tool_errors.wrap_tool_call(
            self.request,
            Mock(return_value=result),
        )

        self.assertEqual(normalized.content, "Doctor list")
        self.assertEqual(normalized.status, "success")


class ActionGuardTests(unittest.TestCase):
    def _tool_messages(self, status: str) -> list[object]:
        return [
            HumanMessage(content="Please book that slot."),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "book_appointment",
                        "args": {"calendar_id": 45},
                        "id": "booking-call",
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(
                content="Booking result",
                tool_call_id="booking-call",
                status=status,
            ),
        ]

    def test_claim_requires_successful_matching_tool_in_current_turn(self) -> None:
        reply = "You're booked with Dr. Rao."

        self.assertEqual(
            output_guard.check_actions(reply, self._tool_messages("error")),
            [
                "it says the appointment was booked, but book_appointment did not succeed"
            ],
        )
        self.assertEqual(
            output_guard.check_actions(reply, self._tool_messages("success")),
            [],
        )

    def test_success_from_an_earlier_turn_does_not_validate_current_claim(self) -> None:
        previous_turn = self._tool_messages("success")
        messages = [
            *previous_turn,
            AIMessage(content="That booking is complete."),
            HumanMessage(content="Book another appointment."),
        ]

        problems = output_guard.check_actions(
            "Your appointment is booked.",
            messages,
        )

        self.assertEqual(len(problems), 1)

    def test_successful_unrelated_tool_does_not_validate_booking_claim(self) -> None:
        messages = [
            HumanMessage(content="Please check the doctors."),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_doctors",
                        "args": {},
                        "id": "doctor-call",
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(
                content="Doctor list",
                tool_call_id="doctor-call",
                status="success",
            ),
        ]

        self.assertEqual(
            len(output_guard.check_actions("You're booked.", messages)),
            1,
        )

    def test_model_call_limit_notice_is_replaced_with_friendly_reply(self) -> None:
        state = {
            "messages": [
                HumanMessage(content="Can you help me?"),
                AIMessage(content="Model call limits exceeded: run limit (15/15)"),
            ]
        }

        result = output_guard.output_guardrails.after_agent(state, Mock())

        self.assertEqual(result["messages"][0].content, output_guard.MODEL_LIMIT_REPLY)


class AdminBookingToolTests(unittest.TestCase):
    def test_patient_cannot_list_all_bookings_even_if_they_claim_admin_role(self) -> None:
        runtime = Mock(
            context=ClinicUser(
                profile={"id": 7, "role": "patient"},
                facts=[],
                notes=[],
                preferences=[],
            )
        )
        with patch("tools.admin_tools.appointments.find_all_details") as find_all:
            with self.assertRaisesRegex(ToolError, "Only the front desk"):
                get_all_bookings.func(runtime)

        find_all.assert_not_called()

    def test_admin_lists_all_bookings_with_patient_and_slot_details(self) -> None:
        runtime = Mock(
            context=ClinicUser(
                profile={"id": 1, "role": "admin"},
                facts=[],
                notes=[],
                preferences=[],
            )
        )
        starts_at = datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc)
        with patch(
            "tools.admin_tools.appointments.find_all_details",
            return_value=[
                {
                    "patient_name": "Priya Example",
                    "doctor_name": "Dr. Rao",
                    "starts_at": starts_at,
                    "ends_at": datetime(2026, 12, 22, 19, 0, tzinfo=timezone.utc),
                    "reason": "knee pain",
                    "status": "booked",
                }
            ],
        ):
            result = get_all_bookings.func(runtime)

        self.assertIn("Patient: Priya Example", result)
        self.assertIn("Doctor: Dr. Rao", result)
        self.assertIn("Reason: knee pain", result)
        self.assertIn("Status: booked", result)


class AppointmentRepositoryTests(unittest.TestCase):
    def test_admin_listing_skips_void_rows_and_orders_by_slot(self) -> None:
        starts_at = datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc)
        row = ("Priya Example", "Dr. Rao", starts_at, starts_at, "checkup", "booked")
        with patch("repositories.appointments.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [row]

            results = appointments.find_all_details()

        self.assertEqual(
            results,
            [
                {
                    "patient_name": "Priya Example",
                    "doctor_name": "Dr. Rao",
                    "starts_at": starts_at,
                    "ends_at": starts_at,
                    "reason": "checkup",
                    "status": "booked",
                }
            ],
        )
        query = cursor.execute.call_args.args[0]
        self.assertIn("appointment.void_sw = false", query)
        self.assertIn("ORDER BY calendar.starts_at", query)

    def test_booking_query_rejects_slots_not_in_the_future(self) -> None:
        cursor = MagicMock()
        cursor.fetchone.return_value = None
        connection = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        with (
            patch("repositories.appointments.connection", connection),
            self.assertRaisesRegex(ToolError, "is not available or is in the past"),
        ):
            appointments.create_booking(7, "thread-7", 45, "checkup")

        query = cursor.execute.call_args.args[0]
        self.assertIn("calendar.starts_at > now()", query)


class DoctorToolTests(unittest.TestCase):
    def test_invalid_calendar_date_is_a_tool_error(self) -> None:
        with self.assertRaisesRegex(ToolError, "YYYY-MM-DD"):
            get_open_slots_for_doctor.func(doctor_id=1, date="2026-02-31")

    def test_unknown_doctor_is_a_tool_error(self) -> None:
        with (
            patch("tools.doctor_tools.doctors.find_by_id", return_value=None),
            self.assertRaisesRegex(ToolError, "No doctor with ID 500"),
        ):
            get_open_slots_for_doctor.func(doctor_id=500, date="2026-12-22")


if __name__ == "__main__":
    unittest.main()

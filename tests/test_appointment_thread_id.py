from datetime import datetime, timedelta
import unittest
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from repositories import appointments


class AppointmentThreadIdTests(unittest.TestCase):
    def test_create_booking_stores_chat_thread_id_on_appointment(self) -> None:
        clinic_tz = ZoneInfo("America/Los_Angeles")
        starts_at = datetime.now(clinic_tz) + timedelta(days=1)
        ends_at = starts_at + timedelta(minutes=30)

        cursor = MagicMock()
        cursor.fetchone.side_effect = [
            (42, 7, "Dr. Example", starts_at, ends_at),
            (42,),
            (99, "APT-000099"),
        ]
        cursor.fetchall.return_value = []

        database = MagicMock()
        database.cursor.return_value.__enter__.return_value = cursor

        with (
            patch("repositories.appointments.connection", database),
            patch("repositories.appointments.user_intake.link_pending_to_appointment"),
            patch("repositories.appointments.user_visits.save_user_visit"),
        ):
            result = appointments.create_booking(
                user_id=2,
                thread_id="chat-thread-123",
                calendar_id=42,
                reason="chest pain",
            )

        insert_call = next(
            call
            for call in cursor.execute.call_args_list
            if "INSERT INTO user_appointments" in call.args[0]
        )
        insert_sql, insert_params = insert_call.args
        self.assertIn("intake_thread_id", insert_sql)
        self.assertEqual(insert_params, (2, 42, "chest pain", "chat-thread-123", 2, 2))
        self.assertEqual(result.id, 99)


if __name__ == "__main__":
    unittest.main()

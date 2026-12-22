import os
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from tools import notification_tools


class NotificationToolTests(unittest.TestCase):
    def test_send_email_records_admin_note_in_body(self) -> None:
        appointment = Mock(
            id=31,
            booking_code="APT-770470",
            doctor_name="Dr. Rao",
            starts_at=datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc),
            ends_at=datetime(2026, 12, 22, 19, 0, tzinfo=timezone.utc),
            reason="knee pain",
        )
        runtime = Mock()
        runtime.context.user = {"email": "priya@example.com"}

        with (
            patch("tools.notification_tools.logged_in_user_id", return_value=7),
            patch(
                "tools.notification_tools.appointments.find_booked_for_user",
                return_value=appointment,
            ),
            patch("tools.notification_tools.sent_emails.create") as create_email,
            patch("builtins.print"),
        ):
            result = notification_tools.send_email.func(
                "APT-770470",
                runtime,
                "Please bring your knee X-ray.",
            )

        self.assertIn("Confirmation email recorded", result)
        self.assertEqual(create_email.call_args.args[3], "Your appointment APT-770470")
        self.assertIn(
            "Note from the clinic: Please bring your knee X-ray.",
            create_email.call_args.args[4],
        )


if __name__ == "__main__":
    unittest.main()

import unittest
from datetime import datetime, timezone

from models.clinic_operations import PastVisit
from tools.visit_tools import _format_visit


class VisitToolFormattingTests(unittest.TestCase):
    def test_formats_database_timestamp_in_clinic_timezone(self) -> None:
        visit = PastVisit(
            id=1,
            appointment_id=2,
            summary="Follow-up",
            updated_at=datetime(2026, 1, 15, 20, tzinfo=timezone.utc),
            booking_code="APT-123456",
            reason="Checkup",
            doctor_name="Dr. Example",
            starts_at=datetime(2026, 1, 15, 20, tzinfo=timezone.utc),
            ends_at=datetime(2026, 1, 15, 20, 30, tzinfo=timezone.utc),
        )

        formatted = _format_visit(visit)

        self.assertIn("Thursday, January 15, 2026 at 12:00 PM PST", formatted)


if __name__ == "__main__":
    unittest.main()

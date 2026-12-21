import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from models.user_output_event import UserOutputEvent
from repositories import user_output_events


class OutputGuardrailRepositoryTests(unittest.TestCase):
    def test_create_saves_verdict_and_audit_user(self) -> None:
        now = datetime.now(timezone.utc)
        row = (
            19,
            7,
            "thread-7",
            "What should I take?",
            "Take Advil.",
            True,
            True,
            False,
            False,
            False,
            "book_appointment",
            "Gives a medication dose.",
            "A doctor can discuss medication.",
            False,
            now,
            7,
            now,
            7,
            False,
        )
        verdict = {
            "tone_ok": True,
            "medical_advice": True,
            "diagnosis": False,
            "promises": False,
            "reveals_internals": False,
            "reason": "Gives a medication dose.",
        }
        with patch("repositories.user_output_events.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = row

            result = user_output_events.create(
                7,
                "thread-7",
                "What should I take?",
                "Take Advil.",
                SimpleNamespace(**verdict),
                ["book_appointment"],
                "A doctor can discuss medication.",
                False,
            )

        self.assertEqual(result, UserOutputEvent(*row))
        parameters = cursor.execute.call_args.args[1]
        self.assertEqual(parameters[9], "book_appointment")
        self.assertEqual(parameters[-2:], (7, 7))
        self.assertIn("INSERT INTO user_output_events", cursor.execute.call_args.args[0])


if __name__ == "__main__":
    unittest.main()

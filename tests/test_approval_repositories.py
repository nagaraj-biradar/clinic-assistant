import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from psycopg.types.json import Jsonb

from models.user_approval import UserApproval
from repositories import user_approvals


class ApprovalRepositoryTests(unittest.TestCase):
    def test_create_stores_json_args_and_patient_audit_user(self) -> None:
        now = datetime.now(timezone.utc)
        row = (
            12,
            7,
            "thread-7",
            42,
            "book_appointment",
            {"calendar_id": 45, "reason": "knee pain"},
            "pending",
            None,
            None,
            None,
            None,
            now,
            7,
            now,
            7,
            False,
        )
        args = {"calendar_id": 45, "reason": "knee pain"}
        with patch("repositories.user_approvals.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = row

            result = user_approvals.create(
                7,
                "thread-7",
                42,
                "book_appointment",
                args,
            )

        self.assertEqual(result, UserApproval(*row))
        parameters = cursor.execute.call_args.args[1]
        self.assertIsInstance(parameters[4], Jsonb)
        self.assertEqual(parameters[4].obj, args)
        self.assertEqual(parameters[-2:], (7, 7))

    def test_decide_updates_only_a_still_pending_approval(self) -> None:
        with patch("repositories.user_approvals.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = (12,)

            updated = user_approvals.decide(
                12,
                "edited",
                {"calendar_id": 45, "reason": "knee pain"},
                None,
                99,
            )

        self.assertTrue(updated)
        query = cursor.execute.call_args.args[0]
        self.assertIn("AND status = 'pending'", query)
        self.assertIn("AND void_sw = false", query)
        parameters = cursor.execute.call_args.args[1]
        self.assertEqual(parameters[0], "edited")
        self.assertEqual(parameters[-2:], (99, 12))

    def test_waiting_depends_on_unanswered_chat_message(self) -> None:
        with patch("repositories.user_approvals.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = (True,)

            result = user_approvals.is_waiting("thread-7")

        self.assertTrue(result)
        query = cursor.execute.call_args.args[0]
        self.assertIn("message.ai_answer IS NULL", query)
        self.assertNotIn("approval.status = 'pending'", query)

    def test_find_pending_includes_patient_name_and_oldest_first(self) -> None:
        now = datetime.now(timezone.utc)
        with patch("repositories.user_approvals.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [
                (12, 7, "Priya Example", "book_appointment", {"calendar_id": 45}, now)
            ]

            pending = user_approvals.find_pending()

        self.assertEqual(
            pending,
            [
                {
                    "id": 12,
                    "user_id": 7,
                    "patient_name": "Priya Example",
                    "tool_name": "book_appointment",
                    "args": {"calendar_id": 45},
                    "created_at": now,
                }
            ],
        )
        query = cursor.execute.call_args.args[0]
        self.assertIn("ORDER BY approval.created_at", query)
        self.assertIn("approval.status = 'pending'", query)

    def test_find_pending_by_thread_returns_active_pending_approval(self) -> None:
        now = datetime.now(timezone.utc)
        row = (
            12,
            7,
            "thread-7",
            42,
            "book_appointment",
            {"calendar_id": 45, "reason": "knee pain"},
            "pending",
            None,
            None,
            None,
            None,
            now,
            7,
            now,
            7,
            False,
        )
        with patch("repositories.user_approvals.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = row

            pending = user_approvals.find_pending_by_thread("thread-7")

        self.assertEqual(pending, UserApproval(*row))
        query = cursor.execute.call_args.args[0]
        self.assertIn("thread_id = %s", query)
        self.assertIn("status = 'pending'", query)
        self.assertIn("void_sw = false", query)
        self.assertEqual(cursor.execute.call_args.args[1], ("thread-7",))

    def test_find_pending_by_thread_returns_none_when_no_pending_row_exists(self) -> None:
        with patch("repositories.user_approvals.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = None

            pending = user_approvals.find_pending_by_thread("thread-7")

        self.assertIsNone(pending)

    def test_reopen_clears_decision_fields(self) -> None:
        with patch("repositories.user_approvals.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.rowcount = 1

            user_approvals.reopen(12)

        query = cursor.execute.call_args.args[0]
        self.assertIn("status = 'pending'", query)
        self.assertIn("edited_args = NULL", query)
        self.assertIn("reject_reason = NULL", query)
        self.assertIn("decided_by = NULL", query)
        self.assertIn("decided_at = NULL", query)


if __name__ == "__main__":
    unittest.main()

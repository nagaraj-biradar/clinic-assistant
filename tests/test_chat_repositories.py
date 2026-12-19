import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from models.user_chat import UserChat
from models.user_chat_message import UserChatMessage
from repositories import user_chat_messages, user_chats


class ChatRepositoryTests(unittest.TestCase):
    def test_find_by_user_filters_user_and_orders_newest_first(self) -> None:
        now = datetime.now(timezone.utc)
        row = (31, 7, "thread-1", "Clinic Visit", now, 7, now, 7, False)
        with patch("repositories.user_chats.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [row]

            result = user_chats.find_by_user(7)

        self.assertEqual(result, [UserChat(*row)])
        query = cursor.execute.call_args.args[0]
        self.assertIn("WHERE user_id = %s AND void_sw = false", query)
        self.assertIn("ORDER BY updated_at DESC", query)

    def test_find_by_thread_requires_matching_user(self) -> None:
        now = datetime.now(timezone.utc)
        row = (31, 7, "thread-1", "Clinic Visit", now, 7, now, 7, False)
        with patch("repositories.user_chats.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = row

            result = user_chats.find_by_thread(7, "thread-1")

        self.assertEqual(result, UserChat(*row))
        query = cursor.execute.call_args.args[0]
        self.assertIn("WHERE user_id = %s AND thread_id = %s", query)
        self.assertIn("AND void_sw = false", query)

    def test_find_by_chat_orders_messages_by_sent_time_then_id(self) -> None:
        now = datetime.now(timezone.utc)
        row = (
            42,
            31,
            "Question",
            "Answer",
            now,
            now,
            20,
            10,
            now,
            7,
            now,
            7,
            False,
        )
        with patch("repositories.user_chat_messages.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [row]

            result = user_chat_messages.find_by_chat(31)

        self.assertEqual(result, [UserChatMessage(*row)])
        query = cursor.execute.call_args.args[0]
        self.assertIn("WHERE chat_id = %s AND void_sw = false", query)
        self.assertIn("ORDER BY message_sent_at, id", query)

    def test_chat_save_refreshes_a_conflicting_active_thread(self) -> None:
        now = datetime.now(timezone.utc)
        row = (31, 7, "thread-1", None, now, 7, now, 7, False)
        with patch("repositories.user_chats.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = row

            result = user_chats.save(7, "thread-1")

        self.assertEqual(result, UserChat(*row))
        query = cursor.execute.call_args.args[0]
        self.assertIn("ON CONFLICT (thread_id) WHERE NOT void_sw", query)
        self.assertIn("updated_at = now()", query)
        self.assertIn("updated_by = EXCLUDED.updated_by", query)

    def test_answer_update_saves_usage_and_audit_fields(self) -> None:
        now = datetime.now(timezone.utc)
        row = (
            42,
            31,
            "Question",
            "Answer",
            now,
            now,
            20,
            10,
            now,
            7,
            now,
            7,
            False,
        )
        with patch("repositories.user_chat_messages.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = row

            result = user_chat_messages.save_answer(42, "Answer", 20, 10, 7)

        self.assertEqual(result, UserChatMessage(*row))
        query = cursor.execute.call_args.args[0]
        self.assertIn("response_recvd_at = now()", query)
        self.assertIn("updated_at = now()", query)
        self.assertIn("updated_by = %s", query)

    def test_title_update_sets_audit_fields(self) -> None:
        now = datetime.now(timezone.utc)
        row = (31, 7, "thread-1", "Clinic Visit", now, 7, now, 7, False)
        with patch("repositories.user_chats.connection") as connection:
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = row

            result = user_chats.save_title(31, "Clinic Visit", 7)

        self.assertEqual(result, UserChat(*row))
        query = cursor.execute.call_args.args[0]
        self.assertIn("SET title = %s, updated_at = now(), updated_by = %s", query)


if __name__ == "__main__":
    unittest.main()

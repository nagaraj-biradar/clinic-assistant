import os
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, call, patch

import httpx
from groq import RateLimitError

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain_core.messages import AIMessage

from models.user_chat import UserChat
from models.user_chat_message import UserChatMessage
from models.user_memory import ClinicUser
from services.chats import ask_and_save, generate_title
from util.redact import redact


def _chat(title: str | None = None) -> UserChat:
    now = datetime.now(timezone.utc)
    return UserChat(
        id=31,
        user_id=7,
        thread_id="thread-1",
        title=title,
        created_at=now,
        created_by=7,
        updated_at=now,
        updated_by=7,
        void_sw=False,
    )


def _message() -> UserChatMessage:
    now = datetime.now(timezone.utc)
    return UserChatMessage(
        id=42,
        chat_id=31,
        question="Which doctors are available?",
        ai_answer=None,
        message_sent_at=now,
        response_recvd_at=None,
        input_tokens=None,
        output_tokens=None,
        created_at=now,
        created_by=7,
        updated_at=now,
        updated_by=7,
        void_sw=False,
    )


class ChatServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clinic_user = ClinicUser(
            profile={"id": 7},
            facts=[],
            notes=[],
            preferences=[],
        )
        self.waiting_patch = patch(
            "services.chats.user_approvals.is_waiting",
            return_value=False,
        )
        self.waiting_patch.start()
        self.addCleanup(self.waiting_patch.stop)

    def test_redacts_ssn_before_saving_and_asking(self) -> None:
        self.assertEqual(
            redact("My SSN is 123-45-6789."),
            "My SSN is [REDACTED SSN].",
        )

    def test_redacts_ssn_at_start_of_ask_and_save(self) -> None:
        with (
            patch("services.chats.user_chats.save", return_value=_chat()),
            patch(
                "services.chats.user_chat_messages.create",
                return_value=_message(),
            ) as create_message,
            patch(
                "services.chats.ask_with_tools",
                return_value={
                    "reply": "Understood.",
                    "tool_calls": [],
                    "input_tokens": 20,
                    "output_tokens": 10,
                },
            ) as ask,
            patch("services.chats.user_chat_messages.save_answer"),
            patch("services.chats.generate_title", return_value="Clinic Conversation"),
            patch("services.chats.user_chats.save_title"),
        ):
            ask_and_save(
                "My SSN is 123-45-6789",
                self.clinic_user,
                "thread-1",
            )

        create_message.assert_called_once_with(
            31,
            "My SSN is [REDACTED SSN]",
            7,
        )
        ask.assert_called_once_with(
            "My SSN is [REDACTED SSN]",
            self.clinic_user,
            "thread-1",
        )

    def test_fixed_reply_with_zero_tokens_does_not_generate_title(self) -> None:
        with (
            patch("services.chats.user_chats.save", return_value=_chat()),
            patch(
                "services.chats.user_chat_messages.create",
                return_value=_message(),
            ),
            patch(
                "services.chats.ask_with_tools",
                return_value={
                    "reply": "I can only help with clinic appointments.",
                    "tool_calls": [],
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "intent": "off_topic",
                    "judge_reason": "The message asks for unrelated information.",
                },
            ),
            patch("services.chats.user_chat_messages.save_answer"),
            patch("services.chats.generate_title") as generate_title,
            patch("services.chats.user_chats.save_title") as save_title,
        ):
            result = ask_and_save("Capital of France?", self.clinic_user, "thread-1")

        generate_title.assert_not_called()
        save_title.assert_not_called()
        self.assertEqual(result["intent"], "off_topic")
        self.assertIn("unrelated", result["judge_reason"])
        self.assertFalse(result["waiting_for_approval"])

    def test_saves_question_before_call_and_title_after_answer(self) -> None:
        sequence = Mock()
        with (
            patch("services.chats.user_chats.save", return_value=_chat()) as save_chat,
            patch(
                "services.chats.user_chat_messages.create",
                return_value=_message(),
            ) as create_message,
            patch(
                "services.chats.ask_with_tools",
                return_value={
                    "reply": "Dr. Example is available.",
                    "tool_calls": [],
                    "input_tokens": 20,
                    "output_tokens": 10,
                },
            ) as ask,
            patch("services.chats.user_chat_messages.save_answer") as save_answer,
            patch(
                "services.chats.generate_title",
                return_value="Finding An Available Doctor",
            ) as generate_title,
            patch("services.chats.user_chats.save_title") as save_title,
        ):
            sequence.attach_mock(save_chat, "save_chat")
            sequence.attach_mock(create_message, "create_message")
            sequence.attach_mock(ask, "ask")
            sequence.attach_mock(save_answer, "save_answer")
            sequence.attach_mock(generate_title, "generate_title")
            sequence.attach_mock(save_title, "save_title")

            result = ask_and_save(
                "Which doctors are available?",
                self.clinic_user,
                "thread-1",
            )

        self.assertEqual(
            result,
            {
                "reply": "Dr. Example is available.",
                "tool_calls": [],
                "waiting_for_approval": False,
            },
        )
        self.assertEqual(
            sequence.mock_calls,
            [
                call.save_chat(7, "thread-1"),
                call.create_message(31, "Which doctors are available?", 7),
                call.ask("Which doctors are available?", self.clinic_user, "thread-1"),
                call.save_answer(42, "Dr. Example is available.", 20, 10, 7),
                call.generate_title("Which doctors are available?"),
                call.save_title(31, "Finding An Available Doctor", 7),
            ],
        )

    def test_keeps_question_if_agent_call_fails(self) -> None:
        with (
            patch("services.chats.user_chats.save", return_value=_chat()),
            patch(
                "services.chats.user_chat_messages.create",
                return_value=_message(),
            ) as create_message,
            patch(
                "services.chats.ask_with_tools",
                side_effect=RuntimeError("model unavailable"),
            ),
            patch("services.chats.user_chat_messages.save_answer") as save_answer,
            patch("services.chats.generate_title") as generate_title,
        ):
            with self.assertRaisesRegex(RuntimeError, "model unavailable"):
                ask_and_save("Question", self.clinic_user, "thread-1")

        create_message.assert_called_once()
        save_answer.assert_not_called()
        generate_title.assert_not_called()

    def test_waiting_approval_stops_new_message_without_saving_it(self) -> None:
        with (
            patch("services.chats.user_approvals.is_waiting", return_value=True),
            patch("services.chats.user_chats.save") as save_chat,
            patch("services.chats.user_chat_messages.create") as create_message,
            patch("services.chats.ask_with_tools") as ask,
        ):
            result = ask_and_save("Another question", self.clinic_user, "thread-1")

        self.assertTrue(result["waiting_for_approval"])
        self.assertEqual(
            result["reply"],
            "We're still waiting on the front desk. I'll reply here as soon as they answer.",
        )
        save_chat.assert_not_called()
        create_message.assert_not_called()
        ask.assert_not_called()

    def test_paused_result_creates_approval_without_saving_answer(self) -> None:
        with (
            patch("services.chats.user_chats.save", return_value=_chat()),
            patch(
                "services.chats.user_chat_messages.create",
                return_value=_message(),
            ) as create_message,
            patch(
                "services.chats.ask_with_tools",
                return_value={
                    "reply": "I've sent this to the front desk.",
                    "tool_calls": [],
                    "input_tokens": 20,
                    "output_tokens": 5,
                    "paused": {
                        "tool_name": "book_appointment",
                        "args": {"calendar_id": 42, "reason": "knee pain"},
                    },
                },
            ),
            patch("services.chats.user_approvals.create") as create_approval,
            patch("services.chats.user_chat_messages.save_answer") as save_answer,
            patch("services.chats.generate_title") as generate_title,
        ):
            result = ask_and_save("Book that slot", self.clinic_user, "thread-1")

        create_approval.assert_called_once_with(
            7,
            "thread-1",
            42,
            "book_appointment",
            {"calendar_id": 42, "reason": "knee pain"},
        )
        create_message.assert_called_once()
        save_answer.assert_not_called()
        generate_title.assert_not_called()
        self.assertTrue(result["waiting_for_approval"])

    def test_title_has_between_three_and_six_words(self) -> None:
        model = Mock()
        model.invoke.return_value = AIMessage(content="Knee Pain")
        with patch("services.chats.QWEN_MODEL", model):
            title = generate_title("I have knee pain")

        self.assertEqual(title, "Knee Pain Visit")
        self.assertGreaterEqual(len(title.split()), 3)
        self.assertLessEqual(len(title.split()), 6)

    def test_title_generation_routes_rate_limit_to_fallback_model(self) -> None:
        rate_limit_error = RateLimitError(
            "Error code: 429",
            response=httpx.Response(
                429,
                request=httpx.Request(
                    "POST",
                    "https://api.groq.com/openai/v1/chat/completions",
                ),
            ),
            body={"error": {"message": "Rate limit exceeded"}},
        )
        primary_model = Mock()
        primary_model.invoke.side_effect = rate_limit_error
        fallback_model = Mock()
        fallback_model.invoke.return_value = AIMessage(
            content="Knee Pain Appointment"
        )

        with (
            patch("services.chats.QWEN_MODEL", primary_model),
            patch("services.chats.GPT_OSS_MODEL", fallback_model),
        ):
            title = generate_title("I have knee pain")

        self.assertEqual(title, "Knee Pain Appointment")
        primary_model.invoke.assert_called_once()
        fallback_model.invoke.assert_called_once()


if __name__ == "__main__":
    unittest.main()

import os
import unittest
from datetime import datetime, timezone
from uuid import UUID
from unittest.mock import patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from fastapi.testclient import TestClient

import api
from models.user import User
from models.user_chat import UserChat
from models.user_chat_message import UserChatMessage
from models.user_memory import ClinicUser


def _user() -> User:
    now = datetime.now(timezone.utc)
    return User(
        id=7,
        role="patient",
        full_name="Priya Example",
        email="priya@example.com",
        phone="555-0100",
        date_of_birth=None,
        insurance_plan_id=None,
        insurance_member_id="private-member-id",
        insurance_plan_name=None,
        insurance_plan_accepted=None,
        password_hash="never-return-this",
        created_at=now,
        created_by=None,
        updated_at=now,
        updated_by=None,
        void_sw=False,
    )


def _clinic_user() -> ClinicUser:
    return ClinicUser(profile={"id": 7, "full_name": "Priya Example"}, facts=[], notes=[], preferences=[])


class ClinicApiTests(unittest.TestCase):
    def setUp(self) -> None:
        api.sessions.clear()
        self.client = TestClient(api.app)

    def test_login_returns_safe_user_data_and_creates_session(self) -> None:
        user = _user()
        clinic_user = _clinic_user()
        with (
            patch("api.check_login", return_value=user) as check_login,
            patch("api.load_clinic_user", return_value=clinic_user),
            patch("api.secrets.token_urlsafe", return_value="session-token"),
            patch("api.uuid4", return_value=UUID("12345678-1234-5678-1234-567812345678")),
        ):
            response = self.client.post(
                "/login",
                json={"email": "priya@example.com", "password": "clinicdemo"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "token": "session-token",
                "thread_id": "12345678-1234-5678-1234-567812345678",
                "user": {
                    "id": 7,
                    "full_name": "Priya Example",
                    "email": "priya@example.com",
                    "role": "patient",
                },
            },
        )
        self.assertEqual(check_login.call_args.args, ("priya@example.com", "clinicdemo"))
        self.assertEqual(
            api.sessions["session-token"],
            {
                "clinic_user": clinic_user,
                "thread_id": "12345678-1234-5678-1234-567812345678",
            },
        )

    def test_login_rejects_bad_credentials_with_generic_message(self) -> None:
        with patch("api.check_login", return_value=None):
            response = self.client.post(
                "/login",
                json={"email": "priya@example.com", "password": "wrong"},
            )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid email or password")

    def test_chat_requires_a_valid_bearer_token(self) -> None:
        response = self.client.post("/chat", json={"message": "Hello"})

        self.assertEqual(response.status_code, 401)

        response = self.client.post(
            "/chat",
            headers={"Authorization": "Bearer unknown"},
            json={"message": "Hello"},
        )
        self.assertEqual(response.status_code, 401)

    def test_chat_rejects_empty_message(self) -> None:
        api.sessions["valid-token"] = {
            "clinic_user": _clinic_user(),
            "thread_id": "thread-1",
        }
        with patch("api.ask_and_save") as ask:
            response = self.client.post(
                "/chat",
                headers={"Authorization": "Bearer valid-token"},
                json={"message": "  "},
            )

        self.assertEqual(response.status_code, 400)
        ask.assert_not_called()

    def test_chat_returns_agent_reply_and_tool_calls_on_same_thread(self) -> None:
        clinic_user = _clinic_user()
        api.sessions["valid-token"] = {
            "clinic_user": clinic_user,
            "thread_id": "thread-1",
        }
        with patch(
            "api.ask_and_save",
            side_effect=[
                {"reply": "Doctors are available.", "tool_calls": [{"name": "get_doctors", "args": {}, "result": "Dr. Example"}]},
                {"reply": "Your name is Priya.", "tool_calls": []},
            ],
        ) as ask:
            first = self.client.post(
                "/chat",
                headers={"Authorization": "Bearer valid-token"},
                json={"message": "Which doctors do you have?"},
            )
            second = self.client.post(
                "/chat",
                headers={"Authorization": "Bearer valid-token"},
                json={"message": "What is my name?"},
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["tool_calls"][0]["name"], "get_doctors")
        self.assertEqual(
            second.json(),
            {"reply": "Your name is Priya.", "tool_calls": []},
        )
        self.assertEqual(
            [call.args[2] for call in ask.call_args_list],
            ["thread-1", "thread-1"],
        )

    def test_start_chat_creates_new_thread_in_session_without_saving_chat(self) -> None:
        api.sessions["valid-token"] = {
            "clinic_user": _clinic_user(),
            "thread_id": "old-thread",
        }
        with (
            patch("api.uuid4", return_value=UUID("12345678-1234-5678-1234-567812345678")),
            patch("api.user_chats.save") as save_chat,
        ):
            response = self.client.post(
                "/chats",
                headers={"Authorization": "Bearer valid-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"thread_id": "12345678-1234-5678-1234-567812345678"},
        )
        self.assertEqual(
            api.sessions["valid-token"]["thread_id"],
            "12345678-1234-5678-1234-567812345678",
        )
        save_chat.assert_not_called()

    def test_list_chats_uses_logged_in_user_only(self) -> None:
        now = datetime.now(timezone.utc)
        chat = UserChat(
            id=31,
            user_id=7,
            thread_id="thread-1",
            title="Clinic Visit",
            created_at=now,
            created_by=7,
            updated_at=now,
            updated_by=7,
            void_sw=False,
        )
        api.sessions["valid-token"] = {
            "clinic_user": _clinic_user(),
            "thread_id": "thread-1",
        }
        with patch("api.user_chats.find_by_user", return_value=[chat]) as find:
            response = self.client.get(
                "/chats",
                headers={"Authorization": "Bearer valid-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["thread_id"], "thread-1")
        self.assertEqual(response.json()[0]["title"], "Clinic Visit")
        find.assert_called_once_with(7)

    def test_open_chat_returns_messages_and_switches_session_thread(self) -> None:
        now = datetime.now(timezone.utc)
        chat = UserChat(
            id=31,
            user_id=7,
            thread_id="thread-1",
            title="Clinic Visit",
            created_at=now,
            created_by=7,
            updated_at=now,
            updated_by=7,
            void_sw=False,
        )
        message = UserChatMessage(
            id=42,
            chat_id=31,
            question="How are you?",
            ai_answer="I am here to help.",
            message_sent_at=now,
            response_recvd_at=now,
            input_tokens=10,
            output_tokens=8,
            created_at=now,
            created_by=7,
            updated_at=now,
            updated_by=7,
            void_sw=False,
        )
        api.sessions["valid-token"] = {
            "clinic_user": _clinic_user(),
            "thread_id": "old-thread",
        }
        with (
            patch("api.user_chats.find_by_thread", return_value=chat),
            patch("api.user_chat_messages.find_by_chat", return_value=[message]),
        ):
            response = self.client.post(
                "/chats/thread-1/open",
                headers={"Authorization": "Bearer valid-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["thread_id"], "thread-1")
        self.assertEqual(response.json()["messages"][0]["question"], "How are you?")
        self.assertEqual(response.json()["messages"][0]["ai_answer"], "I am here to help.")
        self.assertEqual(api.sessions["valid-token"]["thread_id"], "thread-1")

    def test_open_chat_hides_other_users_chats_as_404(self) -> None:
        api.sessions["valid-token"] = {
            "clinic_user": _clinic_user(),
            "thread_id": "thread-1",
        }
        with patch("api.user_chats.find_by_thread", return_value=None) as find:
            response = self.client.post(
                "/chats/other-thread/open",
                headers={"Authorization": "Bearer valid-token"},
            )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Chat not found")
        find.assert_called_once_with(7, "other-thread")


if __name__ == "__main__":
    unittest.main()

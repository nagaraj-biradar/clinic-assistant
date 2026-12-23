import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from middleware.user_profile_middleware import user_profile_middleware
from models.user_memory import ClinicUser
from prompts.prompts import SYSTEM_PROMPT


class UserProfileMiddlewareTests(unittest.TestCase):
    def test_injects_authenticated_admin_role_and_access_instructions(self) -> None:
        clinic_user = ClinicUser(
            profile={"id": 1, "role": "admin", "full_name": "David Miller"},
            facts=[],
            notes=[],
            preferences=[],
        )
        system_message = SystemMessage(content=SYSTEM_PROMPT)
        original_messages = [HumanMessage(content="Hello")]
        request = ModelRequest(
            model=Mock(),
            messages=original_messages,
            system_message=system_message,
            runtime=Mock(context=clinic_user),
        )
        captured_requests = []

        def handler(model_request):
            captured_requests.append(model_request)
            return ModelResponse(result=[AIMessage(content="ok")])

        user_profile_middleware.wrap_model_call(request, handler)

        captured = captured_requests[0]
        self.assertIs(captured.system_message, system_message)
        self.assertEqual(len(captured.messages), len(original_messages))
        self.assertIn("use get_all_bookings", captured.system_message.content)
        self.assertIn(
            "do not refuse those authorized requests",
            captured.system_message.content,
        )
        context_prompt = captured.messages[0].content
        self.assertIsInstance(captured.messages[0], HumanMessage)
        self.assertIn("Authenticated role: admin", context_prompt)
        self.assertIn("Hello", context_prompt)

    def test_non_admin_context_is_prompted_as_patient(self) -> None:
        clinic_user = ClinicUser(
            profile={"id": 23, "role": "patient"},
            facts=[],
            notes=[],
            preferences=[],
        )
        request = ModelRequest(
            model=Mock(),
            messages=[],
            runtime=Mock(context=clinic_user),
        )
        captured_requests = []

        def handler(model_request):
            captured_requests.append(model_request)
            return ModelResponse(result=[AIMessage(content="ok")])

        user_profile_middleware.wrap_model_call(request, handler)

        prompt = captured_requests[0].messages[0].content
        self.assertIn("Authenticated role: patient", prompt)

    def test_keeps_system_prompt_identical_across_users(self) -> None:
        system_message = SystemMessage(content=SYSTEM_PROMPT)
        captured_system_messages: list[SystemMessage | None] = []

        def handler(model_request):
            captured_system_messages.append(model_request.system_message)
            return ModelResponse(result=[AIMessage(content="ok")])

        for clinic_user in (
            ClinicUser(
                profile={"id": 1, "role": "admin", "full_name": "David Miller"},
                facts=[],
                notes=[],
                preferences=[],
            ),
            ClinicUser(
                profile={"id": 23, "role": "patient", "full_name": "Jane Doe"},
                facts=[],
                notes=[],
                preferences=[],
            ),
        ):
            request = ModelRequest(
                model=Mock(),
                messages=[HumanMessage(content="Hello")],
                system_message=system_message,
                runtime=Mock(context=clinic_user),
            )
            user_profile_middleware.wrap_model_call(request, handler)

        self.assertEqual(captured_system_messages, [system_message, system_message])


if __name__ == "__main__":
    unittest.main()

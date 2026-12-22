import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage

from middleware.user_profile_middleware import user_profile_middleware
from models.user_memory import ClinicUser


class UserProfileMiddlewareTests(unittest.TestCase):
    def test_injects_authenticated_admin_role_and_access_instructions(self) -> None:
        clinic_user = ClinicUser(
            profile={"id": 1, "role": "admin", "full_name": "David Miller"},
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

        prompt = captured_requests[0].system_message.content
        self.assertIn("Authenticated role: admin", prompt)
        self.assertIn("use get_all_bookings", prompt)
        self.assertIn("do not refuse those authorized requests", prompt)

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

        prompt = captured_requests[0].system_message.content
        self.assertIn("Authenticated role: patient", prompt)


if __name__ == "__main__":
    unittest.main()

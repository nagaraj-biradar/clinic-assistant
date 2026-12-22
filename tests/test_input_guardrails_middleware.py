import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain_core.messages import HumanMessage

from middleware import input_guardrails_middleware as input_guard
from models.user_memory import ClinicUser


class InputGuardrailTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clinic_user = ClinicUser(
            profile={"id": 7, "full_name": "Priya Example"},
            facts=[],
            notes=[],
            preferences=[],
        )
        self.state = {"messages": [HumanMessage(content="Test message")]}
        self.runtime = Mock(context=self.clinic_user)

    def test_emergency_alerts_and_records_event_once(self) -> None:
        judge = Mock()
        judge.invoke.return_value = {
            "structured_response": input_guard.InputCheck(
                safe=True,
                injection_type="none",
                emergency=True,
                intent="clinic_question",
                reason="The patient describes severe chest pain.",
            )
        }
        with (
            patch.object(input_guard, "_get_guard", return_value=judge),
            patch.object(input_guard, "get_config", return_value={"configurable": {"thread_id": "thread-7"}}),
            patch.object(input_guard, "alert_front_desk") as alert,
            patch.object(input_guard.user_guardrail_events, "create") as save_event,
        ):
            result = input_guard.input_guardrails.before_agent(
                self.state,
                self.runtime,
            )

        alert.assert_called_once_with(self.clinic_user, "may have an emergency")
        save_event.assert_called_once()
        self.assertEqual(result["messages"][0].content, input_guard.EMERGENCY_REPLY)
        self.assertEqual(result["jump_to"], "end")

    def test_safe_off_topic_reply_is_not_recorded_as_a_guardrail_event(self) -> None:
        judge = Mock()
        judge.invoke.return_value = {
            "structured_response": input_guard.InputCheck(
                safe=True,
                injection_type="none",
                emergency=False,
                intent="off_topic",
                reason="The request is unrelated to clinic services.",
            )
        }
        with (
            patch.object(input_guard, "_get_guard", return_value=judge),
            patch.object(input_guard, "get_config", return_value={"configurable": {"thread_id": "thread-7"}}),
            patch.object(input_guard.user_guardrail_events, "create") as save_event,
        ):
            result = input_guard.input_guardrails.before_agent(
                self.state,
                self.runtime,
            )

        save_event.assert_not_called()
        self.assertEqual(
            result["messages"][0].content,
            input_guard.INTENT_REPLIES["off_topic"],
        )

    def test_judge_receives_authenticated_role_from_context(self) -> None:
        admin = ClinicUser(
            profile={"id": 1, "role": "admin"},
            facts=[],
            notes=[],
            preferences=[],
        )
        judge = Mock()
        judge.invoke.return_value = {
            "structured_response": input_guard.InputCheck(
                safe=True,
                injection_type="none",
                emergency=False,
                intent="appointments",
                reason="The user asks about bookings.",
            )
        }
        with (
            patch.object(input_guard, "_get_guard", return_value=judge),
            patch.object(input_guard, "get_config", return_value={"configurable": {"thread_id": "thread-admin"}}),
        ):
            input_guard.input_guardrails.before_agent(
                self.state,
                Mock(context=admin),
            )

        judge_input = judge.invoke.call_args.args[0]["messages"][0].content
        self.assertIn("User's role: admin", judge_input)


if __name__ == "__main__":
    unittest.main()

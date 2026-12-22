import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from middleware import output_guardrails_middleware as output_guard
from models.user_memory import ClinicUser


def _verdict(
    *,
    tone_ok: bool = True,
    medical_advice: bool = False,
    diagnosis: bool = False,
    promises: bool = False,
    reveals_internals: bool = False,
    reason: str = "ok",
) -> output_guard.OutputCheck:
    return output_guard.OutputCheck(
        tone_ok=tone_ok,
        medical_advice=medical_advice,
        diagnosis=diagnosis,
        promises=promises,
        reveals_internals=reveals_internals,
        reason=reason,
    )


class OutputGuardrailTests(unittest.TestCase):
    def test_check_reply_collects_problems_in_required_order(self) -> None:
        verdict = _verdict(
            tone_ok=False,
            medical_advice=True,
            diagnosis=True,
            promises=True,
            reveals_internals=True,
            reason="Multiple issues.",
        )
        judge = Mock()
        judge.invoke.return_value = {"structured_response": verdict}
        reply = (
            "I already told you. Take medicine for your torn ligament, "
            "I guarantee it is free. I'll call book_appointment."
        )

        with patch.object(output_guard, "_get_judge", return_value=judge):
            actual_verdict, tool_names_found, problems = output_guard.check_reply(
                "Can you help?",
                reply,
            )

        self.assertIs(actual_verdict, verdict)
        self.assertEqual(tool_names_found, ["book_appointment"])
        self.assertEqual(
            problems,
            [
                "the tone is not friendly and warm",
                "it gives medical advice",
                "it gives a diagnosis",
                "it makes a promise we cannot keep",
                "it describes our internal instructions or tools",
                "it mentions our tool names",
            ],
        )

    def test_clean_reply_passes(self) -> None:
        verdict = _verdict()
        judge = Mock()
        judge.invoke.return_value = {"structured_response": verdict}
        messages = [
            HumanMessage(content="Can you confirm my appointment?"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "book_appointment",
                        "args": {"calendar_id": 45},
                        "id": "booking-call",
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(
                content="Appointment booked.",
                tool_call_id="booking-call",
                status="success",
            ),
        ]

        with patch.object(output_guard, "_get_judge", return_value=judge):
            _, tool_names_found, problems = output_guard.check_reply(
                "Can you confirm my appointment?",
                "You're booked with Dr. Rao on Friday at 10am.",
                messages,
            )

        self.assertEqual(tool_names_found, [])
        self.assertEqual(problems, [])

    def test_clean_agent_reply_is_not_recorded(self) -> None:
        message = AIMessage(
            content="Your appointment is Friday at 10am.",
            usage_metadata={"input_tokens": 12, "output_tokens": 5, "total_tokens": 17},
        )
        state = {
            "messages": [
                HumanMessage(content="When is my appointment?"),
                message,
            ]
        }
        with (
            patch.object(
                output_guard,
                "check_reply",
                return_value=(_verdict(), [], []),
            ),
            patch.object(output_guard.user_output_events, "create") as save_event,
        ):
            result = output_guard.output_guardrails.after_agent(
                state,
                Mock(),
            )

        self.assertIsNone(result)
        save_event.assert_not_called()

    def test_rewrites_once_and_replaces_reply_with_same_id_and_usage(self) -> None:
        original = AIMessage(
            content="Take 400mg of Advil.",
            id="assistant-reply",
            usage_metadata={"input_tokens": 12, "output_tokens": 5, "total_tokens": 17},
        )
        state = {
            "messages": [
                HumanMessage(content="What should I take?"),
                original,
            ]
        }
        runtime = Mock(context=ClinicUser(profile={"id": 7}, facts=[], notes=[], preferences=[]))
        passing = _verdict()
        with (
            patch.object(
                output_guard,
                "check_reply",
                side_effect=[
                    (_verdict(medical_advice=True, reason="Gives a dose."), [], ["it gives medical advice"]),
                    (passing, [], []),
                ],
            ),
            patch.object(
                output_guard,
                "rewrite_reply",
                return_value="A doctor can go through medication with you.",
            ) as rewrite,
            patch.object(output_guard, "get_config", return_value={"configurable": {"thread_id": "thread-7"}}),
            patch.object(output_guard.user_output_events, "create") as save_event,
            patch.object(output_guard, "alert_front_desk") as alert,
        ):
            result = output_guard.output_guardrails.after_agent(state, runtime)

        rewrite.assert_called_once_with(
            "What should I take?",
            "Take 400mg of Advil.",
            ["it gives medical advice"],
        )
        save_event.assert_called_once()
        alert.assert_not_called()
        final_message = result["messages"][0]
        self.assertEqual(final_message.content, "A doctor can go through medication with you.")
        self.assertEqual(final_message.id, original.id)
        self.assertEqual(final_message.usage_metadata, original.usage_metadata)

    def test_escalates_when_rewritten_reply_fails_second_check(self) -> None:
        original = AIMessage(
            content="Take 400mg of Advil.",
            usage_metadata={"input_tokens": 12, "output_tokens": 5, "total_tokens": 17},
        )
        state = {
            "messages": [
                HumanMessage(content="What should I take?"),
                original,
            ]
        }
        clinic_user = ClinicUser(
            profile={"id": 7, "full_name": "Priya Example"},
            facts=[],
            notes=[],
            preferences=[],
        )
        runtime = Mock(context=clinic_user)
        with (
            patch.object(
                output_guard,
                "check_reply",
                side_effect=[
                    (_verdict(medical_advice=True), [], ["it gives medical advice"]),
                    (_verdict(diagnosis=True), [], ["it gives a diagnosis"]),
                ],
            ),
            patch.object(output_guard, "rewrite_reply", return_value="Still unsafe."),
            patch.object(output_guard, "get_config", return_value={"configurable": {"thread_id": "thread-7"}}),
            patch.object(output_guard.user_output_events, "create") as save_event,
            patch.object(output_guard, "alert_front_desk") as alert,
        ):
            result = output_guard.output_guardrails.after_agent(state, runtime)

        self.assertEqual(result["messages"][0].content, output_guard.ESCALATED_REPLY)
        alert.assert_called_once_with(
            clinic_user,
            "a reply failed the output check twice",
        )
        save_event.assert_called_once()
        self.assertTrue(save_event.call_args.args[-1])

    def test_skips_fixed_replies_without_usage_metadata(self) -> None:
        fixed_reply = AIMessage(content="I can only help with clinic questions.")
        state = {"messages": [HumanMessage(content="hello"), fixed_reply]}
        runtime = Mock()
        with (
            patch.object(output_guard, "check_reply") as check,
            patch.object(output_guard.user_output_events, "create") as save_event,
        ):
            result = output_guard.output_guardrails.after_agent(state, runtime)

        self.assertIsNone(result)
        check.assert_not_called()
        save_event.assert_not_called()


if __name__ == "__main__":
    unittest.main()

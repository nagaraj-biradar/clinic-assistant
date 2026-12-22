import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import GraphOutput

from agents.clinic_agent import PAUSED_REPLY, ask_with_tools, build_result
from models.user_memory import ClinicUser


class AgentTurnTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clinic_user = ClinicUser(profile={}, facts=[], notes=[], preferences=[])

    def test_ask_with_tools_only_returns_calls_from_current_turn(self) -> None:
        messages = [
            HumanMessage(content="List doctors."),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_doctors",
                        "args": {},
                        "id": "old-call",
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(content="Old result", tool_call_id="old-call"),
            AIMessage(
                content="An earlier reply.",
                usage_metadata={
                    "input_tokens": 900,
                    "output_tokens": 800,
                    "total_tokens": 1700,
                },
            ),
            HumanMessage(content="Which doctors do you have?"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_doctors",
                        "args": {},
                        "id": "current-call",
                        "type": "tool_call",
                    }
                ],
                usage_metadata={
                    "input_tokens": 11,
                    "output_tokens": 5,
                    "total_tokens": 16,
                },
            ),
            ToolMessage(
                content="Dr. Example",
                tool_call_id="current-call",
                status="success",
            ),
            AIMessage(
                content="Dr. Example is available.",
                usage_metadata={
                    "input_tokens": 7,
                    "output_tokens": 4,
                    "total_tokens": 11,
                },
            ),
        ]
        fake_agent = Mock()
        fake_agent.invoke.return_value = GraphOutput(
            value={"messages": messages, "intent": "appointments"}
        )

        with patch("agents.clinic_agent._get_agent", return_value=fake_agent):
            result = ask_with_tools(
                "Which doctors do you have?",
                self.clinic_user,
                "thread-1",
            )

        self.assertEqual(
            result,
            {
                "reply": "Dr. Example is available.",
                "tool_calls": [
                    {
                        "name": "get_doctors",
                        "args": {},
                        "result": "Dr. Example",
                        "status": "success",
                    }
                ],
                "input_tokens": 18,
                "output_tokens": 9,
                "paused": None,
                "intent": "appointments",
                "judge_reason": None,
                "rejected_response": None,
                "new_response": None,
            },
        )
        self.assertEqual(
            fake_agent.invoke.call_args.kwargs["version"],
            "v2",
        )

    def test_build_result_extracts_pending_human_approval(self) -> None:
        action_request = {
            "name": "book_appointment",
            "args": {"calendar_id": 42, "reason": "knee pain"},
        }
        state = {
            "messages": [
                HumanMessage(content="Please book that slot."),
                AIMessage(
                    content="",
                    usage_metadata={
                        "input_tokens": 8,
                        "output_tokens": 3,
                        "total_tokens": 11,
                    },
                ),
            ]
        }
        interrupt = Mock(value={"action_requests": [action_request]})

        result = build_result(GraphOutput(value=state, interrupts=(interrupt,)))

        self.assertEqual(result["reply"], PAUSED_REPLY)
        self.assertEqual(result["paused"], {
            "tool_name": "book_appointment",
            "args": {"calendar_id": 42, "reason": "knee pain"},
        })
        self.assertIsNone(result["rejected_response"])
        self.assertIsNone(result["new_response"])


if __name__ == "__main__":
    unittest.main()

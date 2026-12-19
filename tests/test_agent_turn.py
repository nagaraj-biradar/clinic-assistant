import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agents.clinic_agent import ask_with_tools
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
            ToolMessage(content="Dr. Example", tool_call_id="current-call"),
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
        fake_agent.invoke.return_value = {"messages": messages}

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
                    }
                ],
                "input_tokens": 18,
                "output_tokens": 9,
            },
        )


if __name__ == "__main__":
    unittest.main()

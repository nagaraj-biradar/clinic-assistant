import unittest

from langchain_core.messages import AIMessage, HumanMessage

from util.token_usage import get_token_usage


class TokenUsageTests(unittest.TestCase):
    def test_counts_only_ai_usage_after_the_latest_human_message(self) -> None:
        messages = [
            HumanMessage(content="Earlier question"),
            AIMessage(
                content="Earlier answer",
                usage_metadata={
                    "input_tokens": 100,
                    "output_tokens": 50,
                    "total_tokens": 150,
                },
            ),
            HumanMessage(content="Current question"),
            AIMessage(
                content="Tool call",
                usage_metadata={
                    "input_tokens": 12,
                    "output_tokens": 4,
                    "total_tokens": 16,
                },
            ),
            AIMessage(
                content="Current answer",
                usage_metadata={
                    "input_tokens": 8,
                    "output_tokens": 6,
                    "total_tokens": 14,
                },
            ),
        ]

        self.assertEqual(
            get_token_usage(messages),
            {"input_tokens": 20, "output_tokens": 10},
        )

    def test_missing_usage_metadata_counts_as_zero(self) -> None:
        self.assertEqual(
            get_token_usage([HumanMessage(content="Question"), AIMessage(content="Answer")]),
            {"input_tokens": 0, "output_tokens": 0},
        )


if __name__ == "__main__":
    unittest.main()

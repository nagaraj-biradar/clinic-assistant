import os
import unittest
from unittest.mock import patch

os.environ["GROQ_API_KEY"] = "test"

import httpx
from groq import RateLimitError
from config.groq_models import GPT_OSS_MODEL, QWEN_MODEL
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableBinding
from langchain_groq import ChatGroq
from middleware.rolling_summary_middleware import SUMMARY_CHAIN
from tools import clinic_tools


class GroqModelCompatibilityTests(unittest.TestCase):
    def test_model_parameters_are_supported_by_each_groq_model(self) -> None:
        self.assertEqual(QWEN_MODEL.reasoning_effort, "none")
        self.assertEqual(GPT_OSS_MODEL.reasoning_effort, "low")

        for model in (QWEN_MODEL, GPT_OSS_MODEL):
            self.assertEqual(model.reasoning_format, "hidden")
            self.assertNotIn("presence_penalty", model.model_kwargs)
            self.assertIs(model.model_kwargs["parallel_tool_calls"], False)

    def test_both_models_bind_the_same_clinic_tool_schemas(self) -> None:
        expected_tool_names = {tool.name for tool in clinic_tools}

        for model in (QWEN_MODEL, GPT_OSS_MODEL):
            bound_model = model.bind_tools(clinic_tools)
            self.assertIsInstance(bound_model, RunnableBinding)
            assert isinstance(bound_model, RunnableBinding)
            tool_names = {
                tool["function"]["name"]
                for tool in bound_model.kwargs.get("tools", [])
            }
            self.assertEqual(tool_names, expected_tool_names)

    def test_summary_model_falls_back_on_rate_limit(self) -> None:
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

        calls: list[tuple[str, object]] = []

        def fake_invoke(
            model: ChatGroq,
            prompt: object,
            _config: object | None = None,
            **_kwargs: object,
        ) -> AIMessage:
            _ = (_config, _kwargs)
            _ = (_config, _kwargs)
            calls.append((model.model_name, prompt))
            if model.model_name == "openai/gpt-oss-20b":
                raise rate_limit_error
            return AIMessage(content="Summary from Qwen.")

        with patch.object(ChatGroq, "invoke", fake_invoke):
            summary = SUMMARY_CHAIN.invoke(
                [HumanMessage(content="Earlier conversation")]
            )

        self.assertEqual(summary, "Summary from Qwen.")
        self.assertEqual(
            [model_name for model_name, _ in calls],
            ["openai/gpt-oss-20b", "qwen/qwen3.8-27b"],
        )


if __name__ == "__main__":
    unittest.main()

import os
import unittest
from typing import Any

os.environ["GROQ_API_KEY"] = "test"

import httpx
from groq import RateLimitError
from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langchain_groq import ChatGroq

from middleware.groq_model_router_middleware import (
    FALLBACK_CONTEXT_PROMPT,
    GroqModelRouterMiddleware,
)


def _rate_limit_error() -> RateLimitError:
    return RateLimitError(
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


class GroqModelRouterMiddlewareTests(unittest.TestCase):
    def test_routes_rate_limited_request_to_fallback_model(self) -> None:
        primary_model = ChatGroq(model="qwen/qwen3.8-27b")
        fallback_model = ChatGroq(model="openai/gpt-oss-20b")
        messages = [
            HumanMessage(content="My main reason for the visit is chest pain."),
            AIMessage(content="I can help with that."),
            HumanMessage(content="Morning at 11 works for me."),
        ]
        tools: list[BaseTool | dict[str, Any]] = [
            {"name": "book_appointment", "parameters": {"type": "object"}}
        ]
        request = ModelRequest(
            model=primary_model,
            messages=messages,
            system_message=SystemMessage(content="Clinic assistant instructions."),
            tools=tools,
            state={"messages": messages},
            model_settings={"temperature": 0.7},
        )
        response = ModelResponse(result=[AIMessage(content="Fallback response.")])
        routed_requests: list[ModelRequest] = []

        def handler(routed_request: ModelRequest) -> ModelResponse:
            routed_requests.append(routed_request)
            if len(routed_requests) == 1:
                raise _rate_limit_error()
            return response

        result = GroqModelRouterMiddleware(fallback_model).wrap_model_call(
            request,
            handler,
        )

        self.assertIs(result, response)
        self.assertEqual(len(routed_requests), 2)
        self.assertIs(routed_requests[0].model, primary_model)
        self.assertIs(routed_requests[1].model, fallback_model)
        fallback_request = routed_requests[1]
        self.assertIs(fallback_request.system_message, request.system_message)
        self.assertEqual(fallback_request.tools, tools)
        self.assertEqual(fallback_request.state, request.state)
        self.assertEqual(fallback_request.model_settings, request.model_settings)
        self.assertEqual(fallback_request.messages[1:], messages)
        handoff_message = fallback_request.messages[0]
        self.assertIsInstance(handoff_message, SystemMessage)
        self.assertEqual(handoff_message.content, FALLBACK_CONTEXT_PROMPT)

    def test_propagates_rate_limit_from_fallback_model(self) -> None:
        primary_model = ChatGroq(model="qwen/qwen3.8-27b")
        fallback_model = ChatGroq(model="openai/gpt-oss-20b")
        request = ModelRequest(model=primary_model, messages=[])
        routed_requests: list[ModelRequest] = []

        def handler(routed_request: ModelRequest) -> ModelResponse:
            routed_requests.append(routed_request)
            raise _rate_limit_error()

        with self.assertRaises(RateLimitError):
            GroqModelRouterMiddleware(fallback_model).wrap_model_call(
                request,
                handler,
            )

        self.assertEqual(len(routed_requests), 2)
        self.assertIs(routed_requests[1].model, fallback_model)


if __name__ == "__main__":
    unittest.main()

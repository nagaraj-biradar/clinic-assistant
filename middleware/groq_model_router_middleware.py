import logging
from collections.abc import Callable

from groq import RateLimitError
from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage


logger = logging.getLogger(__name__)
FALLBACK_CONTEXT_PROMPT = (
    "You are continuing the same in-progress clinic conversation after a model "
    "switch. Use the complete conversation history and tool results in this "
    "request together with the existing system instructions and user profile. "
    "Do not restart the conversation or ask again for details already provided "
    "or confirmed. Continue with the next missing step; if a required detail is "
    "not in the history, ask for it instead of guessing."
)


class GroqModelRouterMiddleware(AgentMiddleware):
    def __init__(self, fallback_model: BaseChatModel) -> None:
        self._fallback_model = fallback_model

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse:
        try:
            return handler(request)
        except RateLimitError:
            logger.warning(
                "Groq model %r was rate-limited; routing this request to %r.",
                getattr(request.model, "model_name", request.model),
                getattr(self._fallback_model, "model_name", self._fallback_model),
            )
            return handler(
                request.override(
                    model=self._fallback_model,
                    messages=[
                        SystemMessage(content=FALLBACK_CONTEXT_PROMPT),
                        *request.messages,
                    ],
                )
            )

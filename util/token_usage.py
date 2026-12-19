from collections.abc import Sequence
from typing import TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage


class TokenUsage(TypedDict):
    input_tokens: int
    output_tokens: int


def get_token_usage(messages: Sequence[AnyMessage]) -> TokenUsage:
    last_human_index = max(
        (
            index
            for index, message in enumerate(messages)
            if isinstance(message, HumanMessage)
        ),
        default=-1,
    )
    input_tokens = 0
    output_tokens = 0
    for message in messages[last_human_index + 1 :]:
        if not isinstance(message, AIMessage) or message.usage_metadata is None:
            continue
        message_input = message.usage_metadata.get("input_tokens", 0)
        message_output = message.usage_metadata.get("output_tokens", 0)
        if isinstance(message_input, int) and not isinstance(message_input, bool):
            input_tokens += message_input
        if isinstance(message_output, int) and not isinstance(message_output, bool):
            output_tokens += message_output
    return {"input_tokens": input_tokens, "output_tokens": output_tokens}

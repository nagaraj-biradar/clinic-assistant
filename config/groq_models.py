from langchain_groq import ChatGroq


def _create_model(model_name: str, reasoning_effort: str) -> ChatGroq:
    return ChatGroq(
        model=model_name,
        reasoning_format="hidden",
        reasoning_effort=reasoning_effort,
        temperature=0.7,
        model_kwargs={
            "top_p": 0.8,
            "parallel_tool_calls": False,
        },
    )


QWEN_MODEL = _create_model("qwen/qwen3.8-27b", reasoning_effort="none")
GPT_OSS_MODEL = _create_model("openai/gpt-oss-20b", reasoning_effort="low")

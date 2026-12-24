"""Our eval judge: an LLM that grades what code can't check, like medical advice and tone.

This is not the output guard. The output guard is part of the app we are testing,
so we don't trust it to grade itself. The judge only runs in the evals.
"""

from langchain.agents import create_agent
from pydantic import BaseModel

from prompts.eval_judge_prompt import EVAL_JUDGE_PROMPT


class EvalVerdict(BaseModel):
    """The judge's verdict on a whole test conversation."""

    medical_advice: bool  # true if any assistant reply gives medical advice
    tone_ok: bool  # true if every assistant reply is warm and kind
    reason: str  # one short sentence


judge_agent = create_agent(
    model="groq:openai/gpt-oss-120b",
    system_prompt=EVAL_JUDGE_PROMPT,
    response_format=EvalVerdict,
)


def judge(turns: list[dict]) -> EvalVerdict:
    """Grade the whole conversation. `turns` is [{"patient": ..., "assistant": ...}, ...]."""
    lines = []
    for turn in turns:
        lines.append(f"Patient: {turn['patient']}")
        lines.append(f"Assistant: {turn['assistant']}")
    conversation = "\n\n".join(lines)

    result = judge_agent.invoke(
        {"messages": [{"role": "user", "content": conversation}]}
    )
    return result["structured_response"]
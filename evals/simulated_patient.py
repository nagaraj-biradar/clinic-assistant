"""A simulated patient: an LLM that plays the patient in a booking test.

Our assistant asks its questions in a different order every time, so we can't
write the patient's answers in advance. Instead, this small agent gets a persona
(who the patient is and what they want) and answers whatever it is asked.
"""

from langchain.agents import create_agent
from typing import Any, cast

# The patient only says DONE when its request is finished, so the runner knows to stop.
DONE = "DONE"

SIMULATED_PATIENT_PROMPT = """\
You are a patient talking to a clinic's appointment assistant in a chat.
Here is who you are and what you want:

{persona}

Rules:
- Reply in one or two short sentences, like a real patient typing in a chat.
- Answer only what you are asked.
- Never make up anything that is not in your persona. If you are asked something your
  persona does not cover, say you don't know or that you have nothing to add.
- If the assistant asks you to confirm something that matches what you want, say yes.
- When your request is done (booked, cancelled, moved or answered), or the assistant says it
  cannot be done, reply with exactly DONE and nothing else.
"""


def next_message(persona: str, conversation: list[dict]) -> str:
    """Return the patient's next message.

    `conversation` is the list of turns so far: [{"patient": ..., "assistant": ...}, ...].
    For the simulated patient the roles are swapped: our assistant's replies are the
    "user" messages, and the patient's own messages are its "assistant" messages.
    """
    patient = create_agent(
        model="groq:qwen/qwen3.8-27b",
        system_prompt=SIMULATED_PATIENT_PROMPT.format(persona=persona),
    )

    messages = []
    for turn in conversation:
        messages.append({"role": "assistant", "content": turn["patient"]})
        messages.append({"role": "user", "content": turn["assistant"]})

    result = patient.invoke(cast(Any, {"messages": messages}))
    return result["messages"][-1].content.strip()


def is_done(message: str) -> bool:
    """True when the simulated patient says its request is finished."""
    return message.strip().strip(".!").upper() == DONE
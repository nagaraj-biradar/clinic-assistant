from langchain.agents import create_agent

from langgraph.checkpoint.memory import InMemorySaver
from collections.abc import Sequence
from typing import Any, cast

from langchain.agents.middleware import AgentMiddleware, AgentState

from middleware import clinic_middlewares
from models.user_memory import ClinicUser
from prompts.prompts import SYSTEM_PROMPT
from tools import clinic_tools


MODEL = "groq:openai/gpt-oss-20b"


agent = create_agent(
    model=MODEL,
    tools=clinic_tools,
    system_prompt=SYSTEM_PROMPT,
    context_schema=ClinicUser,
    middleware=cast(
        Sequence[AgentMiddleware[AgentState[Any], ClinicUser, Any]],
        clinic_middlewares,
    ),
    checkpointer=InMemorySaver(),
)


def ask(question: str, clinic_user: ClinicUser, thread_id: str) -> str:
    """Send a user question to the clinic assistant and return its response."""
    result = agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={"configurable": {"thread_id": thread_id}},
        context=clinic_user,
    )
    return str(result["messages"][-1].content)

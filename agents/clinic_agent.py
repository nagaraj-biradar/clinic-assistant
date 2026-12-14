from langchain.agents import create_agent

from langgraph.checkpoint.memory import InMemorySaver
from collections.abc import Sequence
from typing import Any, TypedDict, cast

from langchain.agents.middleware import AgentMiddleware, AgentState

from middleware import clinic_middlewares
from models.user import User
from prompts.prompts import SYSTEM_PROMPT


MODEL = "groq:openai/gpt-oss-20b"


class AgentContext(TypedDict):
    user: User


agent = create_agent(
    model=MODEL,
    system_prompt=SYSTEM_PROMPT,
    context_schema=AgentContext,
    middleware=cast(
        Sequence[AgentMiddleware[AgentState[Any], AgentContext, Any]],
        clinic_middlewares,
    ),
    checkpointer=InMemorySaver(),
)


def ask(question: str, user: User, thread_id: str) -> str:
    """Send a user question to the clinic assistant and return its response."""
    result = agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={"configurable": {"thread_id": thread_id}},
        context={"user": user}, # this context is available to the agent throughout the execution context, and can be used in the middleware to customize the agent's behaviour based on the user.
    )
    return str(result["messages"][-1].content)

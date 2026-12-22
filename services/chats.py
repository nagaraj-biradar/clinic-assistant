import logging
from typing import NotRequired, TypedDict

from groq import RateLimitError
from langchain_core.messages import HumanMessage, SystemMessage

from agents.clinic_agent import ToolCallResult, ask_with_tools
from config.groq_models import GPT_OSS_MODEL, QWEN_MODEL
from models.user_chat import UserChat
from models.user_memory import ClinicUser
from repositories import user_approvals, user_chat_messages, user_chats
from util.redact import redact


logger = logging.getLogger(__name__)


class ChatResponse(TypedDict):
    reply: str
    tool_calls: list[ToolCallResult]
    waiting_for_approval: bool
    intent: NotRequired[str | None]
    judge_reason: NotRequired[str | None]
    rejected_response: NotRequired[object | None]
    new_response: NotRequired[object | None]


def generate_title(question: str) -> str:
    messages = [
        SystemMessage(
            content=(
                "Create a concise title for this clinic conversation. "
                "Return only a title of 3 to 6 words."
            )
        ),
        HumanMessage(content=question),
    ]
    try:
        response = QWEN_MODEL.invoke(messages)
    except RateLimitError:
        logger.warning(
            "Qwen was rate-limited while generating a chat title; using GPT-OSS."
        )
        response = GPT_OSS_MODEL.invoke(messages)

    content = response.content
    if isinstance(content, str):
        title_text = content
    elif isinstance(content, list):
        title_text = " ".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    else:
        raise ValueError("The title model returned unsupported content.")

    words = title_text.strip().strip("\"'`*#").split()
    words = words[:6]
    if not words:
        words = ["Clinic", "Visit", "Conversation"]
    elif len(words) == 1:
        words.extend(["Clinic", "Visit"])
    elif len(words) == 2:
        words.append("Visit")
    return " ".join(words)


def _clinic_user_id(clinic_user: ClinicUser) -> int:
    user_id = clinic_user.profile.get("id")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        raise ValueError("Clinic user profile is missing a valid user ID.")
    return user_id


def ask_and_save(
    question: str,
    clinic_user: ClinicUser,
    thread_id: str,
) -> ChatResponse:
    """Ask a question to the assistant and save the conversation to the database."""
    question = redact(question)
    if user_approvals.is_waiting(thread_id):
        return {
            "reply": (
                "We're still waiting on the front desk. "
                "I'll reply here as soon as they answer."
            ),
            "tool_calls": [],
            "waiting_for_approval": True,
        }

    user_id = _clinic_user_id(clinic_user)
    chat: UserChat = user_chats.save(user_id, thread_id)
    message = user_chat_messages.create(chat.id, question, user_id)
    result = ask_with_tools(question, clinic_user, thread_id)
    paused = result.get("paused")
    if paused is not None:
        user_approvals.create(
            user_id,
            thread_id,
            message.id,
            paused["tool_name"],
            paused["args"],
        )
    else:
        user_chat_messages.save_answer(
            message.id,
            result["reply"],
            result["input_tokens"],
            result["output_tokens"],
            user_id,
        )
    if paused is None and chat.title is None and result["input_tokens"] > 0:
        title = generate_title(question)
        user_chats.save_title(chat.id, title, user_id)
    response: ChatResponse = {
        "reply": result["reply"],
        "tool_calls": result["tool_calls"],
        "waiting_for_approval": paused is not None,
    }
    intent = result.get("intent")
    judge_reason = result.get("judge_reason")
    if intent is not None:
        response["intent"] = intent
    if judge_reason is not None:
        response["judge_reason"] = judge_reason
    return response

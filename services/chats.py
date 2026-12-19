import logging
from typing import TypedDict

from groq import RateLimitError
from langchain_core.messages import HumanMessage, SystemMessage

from agents.clinic_agent import ToolCallResult, ask_with_tools
from config.groq_models import GPT_OSS_MODEL, QWEN_MODEL
from models.user_chat import UserChat
from models.user_memory import ClinicUser
from repositories import user_chat_messages, user_chats


logger = logging.getLogger(__name__)


class ChatResponse(TypedDict):
    reply: str
    tool_calls: list[ToolCallResult]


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
    user_id = _clinic_user_id(clinic_user)
    chat: UserChat = user_chats.save(user_id, thread_id)
    message = user_chat_messages.create(chat.id, question, user_id)
    result = ask_with_tools(question, clinic_user, thread_id)
    user_chat_messages.save_answer(
        message.id,
        result["reply"],
        result["input_tokens"],
        result["output_tokens"],
        user_id,
    )
    if not chat.title:
        title = generate_title(question)
        user_chats.save_title(chat.id, title, user_id)
    return {"reply": result["reply"], "tool_calls": result["tool_calls"]}

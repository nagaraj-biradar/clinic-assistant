from dotenv import load_dotenv

# Must run before any project imports: the middleware builds a model at import
# time and needs OPENAI_API_KEY by then.
load_dotenv()

import secrets
from uuid import uuid4
from typing import Literal, TypedDict

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from models.user_chat import UserChat
from models.user_memory import ClinicUser
from repositories import user_approvals, user_chat_messages, user_chats
from services.approvals import (
    AlreadyDecided,
    ApprovalNotFound,
    ResumeFailed,
    decide_approval,
    list_pending,
)
from services.auth import check_login, load_clinic_user
from services.chats import ask_and_save

app = FastAPI(title="Clinic Assistant API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3500"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Logged-in sessions: token -> {"clinic_user": ClinicUser, "thread_id": str}.
# They only live in memory, so they are lost when the server restarts and
# everyone has to log in again. That is fine for now.
class SessionData(TypedDict):
    clinic_user: ClinicUser
    thread_id: str


sessions: dict[str, SessionData] = {}


class LoginRequest(BaseModel):
    email: str
    password: str


class ChatRequest(BaseModel):
    message: str


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    args: dict[str, object] | None = None
    reason: str | None = None


def get_session(authorization: str | None) -> SessionData:
    # The header looks like: Authorization: Bearer <token>
    token = ""
    if authorization:
        scheme, _, credentials = authorization.partition(" ")
        if scheme.casefold() == "bearer":
            token = credentials.strip()
    session = sessions.get(token)
    if session is None:
        raise HTTPException(status_code=401, detail="Missing or unknown token")
    return session


def get_admin_session(authorization: str | None) -> SessionData:
    session = get_session(authorization)
    if session["clinic_user"].user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return session


def _session_user_id(session: SessionData) -> int:
    user_id = session["clinic_user"].profile.get("id")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        raise RuntimeError("Clinic user profile is missing a valid user ID.")
    return user_id


# Plain `def` (not `async def`) because ask_and_save() is blocking: FastAPI runs these
# in a thread pool, so one slow answer does not freeze the whole server.
@app.post("/login")
def login(body: LoginRequest):
    user = check_login(body.email.strip(), body.password)
    if user is None:
        # Same message for a wrong email and a wrong password.
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = secrets.token_urlsafe(32)
    thread_id = str(uuid4())  # one thread per login, so the agent remembers the chat
    sessions[token] = {"clinic_user": load_clinic_user(user), "thread_id": thread_id}

    return {
        "token": token,
        "thread_id": thread_id,
        "user": {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "role": user.role,
        },
    }


@app.post("/chat")
def chat(body: ChatRequest, authorization: str | None = Header(default=None)):
    session = get_session(authorization)

    message = body.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    # {"reply": "...", "tool_calls": [{"name", "args", "result"}, ...]}
    return ask_and_save(message, session["clinic_user"], session["thread_id"])


@app.post("/chats")
def start_chat(authorization: str | None = Header(default=None)):
    session = get_session(authorization)
    thread_id = str(uuid4())
    session["thread_id"] = thread_id
    return {"thread_id": thread_id}


@app.get("/chats")
def list_chats(authorization: str | None = Header(default=None)):
    session = get_session(authorization)
    chats = user_chats.find_by_user(_session_user_id(session))
    return [
        {
            "thread_id": chat.thread_id,
            "title": chat.title,
            "updated_at": chat.updated_at,
        }
        for chat in chats
    ]


@app.post("/chats/{thread_id}/open")
def open_chat(thread_id: str, authorization: str | None = Header(default=None)):
    session = get_session(authorization)
    chat = user_chats.find_by_thread(
        _session_user_id(session),
        thread_id,
    )
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")

    session["thread_id"] = chat.thread_id
    return _chat_messages_response(chat)


@app.get("/chats/{thread_id}/messages")
def get_chat_messages(
    thread_id: str,
    authorization: str | None = Header(default=None),
):
    session = get_session(authorization)
    chat = user_chats.find_by_thread(_session_user_id(session), thread_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return _chat_messages_response(chat)


def _chat_messages_response(chat: UserChat) -> dict[str, object]:
    messages = user_chat_messages.find_by_chat(chat.id)
    return {
        "thread_id": chat.thread_id,
        "title": chat.title,
        "messages": [
            {
                "question": message.question,
                "ai_answer": message.ai_answer,
                "message_sent_at": message.message_sent_at,
            }
            for message in messages
        ],
        "waiting_for_approval": user_approvals.is_waiting(chat.thread_id),
    }


@app.get("/admin/approvals")
def get_pending_approvals(authorization: str | None = Header(default=None)):
    get_admin_session(authorization)
    return list_pending()


@app.post("/admin/approvals/{approval_id}/decide")
def post_approval_decision(
    approval_id: int,
    body: ApprovalDecisionRequest,
    authorization: str | None = Header(default=None),
):
    session = get_admin_session(authorization)
    if body.decision == "edit" and body.args is None:
        raise HTTPException(status_code=400, detail="Edited args are required")
    if body.decision == "reject" and (
        body.reason is None or not body.reason.strip()
    ):
        raise HTTPException(status_code=400, detail="A rejection reason is required")

    try:
        return decide_approval(
            approval_id,
            body.decision,
            body.args,
            body.reason,
            session["clinic_user"],
        )
    except ApprovalNotFound as exc:
        raise HTTPException(status_code=404, detail="Approval not found") from exc
    except AlreadyDecided as exc:
        raise HTTPException(status_code=409, detail="Approval already decided") from exc
    except ResumeFailed as exc:
        raise HTTPException(
            status_code=502,
            detail="The assistant could not carry on. Please try again.",
        ) from exc
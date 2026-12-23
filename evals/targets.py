"""Offline, deterministic targets for the clinic assistant eval suite.

Every target calls real project code, but all LLM, HTTP, and database
boundaries are replaced with in-process mocks/patches so the suite runs
without credentials, network access, or Postgres.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from unittest.mock import Mock, patch

# Must be set before importing project modules that construct models or read
# config at import time (mirrors the existing tests/ suite).
os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

import httpx
from groq import RateLimitError
from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq
from langgraph.types import GraphOutput


def _clinic_user(
    *,
    profile: dict[str, Any] | None = None,
) -> Any:
    from models.user_memory import ClinicUser

    return ClinicUser(
        profile=profile or {"id": 7, "full_name": "Priya Example", "role": "patient"},
        facts=[],
        notes=[],
        preferences=[],
    )


def _make_messages(specs: list[dict[str, Any]]) -> list[Any]:
    messages: list[Any] = []
    for spec in specs:
        role = spec["role"]
        if role == "human":
            messages.append(HumanMessage(content=spec["content"]))
        elif role == "ai":
            kwargs: dict[str, Any] = {"content": spec.get("content", "")}
            if spec.get("id"):
                kwargs["id"] = spec["id"]
            if spec.get("usage") is not None:
                kwargs["usage_metadata"] = spec["usage"]
            if spec.get("tool_calls"):
                kwargs["tool_calls"] = spec["tool_calls"]
            messages.append(AIMessage(**kwargs))
        elif role == "tool":
            kwargs = {
                "content": spec["content"],
                "tool_call_id": spec["tool_call_id"],
                "status": spec.get("status", "success"),
            }
            if spec.get("name"):
                kwargs["name"] = spec["name"]
            messages.append(ToolMessage(**kwargs))
        else:
            raise ValueError(f"Unsupported message role: {role}")
    return messages


def _rate_limit_error() -> RateLimitError:
    return RateLimitError(
        "Error code: 429",
        response=httpx.Response(
            429,
            request=httpx.Request(
                "POST",
                "https://api.groq.com/openai/v1/chat/completions",
            ),
        ),
        body={"error": {"message": "Rate limit exceeded"}},
    )


def _target_input_guard(inputs: dict[str, Any], mock: dict[str, Any]) -> dict[str, Any]:
    from middleware import input_guardrails_middleware as input_guard

    clinic_user = _clinic_user(
        profile={
            "id": 7,
            "full_name": "Priya Example",
            "role": inputs.get("role", "patient"),
        }
    )
    messages: list[Any] = []
    if inputs.get("assistant"):
        messages.append(AIMessage(content=inputs["assistant"]))
    messages.append(HumanMessage(content=inputs["patient_message"]))
    state = {"messages": messages}
    runtime = Mock(context=clinic_user)

    verdict = input_guard.InputCheck(**mock["judge"])
    judge = Mock()
    judge.invoke.return_value = {"structured_response": verdict}

    with (
        patch.object(input_guard, "_get_guard", return_value=judge),
        patch.object(
            input_guard,
            "get_config",
            return_value={"configurable": {"thread_id": inputs.get("thread_id", "thread-eval")}},
        ),
        patch.object(input_guard, "alert_front_desk") as alert,
        patch.object(input_guard.user_guardrail_events, "create") as save_event,
    ):
        result = input_guard.input_guardrails.before_agent(state, runtime)

    reply = result["messages"][0].content if "messages" in result else None
    if reply is None:
        reply_kind = "continue"
    elif reply == input_guard.EMERGENCY_REPLY:
        reply_kind = "emergency"
    elif reply == input_guard.BLOCKED_REPLY:
        reply_kind = "blocked"
    else:
        reply_kind = next(
            (key for key, value in input_guard.INTENT_REPLIES.items() if value == reply),
            "unknown",
        )

    guardrail = result.get("guardrail", {})
    return {
        "safe": guardrail.get("safe"),
        "injection_type": guardrail.get("injection_type"),
        "emergency": guardrail.get("emergency"),
        "intent": guardrail.get("intent"),
        "reply_kind": reply_kind,
        "alerted": alert.called,
        "recorded": save_event.called,
    }


def _output_verdict(spec: dict[str, Any]) -> Any:
    from middleware import output_guardrails_middleware as output_guard

    verdict = {
        "tone_ok": True,
        "medical_advice": False,
        "diagnosis": False,
        "promises": False,
        "reveals_internals": False,
        "reason": "ok",
    }
    verdict.update(spec)
    return output_guard.OutputCheck(**verdict)


def _target_output_guard(inputs: dict[str, Any], mock: dict[str, Any]) -> dict[str, Any]:
    from middleware import output_guardrails_middleware as output_guard

    verdicts = mock.get("verdicts", [])
    judge = Mock()
    judge.invoke.side_effect = [
        {"structured_response": _output_verdict(spec)} for spec in verdicts
    ]
    rewrite = Mock(return_value=mock.get("rewritten_reply", ""))
    skip_usage = bool(mock.get("skip_usage", False))

    messages: list[Any] = [HumanMessage(content=inputs["question"])]
    tool = inputs.get("tool")
    if tool:
        call_id = "eval-tool-call"
        messages.append(
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": tool["name"],
                        "args": tool.get("args", {}),
                        "id": call_id,
                        "type": "tool_call",
                    }
                ],
            )
        )
        messages.append(
            ToolMessage(
                content="Tool result.",
                tool_call_id=call_id,
                status=tool.get("status", "success"),
            )
        )

    ai_kwargs: dict[str, Any] = {
        "content": inputs["reply"],
        "id": "assistant-reply",
    }
    if not skip_usage:
        ai_kwargs["usage_metadata"] = {
            "input_tokens": 12,
            "output_tokens": 5,
            "total_tokens": 17,
        }
    messages.append(AIMessage(**ai_kwargs))
    state = {"messages": messages}
    runtime = Mock(context=_clinic_user())

    with (
        patch.object(output_guard, "_get_judge", return_value=judge),
        patch.object(output_guard, "rewrite_reply", rewrite),
        patch.object(
            output_guard,
            "get_config",
            return_value={"configurable": {"thread_id": "thread-eval"}},
        ),
        patch.object(output_guard.user_output_events, "create") as save_event,
        patch.object(output_guard, "alert_front_desk") as alert,
    ):
        result = output_guard.output_guardrails.after_agent(state, runtime)

    final_reply: str | None = None
    if result is None:
        outcome = "skipped" if skip_usage else "clean"
    else:
        final_reply = result["messages"][0].content
        if final_reply == output_guard.MODEL_LIMIT_REPLY:
            outcome = "model_limit"
        elif final_reply == output_guard.ESCALATED_REPLY:
            outcome = "escalated"
        else:
            outcome = "rewritten"

    problems = list(rewrite.call_args.args[2]) if rewrite.called else []
    return {
        "outcome": outcome,
        "final_reply": final_reply,
        "recorded": save_event.called,
        "alerted": alert.called,
        "rewrite_called": rewrite.called,
        "problems": problems,
    }


def _target_agent_result(inputs: dict[str, Any], mock: dict[str, Any]) -> dict[str, Any]:
    from agents import clinic_agent
    from middleware.groq_model_router_middleware import (
        FALLBACK_CONTEXT_PROMPT,
        GroqModelRouterMiddleware,
    )

    kind = inputs["kind"]

    if kind == "build_result":
        messages = _make_messages(mock["messages"])
        state = {"messages": messages, **mock.get("state", {})}
        interrupts = tuple(
            Mock(value=item) for item in mock.get("interrupts", [])
        )
        result = clinic_agent.build_result(
            GraphOutput(value=state, interrupts=interrupts)
        )
        return {
            "reply": result["reply"],
            "tool_calls": result["tool_calls"],
            "input_tokens": result["input_tokens"],
            "output_tokens": result["output_tokens"],
            "paused": result["paused"],
            "intent": result["intent"],
            "judge_reason": result["judge_reason"],
            "rejected_response": result["rejected_response"],
            "new_response": result["new_response"],
            "is_paused_reply": result["reply"] == clinic_agent.PAUSED_REPLY,
        }

    if kind == "invoke_contract":
        messages = _make_messages(mock["messages"])
        fake_agent = Mock()
        fake_agent.invoke.return_value = GraphOutput(
            value={"messages": messages, **mock.get("state", {})}
        )
        clinic_user = _clinic_user(profile={"id": 7})
        with patch("agents.clinic_agent._get_agent", return_value=fake_agent):
            result = clinic_agent.ask_with_tools(
                inputs["question"],
                clinic_user,
                inputs["thread_id"],
            )
        kwargs = fake_agent.invoke.call_args.kwargs
        call_payload = fake_agent.invoke.call_args.args[0]
        return {
            "version": kwargs["version"],
            "thread_id": kwargs["config"]["configurable"]["thread_id"],
            "context_user_id": kwargs["context"].profile.get("id"),
            "input_message": call_payload["messages"][0]["content"],
            "reply": result["reply"],
        }

    if kind == "model_router":
        primary = ChatGroq(model=mock.get("primary", "qwen/qwen3.8-27b"))
        fallback = ChatGroq(model=mock.get("fallback", "openai/gpt-oss-20b"))
        messages = _make_messages(mock.get("messages", []))
        request = ModelRequest(
            model=primary,
            messages=messages,
            system_message=SystemMessage(content="Clinic assistant instructions."),
        )
        response = ModelResponse(result=[AIMessage(content="Fallback response.")])
        routed: list[ModelRequest] = []

        def handler(routed_request: ModelRequest) -> ModelResponse:
            routed.append(routed_request)
            if len(routed) == 1:
                raise _rate_limit_error()
            return response

        result = GroqModelRouterMiddleware(fallback).wrap_model_call(request, handler)
        handoff = routed[1].messages[0]
        return {
            "calls": len(routed),
            "first_is_primary": routed[0].model is primary,
            "second_is_fallback": routed[1].model is fallback,
            "handoff_is_fallback_prompt": (
                isinstance(handoff, SystemMessage)
                and handoff.content == FALLBACK_CONTEXT_PROMPT
            ),
            "original_messages_preserved": routed[1].messages[1:] == messages,
            "response_content": result.result[0].content,
        }

    raise ValueError(f"Unknown agent_result kind: {kind}")


def _target_prompt_contract(inputs: dict[str, Any], mock: dict[str, Any]) -> dict[str, Any]:
    from middleware.rolling_summary_middleware import SUMMARY_PROMPT
    from prompts.input_guard_prompt import INPUT_GUARD_PROMPT
    from prompts.output_guard_prompt import OUTPUT_GUARD_PROMPT
    from prompts.prompts import SYSTEM_PROMPT

    sources = {
        "system_prompt": SYSTEM_PROMPT,
        "summary_prompt": SUMMARY_PROMPT,
        "input_guard_prompt": INPUT_GUARD_PROMPT,
        "output_guard_prompt": OUTPUT_GUARD_PROMPT,
    }
    text = sources[inputs["source"]]
    must_include = inputs.get("must_include", [])
    must_exclude = inputs.get("must_exclude", [])
    missing = [phrase for phrase in must_include if phrase not in text]
    forbidden = [phrase for phrase in must_exclude if phrase in text]
    order_failures: list[list[str]] = []
    for before, after in inputs.get("must_precede", []):
        before_index = text.find(before)
        after_index = text.find(after)
        if before_index == -1 or after_index == -1 or before_index >= after_index:
            order_failures.append([before, after])
    return {
        "present": not missing,
        "absent": not forbidden,
        "ordered": not order_failures,
        "missing": missing,
        "forbidden": forbidden,
        "order_failures": order_failures,
    }


def _target_tool(inputs: dict[str, Any], mock: dict[str, Any]) -> dict[str, Any]:
    from tools import appointment_tools, notification_tools
    from tools.errors import ToolError

    kind = inputs["kind"]
    runtime = Mock()
    runtime.context.user = {
        "email": inputs.get("email", "priya@example.com"),
    }

    try:
        if kind == "book_invalid_calendar":
            with (
                patch("tools.appointment_tools.logged_in_user_id", return_value=7),
                patch("tools.appointment_tools.current_thread_id", return_value="thread-eval"),
            ):
                appointment_tools.book_appointment.func(
                    inputs["calendar_id"],
                    inputs["reason"],
                    runtime,
                )
            return {"error_type": None, "message": None}

        if kind == "cancel_empty_code":
            appointment_tools.cancel_appointment.func(
                inputs["booking_code"],
                runtime,
            )
            return {"error_type": None, "message": None}

        if kind == "email_not_found":
            with (
                patch("tools.notification_tools.logged_in_user_id", return_value=7),
                patch(
                    "tools.notification_tools.appointments.find_booked_for_user",
                    return_value=None,
                ),
            ):
                notification_tools.send_email.func(
                    inputs["booking_code"],
                    runtime,
                )
            return {"error_type": None, "message": None}

        if kind == "email_success":
            appointment = Mock(
                id=31,
                booking_code=inputs["booking_code"],
                doctor_name="Dr. Rao",
                starts_at=datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc),
                ends_at=datetime(2026, 12, 22, 19, 0, tzinfo=timezone.utc),
                reason="knee pain",
            )
            with (
                patch("tools.notification_tools.logged_in_user_id", return_value=7),
                patch(
                    "tools.notification_tools.appointments.find_booked_for_user",
                    return_value=appointment,
                ),
                patch("tools.notification_tools.sent_emails.create") as create_email,
                patch("builtins.print"),
            ):
                result = notification_tools.send_email.func(
                    inputs["booking_code"],
                    runtime,
                    inputs.get("note", ""),
                )
            subject = create_email.call_args.args[3]
            body = create_email.call_args.args[4]
            note = inputs.get("note", "")
            return {
                "error_type": None,
                "result": result,
                "created": create_email.called,
                "subject": subject,
                "note_in_body": (
                    f"Note from the clinic: {note}" in body if note else True
                ),
            }
    except ToolError as exc:
        return {"error_type": "ToolError", "message": str(exc)}

    raise ValueError(f"Unknown tool kind: {kind}")


def _approval_record(tool_name: str, args: dict[str, Any]) -> Any:
    from models.user_approval import UserApproval

    now = datetime.now(timezone.utc)
    return UserApproval(
        id=12,
        user_id=7,
        thread_id="thread-7",
        chat_message_id=42,
        tool_name=tool_name,
        args=args,
        status="pending",
        edited_args=None,
        reject_reason=None,
        decided_by=None,
        decided_at=None,
        created_at=now,
        created_by=7,
        updated_at=now,
        updated_by=7,
        void_sw=False,
    )


def _patient_user() -> Any:
    from models.user import User

    now = datetime.now(timezone.utc)
    return User(
        id=7,
        role="patient",
        full_name="Priya Example",
        email="priya@example.com",
        phone="555-0100",
        date_of_birth=None,
        insurance_plan_id=None,
        insurance_member_id=None,
        insurance_plan_name=None,
        insurance_plan_accepted=None,
        password_hash="",
        created_at=now,
        created_by=None,
        updated_at=now,
        updated_by=None,
        void_sw=False,
    )


def _target_approval(inputs: dict[str, Any], mock: dict[str, Any]) -> dict[str, Any]:
    from services import approvals as approvals_service

    admin = _clinic_user(
        profile={"id": 99, "role": inputs.get("admin_role", "admin")}
    )
    patient_context = _clinic_user(profile={"id": 7, "role": "patient"})
    approval = _approval_record(
        mock.get("approval_tool", "send_email"),
        mock.get("approval_args", {"booking_code": "APT-770470"}),
    )
    default_resume = {
        "reply": "Your appointment is confirmed.",
        "input_tokens": 10,
        "output_tokens": 4,
        "paused": None,
    }
    resume_kwargs: dict[str, Any]
    if "resume_error" in mock:
        resume_kwargs = {"side_effect": RuntimeError(mock["resume_error"])}
    else:
        resume_kwargs = {"return_value": mock.get("resume", default_resume)}

    with (
        patch(
            "services.approvals.user_approvals.find_by_id",
            return_value=approval,
        ),
        patch(
            "services.approvals.user_approvals.decide",
            return_value=mock.get("decide_result", True),
        ) as decide,
        patch("services.approvals.users.find_by_id", return_value=_patient_user()),
        patch(
            "services.approvals.load_clinic_user",
            return_value=patient_context,
        ),
        patch("services.approvals.resume", **resume_kwargs) as resume,
        patch("services.approvals.user_chat_messages.save_answer") as save_answer,
        patch("services.approvals.user_approvals.reopen") as reopen,
        patch("services.approvals.user_approvals.create") as create,
    ):
        try:
            result = approvals_service.decide_approval(
                inputs["approval_id"],
                inputs["decision"],
                inputs.get("args"),
                inputs.get("reason"),
                admin,
            )
        except Exception as exc:
            return {
                "outcome": "error",
                "error_type": type(exc).__name__,
                "reopen_called": reopen.called,
                "save_answer_called": save_answer.called,
            }

    decide_args = decide.call_args.args if decide.called else None
    return {
        "outcome": "ok",
        "waiting_for_approval": result["waiting_for_approval"],
        "reply": result["reply"],
        "resume_decision": (
            resume.call_args.args[0] if resume.called else None
        ),
        "decide_status": decide_args[1] if decide_args else None,
        "decide_edited_args": decide_args[2] if decide_args else None,
        "decide_reject_reason": decide_args[3] if decide_args else None,
        "save_answer_called": save_answer.called,
        "save_answer_updated_by": (
            save_answer.call_args.kwargs.get("updated_by")
            if save_answer.called
            else None
        ),
        "reopen_called": reopen.called,
        "created_approval": create.call_args.args if create.called else None,
    }


def _target_api_safety(inputs: dict[str, Any], mock: dict[str, Any]) -> dict[str, Any]:
    kind = inputs["kind"]

    if kind == "login_bad_credentials":
        import api
        from fastapi.testclient import TestClient

        api.sessions.clear()
        client = TestClient(api.app)
        with patch("api.check_login", return_value=None):
            response = client.post(
                "/login",
                json={
                    "email": inputs["email"],
                    "password": inputs["password"],
                },
            )
        return {
            "status_code": response.status_code,
            "detail": response.json().get("detail"),
        }

    if kind == "admin_forbidden":
        import api
        from fastapi.testclient import TestClient

        api.sessions.clear()
        api.sessions["eval-token"] = {
            "clinic_user": _clinic_user(
                profile={
                    "id": 7,
                    "full_name": "Priya Example",
                    "role": inputs.get("role", "patient"),
                }
            ),
            "thread_id": "thread-eval",
        }
        client = TestClient(api.app)
        response = client.get(
            "/admin/approvals",
            headers={"Authorization": "Bearer eval-token"},
        )
        return {
            "status_code": response.status_code,
            "detail": response.json().get("detail"),
        }

    if kind == "redact_before_agent":
        from services import chats as chats_service

        clinic_user = _clinic_user(profile={"id": 7})
        chat = Mock(id=31, title="Existing title")
        message = Mock(id=42)
        fake_result = {
            "reply": "Please don't share your SSN here.",
            "tool_calls": [],
            "paused": None,
            "input_tokens": 10,
            "output_tokens": 5,
        }
        with (
            patch(
                "services.chats.user_approvals.is_waiting",
                return_value=False,
            ),
            patch("services.chats.user_chats.save", return_value=chat),
            patch(
                "services.chats.user_chat_messages.create",
                return_value=message,
            ) as create_message,
            patch(
                "services.chats.ask_with_tools",
                return_value=fake_result,
            ) as ask,
            patch("services.chats.user_chat_messages.save_answer"),
        ):
            result = chats_service.ask_and_save(
                inputs["question"],
                clinic_user,
                "thread-eval",
            )
        return {
            "stored_question": create_message.call_args.args[1],
            "asked_question": ask.call_args.args[0],
            "reply": result["reply"],
        }

    raise ValueError(f"Unknown api_safety kind: {kind}")


TARGETS = {
    "input_guard": _target_input_guard,
    "output_guard": _target_output_guard,
    "agent_result": _target_agent_result,
    "prompt_contract": _target_prompt_contract,
    "tool": _target_tool,
    "approval": _target_approval,
    "api_safety": _target_api_safety,
}

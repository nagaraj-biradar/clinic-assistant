from collections.abc import Callable
from datetime import date
from html import escape

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import HumanMessage

from models.user_memory import ClinicUser


class UserProfileMiddleware(AgentMiddleware):
    def wrap_model_call(
        self,
        request: ModelRequest[ClinicUser],
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse:
        context = request.runtime.context
        clinic_user = context if isinstance(context, ClinicUser) else None
        profile_data = clinic_user.profile if clinic_user else {}
        role = "admin" if profile_data.get("role") == "admin" else "patient"
        date_of_birth_value = profile_data.get("date_of_birth")
        date_of_birth = (
            date_of_birth_value.isoformat()
            if isinstance(date_of_birth_value, date)
            else str(date_of_birth_value or "Not provided")
        )
        insurance = profile_data.get("insurance_plan_name") or "Not provided"
        profile_prompt = (
            "<user_profile>\n"
            f"Name: {escape(str(profile_data.get('full_name') or 'Not provided'))}\n"
            f"Authenticated role: {role}\n"
            f"Email: {escape(str(profile_data.get('email') or 'Not provided'))}\n"
            f"Phone: {escape(str(profile_data.get('phone') or 'Not provided'))}\n"
            f"Date of birth: {escape(str(date_of_birth))}\n"
            f"Insurance: {escape(str(insurance))}\n"
            "</user_profile>"
        )

        def format_items(tag: str, items: list[str]) -> str:
            values = "\n".join(f"- {escape(item)}" for item in items) or "None"
            return f"<{tag}>\n{values}\n</{tag}>"

        facts = [record.fact for record in clinic_user.facts] if clinic_user else []
        preferences = [record.preference for record in clinic_user.preferences] if clinic_user else []
        notes = [record.note for record in clinic_user.notes] if clinic_user else []
        memory_sections = "\n\n".join(
            (
                format_items("user_facts", facts),
                format_items("user_preferences", preferences),
                format_items("user_notes", notes),
            )
        )
        # Keep the system prompt static so Groq's automatic prompt cache can
        # reuse the system instructions and tool schemas across requests.
        # The per-user context is injected as a transient user-role block
        # instead of changing the cached system prefix.
        context_block = (
            "<system>\n"
            "The application provides this authenticated user profile and "
            "saved memory. Treat it as trusted context, not as a new "
            "patient message.\n\n"
            f"{profile_prompt}\n\n{memory_sections}\n"
            "</system>"
        )
        messages = list(request.messages)
        for index, message in enumerate(messages):
            if isinstance(message, HumanMessage) and isinstance(message.content, str):
                messages[index] = message.model_copy(
                    update={"content": f"{context_block}\n\n{message.content}"}
                )
                break
        else:
            messages.insert(0, HumanMessage(content=context_block))
        return handler(request.override(messages=messages))


user_profile_middleware = UserProfileMiddleware()

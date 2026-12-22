from html import escape
from datetime import date

from langchain.agents.middleware import ModelRequest, dynamic_prompt

from models.user_memory import ClinicUser
from prompts.prompts import SYSTEM_PROMPT


@dynamic_prompt
def user_profile_middleware(request: ModelRequest[ClinicUser]) -> str:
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
    final_prompt = f"{SYSTEM_PROMPT}\n\n{profile_prompt}\n\n{memory_sections}"
    # print("Final system prompt:")
    # print(final_prompt)
    return final_prompt

from langchain.agents.middleware import ModelRequest, dynamic_prompt

from prompts.prompts import SYSTEM_PROMPT


@dynamic_prompt
def user_profile_middleware(request: ModelRequest) -> str:
    context = request.runtime.context or {}
    user = context.get("user")

    date_of_birth = (
        user.date_of_birth.isoformat()
        if user and user.date_of_birth
        else "Not provided"
    )
    insurance = user.insurance_plan_name or "Not provided" if user else "Not provided"
    profile = (
        "<user_profile>\n"
        f"Name: {user.full_name if user else 'Not provided'}\n"
        f"Email: {user.email if user else 'Not provided'}\n"
        f"Phone: {user.phone if user else 'Not provided'}\n"
        f"Date of birth: {date_of_birth}\n"
        f"Insurance: {insurance}\n"
        "</user_profile>"
    )
    final_prompt = f"{SYSTEM_PROMPT}\n\n{profile}"
    print("Final system prompt:")
    print(final_prompt)
    return final_prompt

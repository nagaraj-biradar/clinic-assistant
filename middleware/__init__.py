from middleware.user_profile_middleware import user_profile_middleware
from middleware.input_guardrails_middleware import input_guardrails
from middleware.output_guardrails_middleware import output_guardrails
from .rolling_summary_middleware import summarize_old_messages


clinic_middlewares = [
    input_guardrails,
    user_profile_middleware,
    summarize_old_messages,
    output_guardrails,
]

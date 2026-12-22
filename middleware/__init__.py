from langchain.agents.middleware import (
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
)

from middleware.user_profile_middleware import user_profile_middleware
from middleware.input_guardrails_middleware import input_guardrails
from middleware.output_guardrails_middleware import output_guardrails
from middleware.tool_errors_middleware import handle_tool_errors
from .rolling_summary_middleware import summarize_old_messages


human_in_the_loop = HumanInTheLoopMiddleware(
    interrupt_on={
        "book_appointment": {"allowed_decisions": ["approve", "edit", "reject"]},
        "send_email": {"allowed_decisions": ["approve", "edit", "reject"]},
    }
)

clinic_middlewares = [
    input_guardrails,
    user_profile_middleware,
    summarize_old_messages,
    handle_tool_errors,
    ToolCallLimitMiddleware(tool_name="book_appointment", run_limit=1),
    ToolCallLimitMiddleware(tool_name="cancel_appointment", run_limit=1),
    ToolCallLimitMiddleware(tool_name="send_email", run_limit=1),
    ModelCallLimitMiddleware(run_limit=25),
    human_in_the_loop,
    output_guardrails,
]

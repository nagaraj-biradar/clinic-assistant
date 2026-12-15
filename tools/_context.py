from langchain.tools import ToolRuntime

from models.user_memory import ClinicUser


def logged_in_user_id(runtime: ToolRuntime[ClinicUser]) -> int:
    user_id = runtime.context.user.get("id")
    if not isinstance(user_id, int):
        raise ValueError("Logged-in user profile is missing a valid user ID.")
    return user_id


def current_thread_id(runtime: ToolRuntime[ClinicUser]) -> str:
    configurable = runtime.config.get("configurable")
    if not isinstance(configurable, dict):
        raise ValueError("Current conversation has no thread configuration.")
    thread_id = configurable.get("thread_id")
    if not isinstance(thread_id, str) or not thread_id:
        raise ValueError("Current conversation is missing its thread ID.")
    return thread_id

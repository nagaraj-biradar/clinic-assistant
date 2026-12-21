from typing import Any

from config.database import connection
from models.user_guardrail_event import UserGuardrailEvent


_RETURNING = """
    id, user_id, thread_id, question, safe, injection_type, emergency,
    intent, reason, created_at, created_by, updated_at, updated_by, void_sw
"""


def create(
    user_id: int,
    thread_id: str,
    question: str,
    verdict: Any,
) -> UserGuardrailEvent:
    def field(name: str):
        if isinstance(verdict, dict):
            return verdict[name]
        return getattr(verdict, name)

    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO user_guardrail_events (
                    user_id, thread_id, question, safe, injection_type,
                    emergency, intent, reason, created_by, updated_by
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING {_RETURNING}
                """,
                (
                    user_id,
                    thread_id,
                    question,
                    field("safe"),
                    field("injection_type"),
                    field("emergency"),
                    field("intent"),
                    field("reason"),
                    user_id,
                    user_id,
                ),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved guardrail event.")
            return UserGuardrailEvent(*row)

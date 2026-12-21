from typing import Protocol

from config.database import connection
from models.user_output_event import UserOutputEvent


class OutputVerdict(Protocol):
    tone_ok: bool
    medical_advice: bool
    diagnosis: bool
    promises: bool
    reveals_internals: bool
    reason: str


_RETURNING = """
    id, user_id, thread_id, question, reply, tone_ok, medical_advice,
    diagnosis, promises, reveals_internals, tool_names_found, reason,
    rewritten_reply, escalated, created_at, created_by, updated_at,
    updated_by, void_sw
"""


def create(
    user_id: int,
    thread_id: str,
    question: str,
    reply: str,
    verdict: OutputVerdict,
    tool_names_found: list[str],
    rewritten_reply: str,
    escalated: bool,
) -> UserOutputEvent:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO user_output_events (
                    user_id, thread_id, question, reply, tone_ok,
                    medical_advice, diagnosis, promises, reveals_internals,
                    tool_names_found, reason, rewritten_reply, escalated,
                    created_by, updated_by
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING {_RETURNING}
                """,
                (
                    user_id,
                    thread_id,
                    question,
                    reply,
                    verdict.tone_ok,
                    verdict.medical_advice,
                    verdict.diagnosis,
                    verdict.promises,
                    verdict.reveals_internals,
                    ", ".join(tool_names_found) or None,
                    verdict.reason,
                    rewritten_reply,
                    escalated,
                    user_id,
                    user_id,
                ),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved output event.")
            return UserOutputEvent(*row)

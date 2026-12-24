from typing import Any, Literal

from psycopg.types.json import Jsonb

from config.database import connection
from models.user_approval import UserApproval


ApprovalStatus = Literal["approved", "edited", "rejected"]

_RETURNING = """
    id, user_id, thread_id, chat_message_id, tool_name, args, status,
    edited_args, reject_reason, decided_by, decided_at, created_at,
    created_by, updated_at, updated_by, void_sw
"""


def create(
    user_id: int,
    thread_id: str,
    chat_message_id: int,
    tool_name: str,
    args: dict[str, Any],
) -> UserApproval:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO user_approvals (
                    user_id, thread_id, chat_message_id, tool_name, args,
                    created_by, updated_by
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING {_RETURNING}
                """,
                (
                    user_id,
                    thread_id,
                    chat_message_id,
                    tool_name,
                    Jsonb(args),
                    user_id,
                    user_id,
                ),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved approval.")
            return UserApproval(*row)


def find_by_id(approval_id: int) -> UserApproval | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_RETURNING}
                FROM user_approvals
                WHERE id = %s AND void_sw = false
                """,
                (approval_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid approval row.")
            return UserApproval(*row)


def find_pending_by_thread(thread_id: str) -> UserApproval | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_RETURNING}
                FROM user_approvals
                WHERE thread_id = %s
                  AND status = 'pending'
                  AND void_sw = false
                ORDER BY created_at, id
                LIMIT 1
                """,
                (thread_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid pending approval.")
            return UserApproval(*row)


def find_pending() -> list[dict[str, Any]]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT approval.id, approval.user_id, users.full_name,
                       approval.tool_name, approval.args, approval.created_at
                FROM user_approvals AS approval
                JOIN users ON users.id = approval.user_id
                    AND users.void_sw = false
                WHERE approval.status = 'pending'
                  AND approval.void_sw = false
                ORDER BY approval.created_at
                """
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid pending approval list.")
            approvals: list[dict[str, Any]] = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid pending approval.")
                (
                    approval_id,
                    user_id,
                    patient_name,
                    tool_name,
                    args,
                    created_at,
                ) = row
                approvals.append(
                    {
                        "id": approval_id,
                        "user_id": user_id,
                        "patient_name": patient_name,
                        "tool_name": tool_name,
                        "args": args,
                        "created_at": created_at,
                    }
                )
            return approvals


def is_waiting(thread_id: str) -> bool:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM user_approvals AS approval
                    JOIN user_chat_messages AS message
                        ON message.id = approval.chat_message_id
                    WHERE approval.thread_id = %s
                      AND approval.void_sw = false
                      AND message.void_sw = false
                      AND message.ai_answer IS NULL
                )
                """,
                (thread_id,),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple) or not isinstance(row[0], bool):
                raise RuntimeError("Database returned an invalid approval status.")
            return row[0]


def decide(
    approval_id: int,
    status: ApprovalStatus,
    edited_args: dict[str, Any] | None,
    reject_reason: str | None,
    admin_id: int,
) -> bool:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE user_approvals
                SET status = %s,
                    edited_args = %s,
                    reject_reason = %s,
                    decided_by = %s,
                    decided_at = now(),
                    updated_at = now(),
                    updated_by = %s
                WHERE id = %s
                  AND status = 'pending'
                  AND void_sw = false
                RETURNING id
                """,
                (
                    status,
                    Jsonb(edited_args) if edited_args is not None else None,
                    reject_reason,
                    admin_id,
                    admin_id,
                    approval_id,
                ),
            )
            return cursor.fetchone() is not None


def reopen(approval_id: int) -> None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE user_approvals
                SET status = 'pending',
                    edited_args = NULL,
                    reject_reason = NULL,
                    decided_by = NULL,
                    decided_at = NULL,
                    updated_at = now(),
                    updated_by = created_by
                WHERE id = %s AND void_sw = false
                """,
                (approval_id,),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Could not reopen the approval request.")

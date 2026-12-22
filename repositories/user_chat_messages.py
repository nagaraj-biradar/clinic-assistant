from config.database import connection
from models.user_chat_message import UserChatMessage


_RETURNING = """
    id, chat_id, question, ai_answer, message_sent_at, response_recvd_at,
    input_tokens, output_tokens, created_at, created_by, updated_at,
    updated_by, void_sw
"""


def find_by_chat(chat_id: int) -> list[UserChatMessage]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_RETURNING}
                FROM user_chat_messages
                WHERE chat_id = %s AND void_sw = false
                ORDER BY message_sent_at, id
                """,
                (chat_id,),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid chat message result set.")
            messages = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid chat message row.")
                messages.append(UserChatMessage(*row))
            return messages


def create(chat_id: int, question: str, user_id: int) -> UserChatMessage:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO user_chat_messages (chat_id, question, created_by, updated_by)
                VALUES (%s, %s, %s, %s)
                RETURNING {_RETURNING}
                """,
                (chat_id, question, user_id, user_id),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved chat message.")
            return UserChatMessage(*row)


def save_answer(
    message_id: int,
    ai_answer: str,
    input_tokens: int,
    output_tokens: int,
    user_id: int,
    *,
    updated_by: int | None = None,
) -> UserChatMessage:
    audit_user_id = updated_by if updated_by is not None else user_id
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE user_chat_messages
                SET ai_answer = %s,
                    input_tokens = %s,
                    output_tokens = %s,
                    response_recvd_at = now(),
                    updated_at = now(),
                    updated_by = %s
                WHERE id = %s AND created_by = %s AND void_sw = false
                RETURNING {_RETURNING}
                """,
                (
                    ai_answer,
                    input_tokens,
                    output_tokens,
                    audit_user_id,
                    message_id,
                    user_id,
                ),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the answered chat message.")
            return UserChatMessage(*row)

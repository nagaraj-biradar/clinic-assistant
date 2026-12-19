from config.database import connection
from models.user_chat import UserChat


_RETURNING = """
    id, user_id, thread_id, title, created_at, created_by,
    updated_at, updated_by, void_sw
"""


def save(user_id: int, thread_id: str) -> UserChat:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO user_chats (user_id, thread_id, created_by, updated_by)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (thread_id) WHERE NOT void_sw
                DO UPDATE SET updated_at = now(), updated_by = EXCLUDED.updated_by
                RETURNING {_RETURNING}
                """,
                (user_id, thread_id, user_id, user_id),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved chat.")
            return UserChat(*row)


def save_title(chat_id: int, title: str, user_id: int) -> UserChat:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE user_chats
                SET title = %s, updated_at = now(), updated_by = %s
                WHERE id = %s AND user_id = %s AND void_sw = false
                RETURNING {_RETURNING}
                """,
                (title, user_id, chat_id, user_id),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the titled chat.")
            return UserChat(*row)

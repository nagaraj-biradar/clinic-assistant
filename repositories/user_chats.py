from config.database import connection
from models.user_chat import UserChat


_RETURNING = """
    id, user_id, thread_id, title, created_at, created_by,
    updated_at, updated_by, void_sw
"""


def find_by_user(user_id: int) -> list[UserChat]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_RETURNING}
                FROM user_chats
                WHERE user_id = %s AND void_sw = false
                ORDER BY updated_at DESC
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid chat result set.")
            chats = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid chat row.")
                chats.append(UserChat(*row))
            return chats


def find_by_thread(user_id: int, thread_id: str) -> UserChat | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_RETURNING}
                FROM user_chats
                WHERE user_id = %s AND thread_id = %s AND void_sw = false
                """,
                (user_id, thread_id),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid chat row.")
            return UserChat(*row)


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

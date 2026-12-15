from models.user_memory import UserNote
from config.database import connection


def get_by_user_id(user_id: int) -> list[UserNote]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, user_id, note, created_at, created_by,
                       updated_at, updated_by, void_sw
                FROM user_notes
                WHERE user_id = %s AND void_sw = false
                ORDER BY created_at, id
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid result set for user notes.")
            notes = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid user note row.")
                notes.append(UserNote(*row))
            return notes


def create(user_id: int, note: str) -> UserNote:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_notes (user_id, note, created_by, updated_by)
                VALUES (%s, %s, %s, %s)
                RETURNING id, user_id, note, created_at, created_by,
                          updated_at, updated_by, void_sw
                """,
                (user_id, note, user_id, user_id),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved user note.")
    return UserNote(*row)

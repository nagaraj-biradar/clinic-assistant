from models.user_memory import UserPreference
from config.database import connection


def get_by_user_id(user_id: int) -> list[UserPreference]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, user_id, preference, created_at, created_by,
                       updated_at, updated_by, void_sw
                FROM user_preferences
                WHERE user_id = %s AND void_sw = false
                ORDER BY created_at, id
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid result set for user preferences.")
            preferences = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid user preference row.")
                preferences.append(UserPreference(*row))
            return preferences


def create(user_id: int, preference: str) -> UserPreference:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_preferences
                    (user_id, preference, created_by, updated_by)
                VALUES (%s, %s, %s, %s)
                RETURNING id, user_id, preference, created_at, created_by,
                          updated_at, updated_by, void_sw
                """,
                (user_id, preference, user_id, user_id),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved user preference.")
    return UserPreference(*row)

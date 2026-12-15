from models.user_memory import UserFact
from config.database import connection


def get_by_user_id(user_id: int) -> list[UserFact]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, user_id, fact, created_at, created_by,
                       updated_at, updated_by, void_sw
                FROM user_facts
                WHERE user_id = %s AND void_sw = false
                ORDER BY created_at, id
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid result set for user facts.")
            facts = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid user fact row.")
                facts.append(UserFact(*row))
            return facts


def create(user_id: int, fact: str) -> UserFact:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_facts (user_id, fact, created_by, updated_by)
                VALUES (%s, %s, %s, %s)
                RETURNING id, user_id, fact, created_at, created_by,
                          updated_at, updated_by, void_sw
                """,
                (user_id, fact, user_id, user_id),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved user fact.")
    return UserFact(*row)

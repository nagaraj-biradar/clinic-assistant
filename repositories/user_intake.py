from config.database import connection
from models.clinic_operations import IntakeAnswer


def get_pending_answers(user_id: int, thread_id: str) -> list[IntakeAnswer]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT question_key, question, answer
                FROM user_intake
                WHERE user_id = %s
                  AND thread_id = %s
                  AND appointment_id IS NULL
                  AND void_sw = false
                ORDER BY id
                """,
                (user_id, thread_id),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid intake result set.")
            answers = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid intake row.")
                answers.append(IntakeAnswer(*row))
            return answers


def upsert_pending_answer(
    user_id: int,
    thread_id: str,
    question_key: str,
    question: str,
    user_answer: str,
) -> IntakeAnswer:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_intake
                    (user_id, thread_id, question_key, question, answer,
                     appointment_id, created_by, updated_by)
                VALUES (%s, %s, %s, %s, %s, NULL, %s, %s)
                ON CONFLICT (user_id, thread_id, question_key)
                    WHERE void_sw = false AND appointment_id IS NULL
                DO UPDATE SET
                    question = EXCLUDED.question,
                    answer = EXCLUDED.answer,
                    updated_by = EXCLUDED.updated_by
                RETURNING question_key, question, answer
                """,
                (
                    user_id,
                    thread_id,
                    question_key,
                    question,
                    user_answer,
                    user_id,
                    user_id,
                ),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple):
                raise RuntimeError("Database did not return the saved intake answer.")
            return IntakeAnswer(*row)


def link_pending_to_appointment(
    user_id: int,
    thread_id: str,
    appointment_id: int,
) -> None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE user_intake
                SET appointment_id = %s, updated_by = %s
                WHERE user_id = %s
                  AND thread_id = %s
                  AND appointment_id IS NULL
                  AND void_sw = false
                """,
                (appointment_id, user_id, user_id, thread_id),
            )

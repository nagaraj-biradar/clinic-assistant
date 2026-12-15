from config.database import connection


def get_pending_answers(user_id: int, thread_id: str) -> dict[str, object]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT answers
                FROM user_intake
                WHERE user_id = %s
                  AND thread_id = %s
                  AND appointment_id IS NULL
                  AND void_sw = false
                """,
                (user_id, thread_id),
            )
            row = cursor.fetchone()
            if row is None:
                return {}
            if not isinstance(row, tuple) or not isinstance(row[0], dict):
                raise RuntimeError("Database returned invalid intake answers.")
            return row[0]


def upsert_pending_answer(
    user_id: int,
    thread_id: str,
    question_key: str,
    user_answer: str,
) -> dict[str, object]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_intake
                    (user_id, thread_id, appointment_id, answers, created_by, updated_by)
                VALUES (
                    %s, %s, NULL,
                    jsonb_build_object(%s::text, %s::text),
                    %s, %s
                )
                ON CONFLICT (user_id, thread_id)
                    WHERE void_sw = false AND appointment_id IS NULL
                DO UPDATE SET
                    answers = user_intake.answers || EXCLUDED.answers,
                    updated_by = EXCLUDED.updated_by
                RETURNING answers
                """,
                (
                    user_id,
                    thread_id,
                    question_key,
                    user_answer,
                    user_id,
                    user_id,
                ),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple) or not isinstance(row[0], dict):
                raise RuntimeError("Database did not return the updated intake answers.")
            return row[0]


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

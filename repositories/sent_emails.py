from config.database import connection


def create(
    user_id: int,
    appointment_id: int,
    to_email: str,
    subject: str,
    body: str,
) -> None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO sent_emails
                    (user_id, appointment_id, to_email, subject, body,
                     created_by, updated_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    appointment_id,
                    to_email,
                    subject,
                    body,
                    user_id,
                    user_id,
                ),
            )

from config.database import connection
from models.clinic_operations import PastVisit


def get_by_user_id(user_id: int) -> list[PastVisit]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT visit.id, visit.appointment_id, visit.summary,
                       visit.updated_at, appointment.booking_code,
                       appointment.reason, doctor.full_name,
                       calendar.starts_at, calendar.ends_at
                FROM user_visits AS visit
                JOIN user_appointments AS appointment
                    ON appointment.id = visit.appointment_id
                    AND appointment.void_sw = false
                JOIN doctor_calendar AS calendar
                    ON calendar.id = appointment.calendar_id
                    AND calendar.void_sw = false
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE visit.user_id = %s AND visit.void_sw = false
                ORDER BY visit.updated_at DESC, visit.id DESC
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid visit result set.")
            visits = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid visit row.")
                visits.append(PastVisit(*row))
            return visits


def get_by_id(visit_id: int, user_id: int) -> PastVisit | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT visit.id, visit.appointment_id, visit.summary,
                       visit.updated_at, appointment.booking_code,
                       appointment.reason, doctor.full_name,
                       calendar.starts_at, calendar.ends_at
                FROM user_visits AS visit
                JOIN user_appointments AS appointment
                    ON appointment.id = visit.appointment_id
                    AND appointment.void_sw = false
                JOIN doctor_calendar AS calendar
                    ON calendar.id = appointment.calendar_id
                    AND calendar.void_sw = false
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE visit.id = %s
                  AND visit.user_id = %s
                  AND visit.void_sw = false
                """,
                (visit_id, user_id),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid visit row.")
            return PastVisit(*row)


def save_user_visit(user_id: int, appointment_id: int, summary: str) -> int:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_visits
                    (user_id, appointment_id, summary, created_by, updated_by)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (user_id, appointment_id, summary, user_id, user_id),
            )
            row = cursor.fetchone()
            if not isinstance(row, tuple) or not isinstance(row[0], int):
                raise RuntimeError("Database did not return the saved visit ID.")
            return row[0]

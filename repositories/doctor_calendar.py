from datetime import datetime

from config.database import connection
from models.clinic_operations import OpenSlot


def get_open_slots(
    doctor_id: int,
    start_of_day: datetime,
    start_of_next_day: datetime,
    now: datetime,
) -> list[OpenSlot]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT calendar.id, doctor.id, doctor.full_name,
                       calendar.starts_at, calendar.ends_at
                FROM doctor_calendar AS calendar
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE calendar.doctor_id = %s
                  AND calendar.starts_at >= %s
                  AND calendar.starts_at < %s
                  AND calendar.starts_at > %s
                  AND calendar.status = 'open'
                  AND calendar.void_sw = false
                ORDER BY calendar.starts_at
                """,
                (doctor_id, start_of_day, start_of_next_day, now),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid calendar result set.")
            slots = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid calendar row.")
                slots.append(OpenSlot(*row))
            return slots


def find_slot_details(calendar_id: int) -> dict[str, object] | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT calendar.id, doctor.full_name, doctor.speciality,
                       calendar.starts_at
                FROM doctor_calendar AS calendar
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE calendar.id = %s
                  AND calendar.void_sw = false
                """,
                (calendar_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid calendar detail row.")
            return {
                "calendar_id": row[0],
                "doctor_name": row[1],
                "speciality": row[2],
                "starts_at": row[3],
            }

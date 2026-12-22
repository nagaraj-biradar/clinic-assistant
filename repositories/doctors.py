from models.clinic_operations import Doctor
from config.database import connection


def find_by_id(doctor_id: int) -> Doctor | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, full_name, speciality_code, speciality
                FROM doctors
                WHERE id = %s AND void_sw = false
                """,
                (doctor_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid doctor row.")
            return Doctor(*row)


def get_all() -> list[Doctor]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, full_name, speciality_code, speciality
                FROM doctors
                WHERE void_sw = false
                ORDER BY full_name
                """
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid doctor result set.")
            doctors = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid doctor row.")
                doctors.append(Doctor(*row))
            return doctors

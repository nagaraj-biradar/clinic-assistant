from models.clinic_operations import Doctor
from config.database import connection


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

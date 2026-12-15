from models.clinic_operations import InsurancePlan
from config.database import connection


def find_by_id(plan_id: int) -> InsurancePlan | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, accepted
                FROM insurance_plans
                WHERE id = %s AND void_sw = false
                """,
                (plan_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid insurance plan row.")
            return InsurancePlan(*row)

from models.user import User
from config.database import connection


def find_by_email(email: str) -> User | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT users.id, users.role, users.full_name, users.email, users.phone, users.date_of_birth,
                       users.insurance_plan_id, insurance_member_id,
                       insurance_plans.name, insurance_plans.accepted, password_hash,
                       users.created_at, users.created_by, users.updated_at,
                       users.updated_by, users.void_sw
                FROM users
                LEFT JOIN insurance_plans
                    ON insurance_plans.id = users.insurance_plan_id
                    AND insurance_plans.void_sw = false
                WHERE users.email = %s AND users.void_sw = false
                """,
                (email,),
            )
            row = cursor.fetchone()

    if row is None:
        return None

    return User(*row)


def find_by_id(user_id: int) -> User | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT users.id, users.role, users.full_name, users.email, users.phone,
                       users.date_of_birth, users.insurance_plan_id,
                       users.insurance_member_id, insurance_plans.name,
                       insurance_plans.accepted, users.password_hash,
                       users.created_at, users.created_by, users.updated_at,
                       users.updated_by, users.void_sw
                FROM users
                LEFT JOIN insurance_plans
                    ON insurance_plans.id = users.insurance_plan_id
                    AND insurance_plans.void_sw = false
                WHERE users.id = %s AND users.void_sw = false
                """,
                (user_id,),
            )
            row = cursor.fetchone()

    if row is None:
        return None
    if not isinstance(row, tuple):
        raise RuntimeError("Database returned an invalid user row.")
    return User(*row)

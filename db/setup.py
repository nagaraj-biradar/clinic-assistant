from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
import bcrypt
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
CLINIC_TZ = ZoneInfo("America/Los_Angeles")


def main() -> None:
    load_dotenv(ROOT / ".env")
    import os

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not set in .env")

    schema = (ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(database_url, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(schema)

            cur.execute(
                """INSERT INTO users (role, full_name, email, phone)
                   VALUES ('admin', 'David Miller', 'david@example.com', '555-0100')
                   RETURNING id"""
            )
            david_id = cur.fetchone()[0]
            cur.execute(
                "UPDATE users SET created_by = %s, updated_by = %s WHERE id = %s",
                (david_id, david_id, david_id),
            )

            plans = [
                ("AETNA", "Aetna", True),
                ("BCBS", "Blue Cross Blue Shield", True),
                ("UHC", "UnitedHealthcare", True),
                ("CIGNA", "Cigna", False),
            ]
            for code, name, accepted in plans:
                cur.execute(
                    """INSERT INTO insurance_plans (code, name, accepted, created_by, updated_by)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                    (code, name, accepted, david_id, david_id),
                )
                plan_id = cur.fetchone()[0]
                cur.execute("SELECT id FROM insurance_plans WHERE code = %s AND void_sw = false", (code,))
                assert cur.fetchone()[0] == plan_id

            patients = [
                ("Priya Sharma", "priya@example.com", "555-0101", date(1992, 4, 12), "AETNA", "AET-10001"),
                ("Sachin Patel", "sachin@example.com", "555-0102", date(1987, 9, 3), "BCBS", "BCB-20002"),
                ("Brian Thompson", "brian@example.com", "555-0103", date(1995, 1, 25), "UHC", "UHC-30003"),
            ]
            for name, email, phone, dob, plan_code, member_id in patients:
                cur.execute("SELECT id FROM insurance_plans WHERE code = %s AND void_sw = false", (plan_code,))
                plan_id = cur.fetchone()[0]
                cur.execute(
                    """INSERT INTO users
                       (role, full_name, email, phone, date_of_birth, insurance_plan_id,
                        insurance_member_id, created_by, updated_by)
                       VALUES ('patient', %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (name, email, phone, dob, plan_id, member_id, david_id, david_id),
                )

            password_hash = bcrypt.hashpw(b"clinicdemo", bcrypt.gensalt()).decode("utf-8")
            cur.execute(
                "UPDATE users SET password_hash = %s, updated_by = %s",
                (password_hash, david_id),
            )

            doctors = [
                ("Dr. Anita Rao", "ORTHO", "orthopedics"),
                ("Dr. James Carter", "GENMED", "general medicine"),
                ("Dr. Meera Iyer", "DERM", "dermatology"),
                ("Dr. Sarah Lee", "CARDIO", "cardiology"),
            ]
            doctor_ids: dict[str, int] = {}
            for name, code, speciality in doctors:
                cur.execute(
                    """INSERT INTO doctors (full_name, speciality_code, speciality, created_by, updated_by)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                    (name, code, speciality, david_id, david_id),
                )
                doctor_ids[name] = cur.fetchone()[0]

            today = datetime.now(CLINIC_TZ).date()
            calendar_days = [today + timedelta(days=offset) for offset in range(14)]
            weekdays = [day for day in calendar_days if day.weekday() < 5]
            fridays = [day for day in calendar_days if day.weekday() == 4]
            first_friday = fridays[0] if fridays else None
            slot_by_doctor_and_day: dict[tuple[str, date], int] = {}
            for day in calendar_days:
                if day.weekday() >= 5:
                    continue
                for doctor_name, doctor_id in doctor_ids.items():
                    for start_hour, end_hour in [(9, 12), (13, 17)]:
                        for hour in range(start_hour, end_hour):
                            for minute in (0, 30):
                                starts_at = datetime.combine(day, time(hour, minute), CLINIC_TZ)
                                ends_at = starts_at + timedelta(minutes=30)
                                status = "leave" if doctor_name == "Dr. Anita Rao" and day == first_friday else "open"
                                cur.execute(
                                    """INSERT INTO doctor_calendar
                                       (doctor_id, starts_at, ends_at, status, created_by, updated_by)
                                       VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                                    (doctor_id, starts_at, ends_at, status, david_id, david_id),
                                )
                                calendar_id = cur.fetchone()[0]
                                if (doctor_name, day) not in slot_by_doctor_and_day and status == "open":
                                    slot_by_doctor_and_day[(doctor_name, day)] = calendar_id

            seeded_appointments = [
                (
                    "APT-770460",
                    "sachin@example.com",
                    "Dr. James Carter",
                    "annual checkup",
                    weekdays[0],
                ),
                (
                    "APT-770461",
                    "brian@example.com",
                    "Dr. Meera Iyer",
                    "skin rash",
                    weekdays[0],
                ),
                (
                    "APT-770462",
                    "sachin@example.com",
                    "Dr. Sarah Lee",
                    "follow-up",
                    weekdays[3],
                ),
            ]
            for (
                booking_code,
                email,
                doctor_name,
                reason,
                appointment_day,
            ) in seeded_appointments:
                cur.execute("SELECT id FROM users WHERE email = %s AND void_sw = false", (email,))
                patient_id = cur.fetchone()[0]
                calendar_id = slot_by_doctor_and_day[(doctor_name, appointment_day)]
                cur.execute(
                    "UPDATE doctor_calendar SET status = 'booked', updated_by = %s WHERE id = %s",
                    (david_id, calendar_id),
                )
                cur.execute(
                    """INSERT INTO user_appointments
                       (booking_code, user_id, calendar_id, reason, status, created_by, updated_by)
                       VALUES (%s, %s, %s, %s, 'booked', %s, %s)""",
                    (booking_code, patient_id, calendar_id, reason, david_id, david_id),
                )

            tables = [
                "users", "insurance_plans", "doctors", "doctor_calendar", "user_appointments",
                "user_intake", "user_facts", "user_preferences", "user_notes", "user_visits",
                "sent_emails", "user_guardrail_events", "user_output_events",
                "user_chats", "user_chat_messages", "user_approvals",
            ]
            counts = []
            for table in tables:
                cur.execute(f"SELECT count(*) FROM {table}")
                counts.append((table, cur.fetchone()[0]))

    print("Database setup complete. Row counts:")
    for table, count in counts:
        print(f"  {table}: {count}")


if __name__ == "__main__":
    main()

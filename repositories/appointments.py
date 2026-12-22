from zoneinfo import ZoneInfo

from config.database import connection
from models.clinic_operations import AppointmentDetails
from repositories import user_intake, user_visits


CLINIC_TZ = ZoneInfo("America/Los_Angeles")


def get_by_user_id(user_id: int) -> list[AppointmentDetails]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT appointment.id, appointment.booking_code,
                       appointment.calendar_id, calendar.doctor_id,
                       doctor.full_name, calendar.starts_at, calendar.ends_at,
                       appointment.reason, appointment.status
                FROM user_appointments AS appointment
                JOIN doctor_calendar AS calendar
                    ON calendar.id = appointment.calendar_id
                    AND calendar.void_sw = false
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE appointment.user_id = %s
                  AND appointment.void_sw = false
                ORDER BY calendar.starts_at
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid appointment result set.")
            appointments = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid appointment row.")
                appointments.append(AppointmentDetails(*row))
            return appointments


def find_booked_for_user(
    user_id: int,
    booking_code: str,
) -> AppointmentDetails | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT appointment.id, appointment.booking_code,
                       appointment.calendar_id, calendar.doctor_id,
                       doctor.full_name, calendar.starts_at, calendar.ends_at,
                       appointment.reason, appointment.status
                FROM user_appointments AS appointment
                JOIN doctor_calendar AS calendar
                    ON calendar.id = appointment.calendar_id
                    AND calendar.void_sw = false
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE appointment.user_id = %s
                  AND appointment.booking_code = %s
                  AND appointment.status = 'booked'
                  AND appointment.void_sw = false
                """,
                (user_id, booking_code),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid appointment row.")
            return AppointmentDetails(*row)


def find_details_by_booking_code(
    user_id: int,
    booking_code: str,
) -> dict[str, object] | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT appointment.booking_code, doctor.full_name,
                       doctor.speciality, calendar.starts_at,
                       appointment.reason
                FROM user_appointments AS appointment
                JOIN doctor_calendar AS calendar
                    ON calendar.id = appointment.calendar_id
                    AND calendar.void_sw = false
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE appointment.user_id = %s
                  AND appointment.booking_code = %s
                  AND appointment.status = 'booked'
                  AND appointment.void_sw = false
                """,
                (user_id, booking_code),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned invalid booking details.")
            return {
                "booking_code": row[0],
                "doctor_name": row[1],
                "speciality": row[2],
                "starts_at": row[3],
                "reason": row[4],
            }


def create_booking(
    user_id: int,
    thread_id: str,
    calendar_id: int,
    reason: str,
) -> AppointmentDetails:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT calendar.id, calendar.doctor_id, doctor.full_name,
                       calendar.starts_at, calendar.ends_at
                FROM doctor_calendar AS calendar
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE calendar.id = %s
                  AND calendar.status = 'open'
                  AND calendar.void_sw = false
                  AND calendar.starts_at > now()
                FOR UPDATE OF calendar
                """,
                (calendar_id,),
            )
            slot_row = cursor.fetchone()
            if not isinstance(slot_row, tuple):
                from tools.errors import ToolError

                raise ToolError(
                    f"Slot {calendar_id} is not available or is in the past. "
                    "Ask the user to pick another slot."
                )
            slot_id, doctor_id, doctor_name, starts_at, ends_at = slot_row

            cursor.execute(
                """
                SELECT question, answer
                FROM user_intake
                WHERE user_id = %s
                  AND thread_id = %s
                  AND appointment_id IS NULL
                  AND void_sw = false
                ORDER BY id
                FOR UPDATE
                """,
                (user_id, thread_id),
            )
            intake_rows = cursor.fetchall()
            if not isinstance(intake_rows, list):
                raise RuntimeError("Database returned an invalid intake result set.")
            intake_answers = []
            for intake_row in intake_rows:
                if (
                    not isinstance(intake_row, tuple)
                    or not isinstance(intake_row[0], str)
                    or not isinstance(intake_row[1], str)
                ):
                    raise RuntimeError("Database returned an invalid intake answer.")
                intake_answers.append((intake_row[0], intake_row[1]))

            cursor.execute(
                """
                UPDATE doctor_calendar
                SET status = 'booked', updated_by = %s
                WHERE id = %s AND status = 'open' AND void_sw = false
                RETURNING id
                """,
                (user_id, slot_id),
            )
            if cursor.fetchone() is None:
                from tools.errors import ToolError

                raise ToolError(
                    f"Slot {calendar_id} is not available or is in the past. "
                    "Ask the user to pick another slot."
                )

            cursor.execute(
                """
                INSERT INTO user_appointments
                    (user_id, calendar_id, reason, status, intake_thread_id,
                     created_by, updated_by)
                VALUES (%s, %s, %s, 'booked', %s, %s, %s)
                RETURNING id, booking_code
                """,
                (user_id, slot_id, reason, thread_id, user_id, user_id),
            )
            appointment_row = cursor.fetchone()
            if not isinstance(appointment_row, tuple):
                raise RuntimeError("Database did not return the saved appointment.")
            appointment_id, booking_code = appointment_row

            user_intake.link_pending_to_appointment(
                user_id,
                thread_id,
                appointment_id,
            )

            clinic_start = starts_at.astimezone(CLINIC_TZ)
            clinic_end = ends_at.astimezone(CLINIC_TZ)
            summary_lines = [
                f"Doctor: {doctor_name}",
                f"Appointment time: {clinic_start:%A, %B %d, %Y, %I:%M %p} "
                f"to {clinic_end:%I:%M %p %Z}",
                f"Reason: {reason}",
            ]
            if intake_answers:
                summary_lines.append("Intake answers:")
                summary_lines.extend(
                    f"- {question}: {answer}"
                    for question, answer in intake_answers
                )
            user_visits.save_user_visit(
                user_id,
                appointment_id,
                "\n".join(summary_lines),
            )

            return AppointmentDetails(
                id=appointment_id,
                booking_code=booking_code,
                calendar_id=slot_id,
                doctor_id=doctor_id,
                doctor_name=doctor_name,
                starts_at=starts_at,
                ends_at=ends_at,
                reason=reason,
                status="booked",
            )


def find_all_details() -> list[dict[str, object]]:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT patient.full_name, doctor.full_name,
                       calendar.starts_at, calendar.ends_at,
                       appointment.reason, appointment.status
                FROM user_appointments AS appointment
                JOIN users AS patient
                    ON patient.id = appointment.user_id
                    AND patient.void_sw = false
                JOIN doctor_calendar AS calendar
                    ON calendar.id = appointment.calendar_id
                    AND calendar.void_sw = false
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE appointment.void_sw = false
                ORDER BY calendar.starts_at
                """
            )
            rows = cursor.fetchall()
            if not isinstance(rows, list):
                raise RuntimeError("Database returned an invalid appointment result set.")
            results: list[dict[str, object]] = []
            for row in rows:
                if not isinstance(row, tuple):
                    raise RuntimeError("Database returned an invalid appointment row.")
                results.append(
                    {
                        "patient_name": row[0],
                        "doctor_name": row[1],
                        "starts_at": row[2],
                        "ends_at": row[3],
                        "reason": row[4],
                        "status": row[5],
                    }
                )
            return results


def cancel_for_user(
    user_id: int,
    booking_code: str,
) -> AppointmentDetails | None:
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT appointment.id, appointment.booking_code,
                       appointment.calendar_id, calendar.doctor_id,
                       doctor.full_name, calendar.starts_at, calendar.ends_at,
                       appointment.reason, appointment.status
                FROM user_appointments AS appointment
                JOIN doctor_calendar AS calendar
                    ON calendar.id = appointment.calendar_id
                    AND calendar.void_sw = false
                JOIN doctors AS doctor
                    ON doctor.id = calendar.doctor_id
                    AND doctor.void_sw = false
                WHERE appointment.user_id = %s
                  AND appointment.booking_code = %s
                  AND appointment.status = 'booked'
                  AND appointment.void_sw = false
                FOR UPDATE OF appointment, calendar
                """,
                (user_id, booking_code),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            if not isinstance(row, tuple):
                raise RuntimeError("Database returned an invalid appointment row.")
            appointment = AppointmentDetails(*row)

            cursor.execute(
                """
                UPDATE user_appointments
                SET status = 'cancelled', updated_by = %s
                WHERE id = %s AND user_id = %s
                  AND status = 'booked' AND void_sw = false
                RETURNING id
                """,
                (user_id, appointment.id, user_id),
            )
            if cursor.fetchone() is None:
                raise RuntimeError("Appointment could not be marked as cancelled.")

            cursor.execute(
                """
                UPDATE doctor_calendar
                SET status = 'open', updated_by = %s
                WHERE id = %s AND status = 'booked' AND void_sw = false
                RETURNING id
                """,
                (user_id, appointment.calendar_id),
            )
            if cursor.fetchone() is None:
                raise RuntimeError("Appointment slot could not be reopened.")

            return AppointmentDetails(
                id=appointment.id,
                booking_code=appointment.booking_code,
                calendar_id=appointment.calendar_id,
                doctor_id=appointment.doctor_id,
                doctor_name=appointment.doctor_name,
                starts_at=appointment.starts_at,
                ends_at=appointment.ends_at,
                reason=appointment.reason,
                status="cancelled",
            )

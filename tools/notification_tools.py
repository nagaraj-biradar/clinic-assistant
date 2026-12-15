from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime, tool

from models.user_memory import ClinicUser
from repositories import appointments, sent_emails
from tools._context import logged_in_user_id


CLINIC_TZ = ZoneInfo("America/Los_Angeles")


@tool
def send_email(
    booking_code: str,
    runtime: ToolRuntime[ClinicUser],
) -> str:
    """Record a simulated appointment confirmation email for this patient.

    Example: After booking, send the confirmation for "APT-770460".
    """
    booking_code = booking_code.strip()
    if not booking_code:
        raise ValueError("Booking code cannot be empty.")

    user_id = logged_in_user_id(runtime)
    appointment = appointments.find_booked_for_user(user_id, booking_code)
    if appointment is None:
        return "No booked appointment with that code was found for your account."

    to_email = runtime.context.user.get("email")
    if not isinstance(to_email, str) or not to_email:
        raise ValueError("The logged-in patient's email address is missing.")

    starts_at = appointment.starts_at.astimezone(CLINIC_TZ)
    ends_at = appointment.ends_at.astimezone(CLINIC_TZ)
    subject = f"Appointment confirmation: {appointment.booking_code}"
    body = (
        f"Your appointment with {appointment.doctor_name} is scheduled for "
        f"{starts_at:%A, %B %d, %Y at %I:%M %p}–{ends_at:%I:%M %p %Z}.\n"
        f"Reason: {appointment.reason}\n"
        f"Booking code: {appointment.booking_code}"
    )
    sent_emails.create(
        user_id,
        appointment.id,
        to_email,
        subject,
        body,
    )

    print(f"Simulated email to: {to_email}")
    print(f"Subject: {subject}")
    print(body)
    return f"Confirmation email recorded for {to_email}."

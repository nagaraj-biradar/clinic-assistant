from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime, tool

from models.clinic_operations import AppointmentDetails
from models.user_memory import ClinicUser
from repositories import appointments
from tools._context import current_thread_id, logged_in_user_id
from tools.errors import ToolError


CLINIC_TZ = ZoneInfo("America/Los_Angeles")


def _format_appointment(appointment: AppointmentDetails) -> str:
    start = appointment.starts_at.astimezone(CLINIC_TZ)
    end = appointment.ends_at.astimezone(CLINIC_TZ)
    return (
        f"Booking code: {appointment.booking_code}; "
        f"Status: {appointment.status}; "
        f"Doctor: {appointment.doctor_name}; "
        f"Date: {start:%Y-%m-%d}; "
        f"Time: {start:%I:%M %p}–{end:%I:%M %p %Z}; "
        f"Reason: {appointment.reason}"
    )


@tool
def book_appointment(
    calendar_id: int,
    reason: str,
    runtime: ToolRuntime[ClinicUser],
) -> str:
    """Book an open appointment slot for the logged-in patient.

    Example: After confirming the chosen time with the patient, book calendar
    slot 42 for "annual checkup".
    """
    if calendar_id < 1:
        raise ToolError("Calendar ID must be a positive integer.")
    reason = reason.strip()
    if not reason:
        raise ToolError("Appointment reason cannot be empty.")

    appointment = appointments.create_booking(
        logged_in_user_id(runtime),
        current_thread_id(runtime),
        calendar_id,
        reason,
    )
    return f"Appointment booked successfully. {_format_appointment(appointment)}"


@tool
def get_my_appointments(runtime: ToolRuntime[ClinicUser]) -> str:
    """Get all of the logged-in patient's appointments with their current status.

    Example: Call this when the patient asks when their appointments are.
    """
    patient_appointments = appointments.get_by_user_id(logged_in_user_id(runtime))
    if not patient_appointments:
        return "No appointments are on file."
    return "\n".join(
        _format_appointment(appointment)
        for appointment in patient_appointments
    )


@tool
def cancel_appointment(
    booking_code: str,
    runtime: ToolRuntime[ClinicUser],
) -> str:
    """Cancel one of the logged-in patient's booked appointments by booking code.

    Example: Cancel booking code "APT-770460" after the patient confirms.
    """
    booking_code = booking_code.strip()
    if not booking_code:
        raise ToolError("Booking code cannot be empty.")
    cancelled = appointments.cancel_for_user(
        logged_in_user_id(runtime),
        booking_code,
    )
    if cancelled is None:
        raise ToolError(
            "No booked appointment with that code was found for your account."
        )
    return f"Appointment cancelled successfully. {_format_appointment(cancelled)}"

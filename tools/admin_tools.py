from datetime import datetime
from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime, tool

from models.user_memory import ClinicUser
from repositories import appointments
from tools.errors import ToolError


CLINIC_TZ = ZoneInfo("America/Los_Angeles")


@tool
def get_all_bookings(runtime: ToolRuntime[ClinicUser]) -> str:
    """List every clinic booking for the front desk (admins) only.

    Example: Call this when an admin asks to review bookings across the clinic.
    """
    if runtime.context.user.get("role") != "admin":
        raise ToolError(
            "Only the front desk can see all bookings. Tell the user you "
            "cannot help with this request."
        )

    bookings = appointments.find_all_details()
    if not bookings:
        return "No bookings are on file."

    lines = []
    for booking in bookings:
        starts_at = booking["starts_at"]
        ends_at = booking["ends_at"]
        if not isinstance(starts_at, datetime) or not isinstance(ends_at, datetime):
            raise RuntimeError("The booking lookup returned an invalid slot time.")
        start = starts_at.astimezone(CLINIC_TZ)
        end = ends_at.astimezone(CLINIC_TZ)
        lines.append(
            f"Patient: {booking['patient_name']}; "
            f"Doctor: {booking['doctor_name']}; "
            f"When: {start:%Y-%m-%d %I:%M %p}–{end:%I:%M %p %Z}; "
            f"Reason: {booking['reason']}; "
            f"Status: {booking['status']}"
        )
    return "\n".join(lines)

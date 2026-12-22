from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime, tool

from models.clinic_operations import PastVisit
from models.user_memory import ClinicUser
from repositories import user_visits
from tools._context import logged_in_user_id
from tools.errors import ToolError


CLINIC_TZ = ZoneInfo("America/Los_Angeles")


def _format_visit(visit: PastVisit) -> str:
    starts_at = visit.starts_at.astimezone(CLINIC_TZ).strftime(
        "%A, %B %d, %Y at %I:%M %p %Z"
    )
    return (
        f"Visit ID: {visit.id}\n"
        f"Appointment: {visit.booking_code}\n"
        f"Doctor: {visit.doctor_name}\n"
        f"When: {starts_at}\n"
        f"Reason: {visit.reason}\n"
        f"Summary: {visit.summary}"
    )


@tool
def get_past_visits(runtime: ToolRuntime[ClinicUser]) -> str:
    """Get this patient's visit summaries, newest updated visit first.

    Example: Call this when the patient asks what was discussed during an
    earlier visit.
    """
    visits = user_visits.get_by_user_id(logged_in_user_id(runtime))
    if not visits:
        return "No past visits are on file."
    return "\n\n".join(_format_visit(visit) for visit in visits)


@tool
def get_past_visits_by_id(
    visit_id: int,
    runtime: ToolRuntime[ClinicUser],
) -> str:
    """Get one saved visit by its visit ID, only if it belongs to this patient.

    Example: Use this to retrieve visit ID 12 after it appears in the visit list.
    """
    if visit_id < 1:
        raise ToolError("Visit ID must be a positive integer.")
    visit = user_visits.get_by_id(visit_id, logged_in_user_id(runtime))
    if visit is None:
        raise ToolError("No visit with that ID was found for your account.")
    return _format_visit(visit)

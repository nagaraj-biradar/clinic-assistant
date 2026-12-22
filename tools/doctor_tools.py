from datetime import date as Date
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime, tool

from models.user_memory import ClinicUser
from repositories import doctor_calendar, doctors, insurance_plans
from tools.errors import ToolError


CLINIC_TZ = ZoneInfo("America/Los_Angeles")


@tool
def get_insurance_details(runtime: ToolRuntime[ClinicUser]) -> str:
    """Look up the logged-in patient's insurance plan and acceptance status.

    Example: Call this before confirming whether the clinic accepts the patient's
    insurance.
    """
    plan_id = runtime.context.user.get("insurance_plan_id")
    if not isinstance(plan_id, int):
        return "No insurance plan is on file."
    plan = insurance_plans.find_by_id(plan_id)
    if plan is None:
        return "The insurance plan on file could not be found."
    acceptance = "accepted" if plan.accepted else "not accepted"
    return f"Insurance plan: {plan.name}. The clinic has this plan {acceptance}."


@tool
def get_doctors() -> str:
    """Get the clinic's active doctors, specialties, and IDs.

    Example: Call this to help match a patient's concern with a doctor.
    """
    available_doctors = doctors.get_all()
    if not available_doctors:
        return "No doctors are currently listed."
    return "\n".join(
        f"ID: {doctor.id}; {doctor.full_name}; "
        f"Specialty: {doctor.speciality} ({doctor.speciality_code})"
        for doctor in available_doctors
    )


@tool
def get_open_slots_for_doctor(
    doctor_id: int,
    date: str,
) -> str:
    """Get future open slots for a doctor on a clinic-local date.

    The date must be in YYYY-MM-DD format.
    Example: doctor_id 1 and date "2026-12-18".
    """
    try:
        clinic_date = Date.fromisoformat(date)
    except ValueError as exc:
        raise ToolError("Date must use YYYY-MM-DD format.") from exc
    if clinic_date.isoformat() != date:
        raise ToolError("Date must use YYYY-MM-DD format.")
    if doctor_id < 1:
        raise ToolError("Doctor ID must be a positive integer.")
    if doctors.find_by_id(doctor_id) is None:
        raise ToolError(f"No doctor with ID {doctor_id} was found.")

    start_of_day = datetime.combine(clinic_date, time.min, CLINIC_TZ)
    start_of_next_day = start_of_day + timedelta(days=1)
    slots = doctor_calendar.get_open_slots(
        doctor_id,
        start_of_day,
        start_of_next_day,
        datetime.now(CLINIC_TZ),
    )
    if not slots:
        return "No future open slots were found for that doctor on that date."
    return "\n".join(
        f"Calendar ID: {slot.id}; Doctor: {slot.doctor_name}; "
        f"Start: {slot.starts_at.astimezone(CLINIC_TZ):%Y-%m-%d %I:%M %p %Z}; "
        f"End: {slot.ends_at.astimezone(CLINIC_TZ):%I:%M %p %Z}"
        for slot in slots
    )

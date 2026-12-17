from langchain.tools import ToolRuntime, tool

from models.user_memory import ClinicUser
from repositories import user_facts, user_notes, user_preferences
from tools._context import logged_in_user_id


@tool
def get_user_facts(runtime: ToolRuntime[ClinicUser]) -> str:
    """Get the logged-in patient's saved lasting health facts.

    Example: Call this to check whether an allergy such as penicillin is already
    recorded before saving it.
    """
    return "\n".join(record.fact for record in runtime.context.facts) or (
        "No saved health facts."
    )


@tool
def save_user_fact(fact: str, runtime: ToolRuntime[ClinicUser]) -> str:
    """Save a lasting health detail the patient explicitly shared.

    Examples: "Allergic to penicillin"; "No longer takes metformin".
    """
    fact = fact.strip()
    if not fact:
        raise ValueError("A user fact cannot be empty.")

    user_id = logged_in_user_id(runtime)
    if any(record.fact.casefold() == fact.casefold() for record in runtime.context.facts):
        return "That fact is already on file."

    record = user_facts.create(user_id, fact)
    runtime.context.facts.append(record)
    return "Saved the health fact."


@tool
def get_user_preferences(runtime: ToolRuntime[ClinicUser]) -> str:
    """Get the logged-in patient's saved preferences.

    Example: Call this to check whether the patient already prefers morning
    appointments before saving a preference.
    """
    return "\n".join(
        record.preference for record in runtime.context.preferences
    ) or "No saved preferences."


@tool
def save_user_preference(preference: str, runtime: ToolRuntime[ClinicUser]) -> str:
    """Save how or when the patient prefers clinic services.

    Examples: "Prefers morning appointments"; "Prefers appointment reminders by email".
    """
    preference = preference.strip()
    if not preference:
        raise ValueError("A user preference cannot be empty.")

    user_id = logged_in_user_id(runtime)
    if any(
        record.preference.casefold() == preference.casefold()
        for record in runtime.context.preferences
    ):
        return "That preference is already on file."

    record = user_preferences.create(user_id, preference)
    runtime.context.preferences.append(record)
    return "Saved the preference."


@tool
def get_user_notes(runtime: ToolRuntime[ClinicUser]) -> str:
    """Get the logged-in patient's saved useful observations.

    Example: Call this to check whether the patient's concern about needles is
    already recorded before saving it.
    """
    return "\n".join(record.note for record in runtime.context.notes) or (
        "No saved notes."
    )


@tool
def save_user_note(note: str, runtime: ToolRuntime[ClinicUser]) -> str:
    """Save another useful observation the patient explicitly shared.

    Examples: "Nervous about needles"; "Would like a wheelchair-accessible room".
    """
    note = note.strip()
    if not note:
        raise ValueError("A user note cannot be empty.")

    user_id = logged_in_user_id(runtime)
    if any(record.note.casefold() == note.casefold() for record in runtime.context.notes):
        return "That note is already on file."

    record = user_notes.create(user_id, note)
    runtime.context.notes.append(record)
    return "Saved the note."

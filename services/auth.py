import bcrypt

from models.user import User
from models.user_memory import ClinicUser
from repositories import user_facts, user_notes, user_preferences
from repositories.users import find_by_email


def check_login(email: str, password: str) -> User | None:
    """Return the user if the email and password are right, otherwise None.

    A wrong email and a wrong password both give None, so callers can show the
    same "Invalid email or password" message for either.
    """
    user = find_by_email(email)
    if (
        user
        and user.password_hash
        and bcrypt.checkpw(password.encode(), user.password_hash.encode())
    ):
        return user
    return None


def load_clinic_user(user: User) -> ClinicUser:
    """Load the user's profile, facts, preferences and notes (once, after login)."""
    facts = user_facts.get_by_user_id(user.id)
    preferences = user_preferences.get_by_user_id(user.id)
    notes = user_notes.get_by_user_id(user.id)
    profile = user.profile_without_password()
    profile.pop("insurance_member_id", None)
    return ClinicUser(
        profile=profile,
        facts=facts,
        preferences=preferences,
        notes=notes,
    )
import sys
from uuid import uuid4

import bcrypt
from dotenv import load_dotenv

load_dotenv()

from config.database import DatabaseConnectionError
from agents.clinic_agent import ask
from models.user import User
from models.user_memory import ClinicUser
from repositories.users import find_by_email
from repositories.user_facts import get_by_user_id as get_user_facts
from repositories.user_notes import get_by_user_id as get_user_notes
from repositories.user_preferences import get_by_user_id as get_user_preferences


def login() -> User:
    while True:
        email = input("Email: ").strip()
        password = input("Password: ").strip()
        user = find_by_email(email)

        if user is None or not bcrypt.checkpw(
            password.encode("utf-8"),
            user.password_hash.encode("utf-8"),
        ):
            print("Invalid email or password")
            continue

        print(f"Welcome, {user.full_name} ({user.role}).")
        # print("User:")
        # for key, value in user.profile_without_password().items():
        #     print(f"  {key}: {value}")
        return user

def load_clinic_user(user: User) -> ClinicUser:
    """Load the user profile, facts, preferences, and notes once after login."""
    facts = get_user_facts(user.id)
    preferences = get_user_preferences(user.id)
    notes = get_user_notes(user.id)
    return ClinicUser(
        profile=user.profile_without_password(),
        facts=facts,
        preferences=preferences,
        notes=notes,
    )


def main() -> None:
    reconfigure_stdout = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure_stdout):
        reconfigure_stdout(encoding="utf-8", errors="replace")
    load_dotenv()

    print("Clinic Assistant")
    user = login()

    clinic_user = load_clinic_user(user)

    thread_id = str(uuid4())
    while True:
        question = input("You: ").strip()
        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            break

        llm_answer = ask(question, clinic_user, thread_id)
        print(f"Assistant: {llm_answer}")


if __name__ == "__main__":
    try:
        main()
    except DatabaseConnectionError as exc:
        print(f"Clinic Assistant stopped: {exc}", file=sys.stderr)
        sys.exit(1)

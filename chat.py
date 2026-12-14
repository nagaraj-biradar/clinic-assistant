import sys
from uuid import uuid4
from dotenv import load_dotenv
load_dotenv()

import bcrypt
from dotenv import load_dotenv

from agents.clinic_agent import ask
from models.user import User
from repositories.users import find_by_email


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
        print("User:")
        for key, value in user.profile_without_password().items():
            print(f"  {key}: {value}")
        return user


def main() -> None:
    reconfigure_stdout = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure_stdout):
        reconfigure_stdout(encoding="utf-8", errors="replace")
    load_dotenv()

    print("Clinic Assistant")
    user = login()
    thread_id = str(uuid4())
    while True:
        question = input("You: ").strip()
        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            break

        llm_answer = ask(question, user, thread_id)
        print(f"Assistant: {llm_answer}")


if __name__ == "__main__":
    main()

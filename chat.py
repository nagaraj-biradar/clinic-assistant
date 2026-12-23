import sys
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()

from config.database import DatabaseConnectionError
from models.user import User
from services.auth import check_login, load_clinic_user
from services.chats import ask_and_save 


def login() -> User:
    while True:
        email = input("Email: ").strip()
        password = input("Password: ").strip()
        user = check_login(email, password)

        if user is None:
            print("Invalid email or password")
            continue

        print(f"Welcome, {user.full_name} ({user.role}).")
        # print("User:")
        # for key, value in user.profile_without_password().items():
        #     print(f"  {key}: {value}")
        return user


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

        result = ask_and_save(question, clinic_user, thread_id)
        print(f"Assistant: {result['reply']}")


if __name__ == "__main__":
    try:
        main()
    except DatabaseConnectionError as exc:
        print(f"Clinic Assistant stopped: {exc}", file=sys.stderr)
        sys.exit(1)

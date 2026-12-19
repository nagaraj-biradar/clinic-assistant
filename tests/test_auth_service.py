import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from models.user import User
from services.auth import load_clinic_user


class AuthServiceTests(unittest.TestCase):
    def test_load_clinic_user_builds_a_safe_profile(self) -> None:
        now = datetime.now(timezone.utc)
        user = User(
            id=3,
            role="patient",
            full_name="Patient Example",
            email="patient@example.com",
            phone="555-0101",
            date_of_birth=None,
            insurance_plan_id=4,
            insurance_member_id="private-member-id",
            insurance_plan_name="Example Plan",
            insurance_plan_accepted=True,
            password_hash="private-password-hash",
            created_at=now,
            created_by=None,
            updated_at=now,
            updated_by=None,
            void_sw=False,
        )

        with (
            patch("services.auth.user_facts.get_by_user_id", return_value=[]) as facts,
            patch(
                "services.auth.user_preferences.get_by_user_id",
                return_value=[],
            ) as preferences,
            patch("services.auth.user_notes.get_by_user_id", return_value=[]) as notes,
        ):
            clinic_user = load_clinic_user(user)

        self.assertEqual(clinic_user.profile["full_name"], "Patient Example")
        self.assertNotIn("password_hash", clinic_user.profile)
        self.assertNotIn("insurance_member_id", clinic_user.profile)
        facts.assert_called_once_with(3)
        preferences.assert_called_once_with(3)
        notes.assert_called_once_with(3)


if __name__ == "__main__":
    unittest.main()

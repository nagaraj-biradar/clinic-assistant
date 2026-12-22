import os
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from models.user_memory import ClinicUser, UserFact
from tools.memory_tools import save_user_fact


class MemoryToolTests(unittest.TestCase):
    def test_saves_explicit_fact_for_authenticated_user_and_updates_context(self) -> None:
        now = datetime.now(timezone.utc)
        fact = UserFact(
            id=5,
            user_id=23,
            fact="Allergic to penicillin",
            created_at=now,
            created_by=23,
            updated_at=now,
            updated_by=23,
            void_sw=False,
        )
        context = ClinicUser(
            profile={"id": 23, "role": "patient"},
            facts=[],
            notes=[],
            preferences=[],
        )

        with patch(
            "tools.memory_tools.user_facts.create",
            return_value=fact,
        ) as create:
            result = save_user_fact.func(
                "  Allergic to penicillin  ",
                Mock(context=context),
            )

        self.assertEqual(result, "Saved the health fact.")
        create.assert_called_once_with(23, "Allergic to penicillin")
        self.assertEqual(context.facts, [fact])

    def test_does_not_insert_a_duplicate_fact(self) -> None:
        now = datetime.now(timezone.utc)
        fact = UserFact(
            id=5,
            user_id=23,
            fact="Allergic to penicillin",
            created_at=now,
            created_by=23,
            updated_at=now,
            updated_by=23,
            void_sw=False,
        )
        context = ClinicUser(
            profile={"id": 23, "role": "patient"},
            facts=[fact],
            notes=[],
            preferences=[],
        )

        with patch("tools.memory_tools.user_facts.create") as create:
            result = save_user_fact.func(
                "allergic to penicillin",
                Mock(context=context),
            )

        self.assertEqual(result, "That fact is already on file.")
        create.assert_not_called()


if __name__ == "__main__":
    unittest.main()

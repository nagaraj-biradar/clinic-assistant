import os
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from repositories import user_facts


class UserFactsRepositoryTests(unittest.TestCase):
    def test_create_inserts_fact_with_patient_audit_fields(self) -> None:
        now = datetime.now(timezone.utc)
        row = (5, 23, "Allergic to penicillin", now, 23, now, 23, False)
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = row

        with patch("repositories.user_facts.connection", connection):
            fact = user_facts.create(23, "Allergic to penicillin")

        self.assertEqual(fact.id, 5)
        self.assertEqual(fact.user_id, 23)
        self.assertEqual(fact.fact, "Allergic to penicillin")
        query, parameters = cursor.execute.call_args.args
        self.assertIn("INSERT INTO user_facts", query)
        self.assertEqual(parameters, (23, "Allergic to penicillin", 23, 23))
        connection.transaction.assert_called_once()


if __name__ == "__main__":
    unittest.main()

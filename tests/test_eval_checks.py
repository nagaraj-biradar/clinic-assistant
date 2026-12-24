import os
import unittest

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

from evals.checks import tool_succeeded


class EvalCheckTests(unittest.TestCase):
    def test_tool_succeeded_reads_the_agent_status_field(self) -> None:
        run = {
            "tool_calls": [
                {
                    "name": "book_appointment",
                    "args": {},
                    "result": "Appointment booked.",
                    "status": "success",
                }
            ]
        }

        self.assertEqual(
            tool_succeeded(run, "book_appointment"),
            (True, "book_appointment succeeded"),
        )

    def test_tool_succeeded_rejects_an_error_status(self) -> None:
        run = {
            "tool_calls": [
                {
                    "name": "book_appointment",
                    "args": {},
                    "result": "The tool failed.",
                    "status": "error",
                }
            ]
        }

        self.assertEqual(
            tool_succeeded(run, "book_appointment"),
            (False, "book_appointment was called but did not succeed"),
        )


if __name__ == "__main__":
    unittest.main()

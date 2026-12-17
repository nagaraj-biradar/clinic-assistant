import unittest

from tools import clinic_tools
from tools.intake_tools import (
    save_intake_answer,
    save_intake_description,
    save_intake_response,
)


class IntakeToolAliasTests(unittest.TestCase):
    def test_intake_save_aliases_share_the_guarded_tool_schema(self) -> None:
        for alias in (save_intake_response, save_intake_description):
            with self.subTest(alias=alias.name):
                self.assertIn(alias, clinic_tools)
                self.assertEqual(alias.args, save_intake_answer.args)


if __name__ == "__main__":
    unittest.main()

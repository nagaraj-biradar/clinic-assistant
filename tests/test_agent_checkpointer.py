import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")

import agents.clinic_agent as clinic_agent


class AgentCheckpointerTests(unittest.TestCase):
    def test_setup_runs_once_for_a_thread_local_agent(self) -> None:
        previous_agent = clinic_agent._agent_local.agent
        previous_setup_state = clinic_agent._checkpointer_setup_complete
        clinic_agent._agent_local.agent = None
        clinic_agent._checkpointer_setup_complete = False

        fake_connection = Mock()
        fake_checkpointer = Mock()
        fake_agent = Mock()
        try:
            with (
                patch.object(
                    clinic_agent.checkpoint_conn,
                    "get_connection",
                    return_value=fake_connection,
                ),
                patch.object(
                    clinic_agent,
                    "PostgresSaver",
                    return_value=fake_checkpointer,
                ) as saver_factory,
                patch.object(
                    clinic_agent,
                    "_create_agent",
                    return_value=fake_agent,
                ) as agent_factory,
            ):
                first = clinic_agent._get_agent()
                second = clinic_agent._get_agent()

            self.assertIs(first, fake_agent)
            self.assertIs(second, fake_agent)
            saver_factory.assert_called_once_with(fake_connection)
            fake_checkpointer.setup.assert_called_once_with()
            agent_factory.assert_called_once_with(fake_checkpointer)
        finally:
            clinic_agent._agent_local.agent = previous_agent
            clinic_agent._checkpointer_setup_complete = previous_setup_state


if __name__ == "__main__":
    unittest.main()

from concurrent.futures import ThreadPoolExecutor
import threading
import unittest
from unittest.mock import Mock, patch

import psycopg
from psycopg.rows import dict_row

from config.database import DatabaseConnectionError, LazyConnection


class LazyConnectionTests(unittest.TestCase):
    def test_connections_are_isolated_per_thread(self) -> None:
        connection = LazyConnection()
        barrier = threading.Barrier(2)

        def get_connection_pair() -> tuple[object, object]:
            first = connection._get_connection()
            barrier.wait(timeout=5)
            second = connection._get_connection()
            return first, second

        with patch("config.database.psycopg.connect") as connect:
            connect.side_effect = lambda *args, **kwargs: Mock(closed=False)
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(lambda _: get_connection_pair(), range(2)))

        self.assertIs(results[0][0], results[0][1])
        self.assertIs(results[1][0], results[1][1])
        self.assertIsNot(results[0][0], results[1][0])
        self.assertEqual(connect.call_count, 2)

    def test_final_connection_error_preserves_operational_cause(self) -> None:
        connection_error = psycopg.OperationalError("database host lookup failed")
        connection = LazyConnection()

        with (
            patch(
                "config.database.psycopg.connect",
                side_effect=connection_error,
            ) as connect,
            patch("config.database.time.sleep"),
            self.assertRaises(DatabaseConnectionError) as raised,
        ):
            connection._get_connection()

        self.assertEqual(connect.call_count, 3)
        self.assertIs(raised.exception.__cause__, connection_error)

    def test_checkpoint_connection_uses_autocommit_and_dict_rows(self) -> None:
        connection = LazyConnection(autocommit=True, row_factory=dict_row)
        with patch("config.database.psycopg.connect") as connect:
            connect.return_value = Mock(closed=False)
            connection.get_connection()

        self.assertTrue(connect.call_args.kwargs["autocommit"])
        self.assertIs(connect.call_args.kwargs["row_factory"], dict_row)


if __name__ == "__main__":
    unittest.main()

import os
import threading
import time
from contextlib import AbstractContextManager
from pathlib import Path

import psycopg
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

database_url = os.environ.get("DATABASE_URL")
if not database_url:
    raise RuntimeError("DATABASE_URL is not set in .env")
DATABASE_URL: str = database_url


class DatabaseConnectionError(RuntimeError):
    """Raised when a database connection cannot be established."""


class LazyConnection:
    def __init__(self) -> None:
        self._thread_local = threading.local()

    def cursor(self, *args, **kwargs) -> psycopg.Cursor:
        return self._get_connection().cursor(*args, **kwargs)

    def transaction(self) -> AbstractContextManager[psycopg.Transaction]:
        return self._get_connection().transaction()

    def close(self) -> None:
        connection = getattr(self._thread_local, "connection", None)
        if connection is not None:
            connection.close()
            self._thread_local.connection = None

    def _get_connection(self) -> psycopg.Connection:
        connection = getattr(self._thread_local, "connection", None)
        if connection is not None and not connection.closed:
            return connection

        for attempt in range(3):
            try:
                connection = psycopg.connect(
                    DATABASE_URL,
                    connect_timeout=15,
                )
                self._thread_local.connection = connection
                return connection
            except psycopg.OperationalError as exc:
                if attempt == 2:
                    raise DatabaseConnectionError(
                        "Unable to connect to the clinic database. "
                        "Check your network and DATABASE_URL."
                    ) from exc
                time.sleep(2)
        raise DatabaseConnectionError(
            "Unable to establish a clinic database connection."
        )


connection = LazyConnection()

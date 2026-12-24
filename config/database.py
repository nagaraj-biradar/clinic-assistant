import os
import threading
import time
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Generic, TypeVar, cast

import psycopg
from psycopg_pool import ConnectionPool
from psycopg.rows import RowFactory, dict_row, tuple_row
from dotenv import load_dotenv

_Row = TypeVar("_Row")


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

database_url = os.environ.get("DATABASE_URL")
if not database_url:
    raise RuntimeError("DATABASE_URL is not set in .env")
DATABASE_URL: str = database_url


class DatabaseConnectionError(RuntimeError):
    """Raised when a database connection cannot be established."""


class LazyConnection(Generic[_Row]):
    def __init__(
        self,
        *,
        autocommit: bool = False,
        row_factory: RowFactory[_Row] = tuple_row,
    ) -> None:
        self._thread_local = threading.local()
        self._autocommit = autocommit
        self._row_factory = row_factory

    def cursor(self, *args, **kwargs) -> psycopg.Cursor[_Row]:
        return self._get_connection().cursor(*args, **kwargs)

    def get_connection(self) -> psycopg.Connection[_Row]:
        return self._get_connection()

    def transaction(self) -> AbstractContextManager[psycopg.Transaction]:
        return self._get_connection().transaction()

    def close(self) -> None:
        connection = getattr(self._thread_local, "connection", None)
        if connection is not None:
            connection.close()
            self._thread_local.connection = None

    def _get_connection(self) -> psycopg.Connection[_Row]:
        connection = getattr(self._thread_local, "connection", None)
        if connection is not None and not connection.closed:
            return connection

        for attempt in range(3):
            try:
                connection = cast(
                    psycopg.Connection[_Row],
                    psycopg.connect(
                        DATABASE_URL,
                        connect_timeout=15,
                        autocommit=self._autocommit,
                        row_factory=cast(Any, self._row_factory),
                    ),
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


connection: LazyConnection[tuple[Any, ...]] = LazyConnection(row_factory=tuple_row)
checkpoint_conn: LazyConnection[dict[str, Any]] = LazyConnection(
    autocommit=True,
    row_factory=dict_row,
)

_checkpoint_pool_lock = threading.Lock()
_checkpoint_pool: ConnectionPool[dict[str, Any]] | None = None


def get_checkpoint_pool() -> ConnectionPool[dict[str, Any]]:
    global _checkpoint_pool
    with _checkpoint_pool_lock:
        if _checkpoint_pool is None:
            pool = ConnectionPool(
                DATABASE_URL,
                kwargs={"autocommit": True, "row_factory": dict_row},
                min_size=1,
                max_size=10,
                open=False,
            )
            pool.open(wait=True, timeout=15)
            _checkpoint_pool = pool
        return _checkpoint_pool


conn = psycopg.connect(
    os.environ["DATABASE_URL"],
    autocommit=True,
    row_factory=dict_row,
)
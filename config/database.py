from pathlib import Path
import os
import time

import psycopg
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set in .env")


class LazyConnection:
    def __init__(self) -> None:
        self._connection = None

    def cursor(self, *args, **kwargs):
        return self._get_connection().cursor(*args, **kwargs)

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def _get_connection(self):
        if self._connection is not None and not self._connection.closed:
            return self._connection

        for attempt in range(3):
            try:
                self._connection = psycopg.connect(
                    DATABASE_URL,
                    connect_timeout=15,
                )
                return self._connection
            except psycopg.OperationalError:
                if attempt == 2:
                    raise RuntimeError(
                        "Unable to connect to the clinic database. "
                        "Check your network and DATABASE_URL."
                    )
                time.sleep(2)


connection = LazyConnection()

"""SQLite connection setup and transactions."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from price_pulse.core.exceptions import DatabaseBusyError

BUSY_TIMEOUT_MS = 5000


class Database:
    """Owns one SQLite connection and hands out transactions.

    The connection runs in autocommit mode (isolation_level=None) so
    transactions are explicit: `with db.transaction(): ...`. Nested calls join
    the outer transaction, so a service can group several repository writes
    and have them all commit or all roll back.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._depth = 0

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if self._depth:
            self._depth += 1
            try:
                yield self.conn
            finally:
                self._depth -= 1
            return

        try:
            self.conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc) or "busy" in str(exc):
                raise DatabaseBusyError(
                    "the database is busy (another Price Pulse program is writing); try again shortly"
                ) from exc
            raise
        self._depth = 1
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")
        finally:
            self._depth = 0

    def close(self) -> None:
        self.conn.close()


def connect(path: str | Path, *, busy_timeout_ms: int = BUSY_TIMEOUT_MS) -> Database:
    """Open (and create if needed) the database with safe settings.

    path may be ":memory:" for tests.
    """
    in_memory = str(path) == ":memory:"
    if not in_memory:
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    # check_same_thread=False: the scheduler runs jobs on one worker thread (never
    # two at once, see scheduler/runner.py), so the connection is never shared concurrently.
    conn = sqlite3.connect(
        str(path), isolation_level=None, timeout=busy_timeout_ms / 1000, check_same_thread=False
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
    if not in_memory:
        conn.execute("PRAGMA journal_mode = WAL")  # readers don't block the writer
        conn.execute("PRAGMA synchronous = NORMAL")
    return Database(conn)

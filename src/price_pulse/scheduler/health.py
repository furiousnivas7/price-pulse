"""Health checks for Docker (`price-pulse health`), Phase 11 (D-067).

The scheduler writes a heartbeat file after every tick. A scheduler that is alive
but stuck stops updating it, which a process check alone would miss.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from price_pulse.database.migrations import MIGRATIONS


def heartbeat_path(database_path: str | Path) -> Path:
    return Path(f"{database_path}.heartbeat")


def write_heartbeat(database_path: str | Path, now: datetime | None = None) -> None:
    if str(database_path) == ":memory:":
        return
    path = heartbeat_path(database_path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text((now or datetime.now(UTC)).isoformat())
    os.replace(tmp, path)  # atomic: a reader never sees half a timestamp


def read_heartbeat(database_path: str | Path) -> datetime | None:
    try:
        return datetime.fromisoformat(heartbeat_path(database_path).read_text().strip())
    except (OSError, ValueError):
        return None


def max_heartbeat_age(tick_minutes: int) -> timedelta:
    # Three missed ticks, but at least 15 minutes: one slow round of checks is not a failure.
    return max(timedelta(minutes=3 * tick_minutes), timedelta(minutes=15))


def check_health(
    database_path: str | Path,
    *,
    tick_minutes: int,
    scheduler: bool,
    now: datetime | None = None,
) -> list[str]:
    """Problems found (empty list = healthy). Opens the database read-only."""
    path = Path(database_path)
    if not path.is_file():
        return [f"no database at {path}"]
    problems: list[str] = []
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            conn.execute("SELECT count(*) FROM products").fetchone()
        finally:
            conn.close()
        if version != len(MIGRATIONS):
            problems.append(f"database schema is v{version}, expected v{len(MIGRATIONS)}")
    except sqlite3.Error as exc:
        problems.append(f"database can't be read: {exc}")

    if scheduler:
        beat = read_heartbeat(path)
        now = now or datetime.now(UTC)
        if beat is None:
            problems.append("no scheduler heartbeat yet")
        elif now - beat > max_heartbeat_age(tick_minutes):
            minutes = int((now - beat).total_seconds() // 60)
            problems.append(f"scheduler heartbeat is {minutes} min old (stuck or stopped)")
    return problems

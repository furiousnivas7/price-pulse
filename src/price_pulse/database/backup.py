"""Backups and restore for the SQLite database (Phase 11, D-066).

Uses SQLite's online backup API, so a backup taken while the scheduler is writing
is still a consistent snapshot (a plain file copy of a WAL database may not be).
Every backup is checked with `PRAGMA integrity_check` before it counts.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from price_pulse.core.exceptions import PricePulseError
from price_pulse.database.migrations import MIGRATIONS

BACKUP_PATTERN = re.compile(r"^price_pulse-\d{8}-\d{6}\.db$")


class BackupError(PricePulseError):
    """A backup could not be made, verified or restored."""


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    size_bytes: int
    products: int
    prices: int
    pruned: tuple[Path, ...] = ()


def default_backup_dir(database_path: str | Path) -> Path:
    return Path(database_path).parent / "backups"


def _open(path: Path, *, read_only: bool) -> sqlite3.Connection:
    uri = f"file:{path}?mode=ro" if read_only else str(path)
    try:
        return sqlite3.connect(uri, uri=read_only, timeout=30, isolation_level=None)
    except sqlite3.Error as exc:
        raise BackupError(f"can't open {path}: {exc}") from exc


def verify(path: str | Path) -> tuple[int, int]:
    """Check a database file is intact, has a schema version this app knows, and has our
    tables. Returns (products, prices)."""
    path = Path(path)
    if not path.is_file():
        raise BackupError(f"{path} does not exist")
    conn = _open(path, read_only=True)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise BackupError(f"{path.name} is damaged: {result}")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if not 1 <= version <= len(MIGRATIONS):
            raise BackupError(
                f"{path.name} has schema v{version}; this Price Pulse reads v1 to v{len(MIGRATIONS)}"
            )
        products = conn.execute("SELECT count(*) FROM products").fetchone()[0]
        prices = conn.execute("SELECT count(*) FROM price_history").fetchone()[0]
        return products, prices
    except sqlite3.DatabaseError as exc:
        raise BackupError(f"{path.name} is not a Price Pulse database: {exc}") from exc
    finally:
        conn.close()


def backup(
    database_path: str | Path,
    backup_dir: str | Path | None = None,
    *,
    keep: int = 7,
    now: datetime | None = None,
) -> BackupInfo:
    """Snapshot the database into backup_dir, verify it, and keep the newest `keep` backups."""
    source = Path(database_path)
    if not source.is_file():
        raise BackupError(f"no database at {source}")
    target_dir = Path(backup_dir) if backup_dir else default_backup_dir(source)
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    target = target_dir / f"price_pulse-{stamp}.db"
    partial = target.with_suffix(".db.partial")

    src, dst = _open(source, read_only=False), _open(partial, read_only=False)
    try:
        src.backup(dst)
    except sqlite3.Error as exc:
        dst.close()
        partial.unlink(missing_ok=True)
        raise BackupError(f"backup failed: {exc}") from exc
    finally:
        src.close()
    dst.close()

    try:
        products, prices = verify(partial)
    except BackupError:
        partial.unlink(missing_ok=True)
        raise
    partial.replace(target)  # only a verified file gets the real name
    return BackupInfo(target, target.stat().st_size, products, prices, prune(target_dir, keep))


def list_backups(backup_dir: str | Path) -> list[Path]:
    """Backups in the folder, oldest first (the timestamp in the name sorts by time)."""
    folder = Path(backup_dir)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if BACKUP_PATTERN.match(p.name))


def prune(backup_dir: str | Path, keep: int) -> tuple[Path, ...]:
    if keep < 1:
        raise BackupError("keep must be at least 1")
    old = list_backups(backup_dir)[:-keep]
    for path in old:
        path.unlink()
    return tuple(old)


def restore(backup_path: str | Path, database_path: str | Path, *, now: datetime | None = None) -> Path:
    """Replace the database's contents with a verified backup.

    The current database is first saved next to it as *.before-restore-<time>.db, so a
    restore can itself be undone. Stop the scheduler first (the CLI checks its lock).
    Returns the path of that safety copy.
    """
    backup_path, database_path = Path(backup_path), Path(database_path)
    verify(backup_path)
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    safety = database_path.with_name(f"{database_path.stem}.before-restore-{stamp}.db")
    if database_path.is_file():
        current, copy = _open(database_path, read_only=False), _open(safety, read_only=False)
        try:
            current.backup(copy)
        finally:
            current.close()
            copy.close()

    src, dst = _open(backup_path, read_only=True), _open(database_path, read_only=False)
    try:
        src.backup(dst)  # page-by-page through SQLite: safe even with the dashboard reading
    except sqlite3.Error as exc:
        raise BackupError(f"restore failed, the database is unchanged or can be put back from {safety}: {exc}") from exc
    finally:
        src.close()
        dst.close()
    return safety

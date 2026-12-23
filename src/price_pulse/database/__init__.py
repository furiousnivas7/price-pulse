"""SQLite persistence: connection, migrations and repositories."""

from price_pulse.database.connection import Database, connect
from price_pulse.database.migrations import SchemaVersionError, migrate, schema_version
from price_pulse.database.repositories import (
    SqliteNotificationRepository,
    SqlitePriceHistoryRepository,
    SqliteProductRepository,
    SqliteScheduleRepository,
)

__all__ = [
    "Database",
    "SchemaVersionError",
    "SqliteNotificationRepository",
    "SqlitePriceHistoryRepository",
    "SqliteProductRepository",
    "SqliteScheduleRepository",
    "connect",
    "migrate",
    "schema_version",
]

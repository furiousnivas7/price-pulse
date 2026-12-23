"""Schema migrations, versioned with SQLite's PRAGMA user_version.

To change the schema, append a new script to MIGRATIONS. Never edit one that
has already shipped: existing databases have already run it.

Money is stored as INTEGER minor units (cents) so SQL MIN/MAX/ORDER BY are
correct and no floats are ever involved (docs/DECISIONS.md D-024).
Timestamps are UTC ISO-8601 text with microseconds, so they sort correctly.
"""

from __future__ import annotations

from price_pulse.database.connection import Database

V1_INITIAL = """
CREATE TABLE products (
    id                   INTEGER PRIMARY KEY,
    store                TEXT    NOT NULL,
    store_product_id     TEXT    NOT NULL,
    url                  TEXT    NOT NULL UNIQUE,
    name                 TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    target_price_minor   INTEGER NOT NULL CHECK (target_price_minor > 0),
    currency             TEXT    NOT NULL CHECK (currency IN ('LKR', 'USD')),
    check_interval_hours INTEGER NOT NULL CHECK (check_interval_hours BETWEEN 1 AND 168),
    status               TEXT    NOT NULL CHECK (status IN ('active', 'paused')),
    created_at           TEXT    NOT NULL,
    updated_at           TEXT    NOT NULL,
    UNIQUE (store, store_product_id)
);

CREATE TABLE price_history (
    id          INTEGER PRIMARY KEY,
    product_id  INTEGER NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    price_minor INTEGER CHECK (price_minor IS NULL OR price_minor > 0),
    currency    TEXT    CHECK (currency IS NULL OR currency IN ('LKR', 'USD')),
    available   INTEGER CHECK (available IS NULL OR available IN (0, 1)),
    checked_at  TEXT    NOT NULL,
    source      TEXT    NOT NULL CHECK (source IN ('saved_page', 'fetched')),
    CHECK ((price_minor IS NULL) = (currency IS NULL))
);
CREATE INDEX ix_price_history_product_time ON price_history (product_id, checked_at);

CREATE TABLE notifications (
    id               INTEGER PRIMARY KEY,
    product_id       INTEGER NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    price_history_id INTEGER REFERENCES price_history (id) ON DELETE SET NULL,
    message          TEXT    NOT NULL CHECK (length(message) > 0),
    status           TEXT    NOT NULL CHECK (status IN ('pending', 'sent', 'failed')),
    attempts         INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    last_error       TEXT,
    created_at       TEXT    NOT NULL,
    sent_at          TEXT,
    CHECK ((status = 'sent') = (sent_at IS NOT NULL))
);
CREATE INDEX ix_notifications_product_time ON notifications (product_id, created_at);
"""

# v2 (Phase 06): remember the price each alert was about, so "dropped further
# since the last alert" can be decided without joining price_history.
V2_NOTIFICATION_PRICE = """
ALTER TABLE notifications ADD COLUMN price_minor INTEGER CHECK (price_minor IS NULL OR price_minor > 0);
CREATE INDEX ix_notifications_status ON notifications (status);
"""

# v3 (Phase 07): when each product is next due, and a log of every check
# (successful or failed) for the dashboard's success/failure counts.
V3_CHECK_SCHEDULE = """
CREATE TABLE check_schedule (
    product_id           INTEGER PRIMARY KEY REFERENCES products (id) ON DELETE CASCADE,
    next_check_at        TEXT    NOT NULL,
    consecutive_failures INTEGER NOT NULL DEFAULT 0 CHECK (consecutive_failures >= 0),
    last_checked_at      TEXT,
    last_status          TEXT    CHECK (last_status IS NULL OR last_status IN ('ok', 'failed')),
    last_error           TEXT
);
CREATE INDEX ix_check_schedule_next ON check_schedule (next_check_at);

CREATE TABLE check_log (
    id               INTEGER PRIMARY KEY,
    product_id       INTEGER NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    checked_at       TEXT    NOT NULL,
    status           TEXT    NOT NULL CHECK (status IN ('ok', 'failed')),
    error_type       TEXT,
    error            TEXT,
    price_history_id INTEGER REFERENCES price_history (id) ON DELETE SET NULL,
    CHECK ((status = 'ok') = (error_type IS NULL))
);
CREATE INDEX ix_check_log_product_time ON check_log (product_id, checked_at);
CREATE INDEX ix_check_log_time ON check_log (checked_at);
"""

# v4 (Phase 09): products you mark as the same item, for cross-store comparison.
V4_COMPARE_GROUP = """
ALTER TABLE products ADD COLUMN compare_group TEXT
    CHECK (compare_group IS NULL OR length(compare_group) BETWEEN 1 AND 80);
CREATE INDEX idx_products_compare_group ON products (compare_group) WHERE compare_group IS NOT NULL;
"""

MIGRATIONS: tuple[str, ...] = (V1_INITIAL, V2_NOTIFICATION_PRICE, V3_CHECK_SCHEDULE, V4_COMPARE_GROUP)


class SchemaVersionError(RuntimeError):
    """The database was created by a newer version of Price Pulse."""


def schema_version(db: Database) -> int:
    return db.conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(db: Database) -> int:
    """Apply any pending migrations, each in its own transaction. Returns the new version."""
    current = schema_version(db)
    latest = len(MIGRATIONS)
    if current > latest:
        raise SchemaVersionError(
            f"database schema is v{current} but this Price Pulse only knows up to v{latest}; upgrade the app"
        )
    for version in range(current + 1, latest + 1):
        with db.transaction() as conn:
            for statement in _split_statements(MIGRATIONS[version - 1]):
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {version}")
    return schema_version(db)


def _split_statements(script: str) -> list[str]:
    # executescript() would COMMIT our transaction, so run statements one by one.
    return [s.strip() for s in script.split(";") if s.strip()]

import sqlite3

import pytest

from price_pulse.database import SchemaVersionError, connect, migrate, schema_version
from price_pulse.database.migrations import MIGRATIONS

NOW = "2026-12-23T10:00:00.000000+00:00"


@pytest.fixture
def db():
    database = connect(":memory:")
    migrate(database)
    yield database
    database.close()


def insert_product(conn, url="https://www.daraz.lk/products/a-i1.html", spid="1", **overrides):
    row = dict(
        store="daraz", store_product_id=spid, url=url, name="A", target_price_minor=10000, currency="LKR",
        check_interval_hours=6, status="active", created_at=NOW, updated_at=NOW,
    )
    row.update(overrides)
    cols = ", ".join(row)
    cur = conn.execute(f"INSERT INTO products ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return cur.lastrowid


def tables(db):
    return {r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_migrate_creates_schema_and_sets_version(db):
    assert {"products", "price_history", "notifications", "check_schedule", "check_log"} <= tables(db)
    assert schema_version(db) == len(MIGRATIONS) == 4


def test_migrate_is_idempotent(db):
    assert migrate(db) == len(MIGRATIONS)
    assert migrate(db) == len(MIGRATIONS)


def test_upgrade_from_v1_keeps_existing_data(monkeypatch):
    import price_pulse.database.migrations as m

    database = connect(":memory:")
    monkeypatch.setattr(m, "MIGRATIONS", m.MIGRATIONS[:1])
    assert m.migrate(database) == 1
    pid = insert_product(database.conn)
    database.conn.execute(
        "INSERT INTO notifications (product_id, message, status, created_at) VALUES (?, 'old', 'pending', ?)",
        (pid, NOW),
    )
    monkeypatch.undo()

    assert migrate(database) == len(MIGRATIONS)
    row = database.conn.execute("SELECT message, price_minor FROM notifications").fetchone()
    assert tuple(row) == ("old", None)
    with pytest.raises(sqlite3.IntegrityError):
        database.conn.execute(
            "INSERT INTO notifications (product_id, message, status, created_at, price_minor) "
            "VALUES (?, 'x', 'pending', ?, 0)",
            (pid, NOW),
        )


def test_upgrade_from_v3_adds_empty_compare_group(monkeypatch):
    import price_pulse.database.migrations as m

    database = connect(":memory:")
    monkeypatch.setattr(m, "MIGRATIONS", m.MIGRATIONS[:3])
    assert m.migrate(database) == 3
    pid = insert_product(database.conn)
    monkeypatch.undo()

    assert migrate(database) == len(MIGRATIONS)
    assert database.conn.execute("SELECT compare_group FROM products WHERE id = ?", (pid,)).fetchone()[0] is None
    with pytest.raises(sqlite3.IntegrityError):
        database.conn.execute("UPDATE products SET compare_group = '' WHERE id = ?", (pid,))
    with pytest.raises(sqlite3.IntegrityError):
        database.conn.execute("UPDATE products SET compare_group = ? WHERE id = ?", ("x" * 81, pid))


def test_foreign_keys_are_enforced(db):
    assert db.conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute(
            "INSERT INTO price_history (product_id, price_minor, currency, checked_at, source) "
            "VALUES (999, 100, 'LKR', ?, 'fetched')",
            (NOW,),
        )


def test_file_database_uses_wal(tmp_path):
    database = connect(tmp_path / "sub" / "pp.db")  # parent folder is created
    assert database.conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    database.close()


@pytest.mark.parametrize(
    "overrides",
    [
        {"target_price_minor": 0},
        {"target_price_minor": -5},
        {"currency": "EUR"},
        {"status": "deleted"},
        {"check_interval_hours": 0},
        {"check_interval_hours": 169},
        {"name": ""},
    ],
)
def test_product_check_constraints(db, overrides):
    with pytest.raises(sqlite3.IntegrityError):
        insert_product(db.conn, **overrides)


def test_product_unique_constraints(db):
    insert_product(db.conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert_product(db.conn, spid="2")  # same url
    with pytest.raises(sqlite3.IntegrityError):
        insert_product(db.conn, url="https://daraz.lk/products/a-i1.html")  # same store + id


@pytest.mark.parametrize(
    "price_minor, currency",
    [(0, "LKR"), (-1, "LKR"), (100, None), (None, "LKR"), (100, "EUR")],
)
def test_price_history_rejects_zero_or_inconsistent_prices(db, price_minor, currency):
    pid = insert_product(db.conn)
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute(
            "INSERT INTO price_history (product_id, price_minor, currency, checked_at, source) VALUES (?, ?, ?, ?, 'fetched')",
            (pid, price_minor, currency, NOW),
        )


def test_unpriced_observation_allowed(db):
    pid = insert_product(db.conn)
    db.conn.execute(
        "INSERT INTO price_history (product_id, price_minor, currency, available, checked_at, source) "
        "VALUES (?, NULL, NULL, 0, ?, 'saved_page')",
        (pid, NOW),
    )


def test_notification_sent_requires_sent_at(db):
    pid = insert_product(db.conn)
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute(
            "INSERT INTO notifications (product_id, message, status, created_at) VALUES (?, 'x', 'sent', ?)",
            (pid, NOW),
        )


def test_deleting_product_cascades_to_history_and_notifications(db):
    pid = insert_product(db.conn)
    db.conn.execute(
        "INSERT INTO price_history (product_id, price_minor, currency, checked_at, source) VALUES (?, 100, 'LKR', ?, 'fetched')",
        (pid, NOW),
    )
    db.conn.execute(
        "INSERT INTO notifications (product_id, message, status, created_at) VALUES (?, 'x', 'pending', ?)", (pid, NOW)
    )
    db.conn.execute("DELETE FROM products WHERE id = ?", (pid,))
    assert db.conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0] == 0
    assert db.conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 0


def test_newer_schema_is_refused():
    database = connect(":memory:")
    database.conn.execute("PRAGMA user_version = 99")
    with pytest.raises(SchemaVersionError):
        migrate(database)


def test_failed_migration_rolls_back(monkeypatch):
    import price_pulse.database.migrations as m

    database = connect(":memory:")
    monkeypatch.setattr(m, "MIGRATIONS", ("CREATE TABLE ok (id INTEGER); CREATE TABLE broken (",))
    with pytest.raises(sqlite3.OperationalError):
        m.migrate(database)
    assert schema_version(database) == 0
    assert "ok" not in tables(database)


# ---------------------------------------------------------------- transactions
def test_transaction_commits(db):
    with db.transaction() as conn:
        insert_product(conn)
    assert db.conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 1


def test_transaction_rolls_back_on_error(db):
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            insert_product(conn)
            raise RuntimeError("boom")
    assert db.conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0


def test_nested_transactions_join_the_outer_one(db):
    with pytest.raises(RuntimeError):
        with db.transaction():
            with db.transaction() as conn:
                insert_product(conn)
            # the inner block has exited but nothing is committed yet
            raise RuntimeError("outer fails")
    assert db.conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0
    with db.transaction():  # still usable afterwards
        insert_product(db.conn)
    assert db.conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 1

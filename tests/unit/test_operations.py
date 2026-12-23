"""Phase 11: backup, restore, health check, heartbeat, dashboard address, Docker-network ntfy."""

import io
import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from price_pulse.app import build_app
from price_pulse.cli import dashboard_command, run
from price_pulse.config import ConfigError, load_settings
from price_pulse.database import backup as backups
from price_pulse.database.migrations import MIGRATIONS
from price_pulse.scheduler import build_scheduler, single_instance_lock
from price_pulse.scheduler.health import check_health, heartbeat_path, read_heartbeat, write_heartbeat
from price_pulse.scheduler.runner import BACKUP_JOB
from tests.conftest import DARAZ_URL, FIXTURES

PAGE = (FIXTURES / "daraz_in_stock.html").read_text(encoding="utf-8")
T0 = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path):
    """A real database file with one product and two prices."""
    path = tmp_path / "data" / "price_pulse.db"
    app = build_app(load_settings({}), database_path=path)
    p = app.products.add_product(DARAZ_URL, Decimal("650"), saved_html=PAGE).product
    app.monitor.record_added(p.id)
    app.monitor.check(p.id, saved_html=PAGE)
    app.close()
    return path


def counts(path):
    conn = sqlite3.connect(path)
    try:
        return tuple(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("products", "price_history"))
    finally:
        conn.close()


def cli(*argv, settings=None, answer="y"):
    out, err = io.StringIO(), io.StringIO()
    code = run(list(argv), settings=settings or load_settings({}), out=out, err=err, confirm=lambda _q: answer)
    return code, out.getvalue(), err.getvalue()


# ------------------------------------------------------------ backup


def test_backup_is_verified_and_named_by_time(db, tmp_path):
    info = backups.backup(db, tmp_path / "bk", now=T0)
    assert info.path.name == "price_pulse-20261223-100000.db"
    assert (info.products, info.prices) == (1, 2) == counts(info.path)
    assert not list((tmp_path / "bk").glob("*.partial"))


def test_backup_while_another_connection_is_writing(db, tmp_path):
    writer = sqlite3.connect(db, isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("UPDATE products SET name = 'changing'")
    try:
        info = backups.backup(db, tmp_path / "bk", now=T0)  # snapshot of the last committed state
    finally:
        writer.execute("ROLLBACK")
        writer.close()
    assert counts(info.path) == (1, 2)


def test_backup_keeps_only_the_newest(db, tmp_path):
    for day in range(5):
        info = backups.backup(db, tmp_path / "bk", keep=3, now=T0 + timedelta(days=day))
    names = [p.name for p in backups.list_backups(tmp_path / "bk")]
    assert names == ["price_pulse-20261225-100000.db", "price_pulse-20261226-100000.db", "price_pulse-20261227-100000.db"]
    assert len(info.pruned) == 1


def test_prune_ignores_other_files(tmp_path):
    folder = tmp_path / "bk"
    folder.mkdir()
    (folder / "notes.txt").write_text("mine")
    (folder / "price_pulse-20260101-000000.db").write_text("x")
    (folder / "price_pulse-20260102-000000.db").write_text("x")
    backups.prune(folder, 1)
    assert sorted(p.name for p in folder.iterdir()) == ["notes.txt", "price_pulse-20260102-000000.db"]


def test_backup_errors(tmp_path):
    with pytest.raises(backups.BackupError, match="no database"):
        backups.backup(tmp_path / "missing.db")
    with pytest.raises(backups.BackupError, match="at least 1"):
        backups.prune(tmp_path, 0)


def test_verify_rejects_damaged_and_foreign_files(tmp_path):
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"this is not sqlite" * 100)
    with pytest.raises(backups.BackupError):
        backups.verify(junk)
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE t (x)").connection.close()
    with pytest.raises(backups.BackupError, match="schema v0"):
        backups.verify(other)
    with pytest.raises(backups.BackupError, match="does not exist"):
        backups.verify(tmp_path / "nope.db")


# ------------------------------------------------------------ restore


def test_restore_round_trip_and_safety_copy(db, tmp_path):
    info = backups.backup(db, tmp_path / "bk", now=T0)
    app = build_app(load_settings({}), database_path=db)
    app.products.remove(1)  # disaster: the product and its history are gone
    app.close()
    assert counts(db) == (0, 0)

    safety = backups.restore(info.path, db, now=T0)
    assert counts(db) == (1, 2)  # back
    assert counts(safety) == (0, 0)  # and the state before the restore is kept


def test_restore_refuses_a_damaged_backup_and_leaves_the_database_alone(db, tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"garbage" * 1000)
    with pytest.raises(backups.BackupError):
        backups.restore(bad, db)
    assert counts(db) == (1, 2)


def test_cli_backup_list_and_restore(db, tmp_path):
    code, out, _ = cli("--db", str(db), "backup", "--keep", "2")
    assert code == 0 and "1 product(s), 2 price(s), verified" in out
    made = backups.list_backups(db.parent / "backups")
    assert len(made) == 1

    code, out, _ = cli("--db", str(db), "backup", "--list")
    assert code == 0 and "1 backup(s)" in out

    code, out, _ = cli("--db", str(db), "remove", "1", "--yes")
    assert counts(db) == (0, 0)
    code, out, _ = cli("--db", str(db), "restore", str(made[0]), answer="n")
    assert code == 1 and "Cancelled" in out and counts(db) == (0, 0)
    code, out, _ = cli("--db", str(db), "restore", str(made[0]))
    assert code == 0 and f"schema v{len(MIGRATIONS)}" in out and counts(db) == (1, 2)


def test_cli_restore_refused_while_scheduler_runs(db, tmp_path):
    info = backups.backup(db, tmp_path / "bk")
    with single_instance_lock(db):
        code, _, err = cli("--db", str(db), "restore", str(info.path), "--yes")
    assert code == 1 and "scheduler is running" in err


def test_restore_brings_an_old_backup_up_to_date(db, tmp_path):
    from price_pulse.database.migrations import _split_statements

    old = tmp_path / "v3.db"  # a backup made by the Phase 07 version (schema v3)
    conn = sqlite3.connect(old, isolation_level=None)
    for script in MIGRATIONS[:3]:
        for statement in _split_statements(script):
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 3")
    conn.close()
    code, out, err = cli("--db", str(db), "restore", str(old), "--yes")
    assert code == 0, err
    assert f"schema v{len(MIGRATIONS)}" in out
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT compare_group FROM products").fetchall() == []  # v4 column exists
    conn.close()


@pytest.mark.parametrize("version", [0, len(MIGRATIONS) + 1])
def test_restore_refuses_unknown_schema_before_touching_anything(db, tmp_path, version):
    odd = tmp_path / "odd.db"
    conn = sqlite3.connect(odd)
    conn.executescript(
        f"CREATE TABLE products (id INTEGER); CREATE TABLE price_history (id INTEGER); PRAGMA user_version = {version};"
    )
    conn.close()
    code, _, err = cli("--db", str(db), "restore", str(odd), "--yes")
    assert code == 1 and f"schema v{version}" in err
    assert counts(db) == (1, 2)
    assert not list(db.parent.glob("*.before-restore-*"))


def test_cli_backup_error_is_clean(tmp_path):
    code, _, err = cli("--db", str(tmp_path / "none.db"), "backup")
    assert code == 1 and "no database" in err


# ------------------------------------------------------------ health and heartbeat


def test_health_ok_and_problems(db):
    assert check_health(db, tick_minutes=5, scheduler=False) == []
    assert check_health(db, tick_minutes=5, scheduler=True, now=T0) == ["no scheduler heartbeat yet"]
    write_heartbeat(db, T0)
    assert read_heartbeat(db) == T0
    assert check_health(db, tick_minutes=5, scheduler=True, now=T0 + timedelta(minutes=14)) == []
    [problem] = check_health(db, tick_minutes=5, scheduler=True, now=T0 + timedelta(minutes=16))
    assert "16 min old" in problem


def test_health_missing_or_wrong_schema(tmp_path):
    assert check_health(tmp_path / "x.db", tick_minutes=5, scheduler=False) == [f"no database at {tmp_path / 'x.db'}"]
    old = tmp_path / "old.db"
    conn = sqlite3.connect(old)
    conn.executescript("CREATE TABLE products (id INTEGER); PRAGMA user_version = 2;")
    conn.close()
    assert check_health(old, tick_minutes=5, scheduler=False) == [f"database schema is v2, expected v{len(MIGRATIONS)}"]
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"nope" * 500)
    assert "can't be read" in check_health(junk, tick_minutes=5, scheduler=False)[0]


def test_health_never_creates_a_database(tmp_path):
    code, _, err = cli("--db", str(tmp_path / "new.db"), "health")
    assert code == 1 and "no database" in err
    assert not (tmp_path / "new.db").exists()


def test_cli_health(db):
    assert cli("--db", str(db), "health")[:2] == (0, "healthy\n")
    write_heartbeat(db)
    assert cli("--db", str(db), "health", "--scheduler")[0] == 0


def test_scheduler_tick_writes_heartbeat_even_when_the_tick_fails(db):
    from apscheduler.schedulers.background import BackgroundScheduler

    class BrokenWorker:
        def run_due(self):
            raise RuntimeError("bug")

    app = build_app(load_settings({}), database_path=db)
    try:
        scheduler = build_scheduler(BrokenWorker(), app.notifier, tick_minutes=5,
                                    scheduler_cls=BackgroundScheduler, database_path=db)
        scheduler.get_job("monitor").func()
    finally:
        app.close()
    assert heartbeat_path(db).exists()


def test_backup_job_is_daily_only_when_enabled(db):
    from apscheduler.schedulers.background import BackgroundScheduler

    app = build_app(load_settings({}), database_path=db)
    try:
        without = build_scheduler(app.worker, app.notifier, tick_minutes=5, scheduler_cls=BackgroundScheduler)
        assert without.get_job(BACKUP_JOB) is None
        calls = []
        with_backup = build_scheduler(app.worker, app.notifier, tick_minutes=5, scheduler_cls=BackgroundScheduler,
                                      backup=lambda: calls.append(1))
        job = with_backup.get_job(BACKUP_JOB)
        assert "hour='21'" in str(job.trigger) and "minute='30'" in str(job.trigger)  # 03:00 Sri Lanka
        job.func()
        assert calls == [1]
    finally:
        app.close()


# ------------------------------------------------------------ config for Docker


@pytest.mark.parametrize("server", ["http://ntfy", "http://ntfy:80", "http://localhost:8080"])
def test_token_over_http_is_allowed_on_the_private_docker_network(server):
    assert load_settings({"NTFY_SERVER": server, "NTFY_TOKEN": "tk_x"}).ntfy_token == "tk_x"


@pytest.mark.parametrize("server", ["http://ntfy.example.com", "http://pricepulse.duckdns.org", "http://10.0.0.5"])
def test_token_over_http_to_a_real_host_is_refused(server):
    with pytest.raises(ConfigError, match="https"):
        load_settings({"NTFY_SERVER": server, "NTFY_TOKEN": "tk_x"})


def test_backup_settings():
    s = load_settings({"BACKUP_KEEP": "14", "BACKUP_DIR": "/backups"})
    assert (s.backup_keep, str(s.backup_dir)) == (14, "/backups")
    assert load_settings({}).backup_keep == 7 and load_settings({}).backup_dir is None
    assert load_settings({"BACKUP_KEEP": "0"}).backup_keep == 0
    with pytest.raises(ConfigError):
        load_settings({"BACKUP_KEEP": "-1"})


def test_dashboard_address():
    argv, _ = dashboard_command("/data/pp.db", 8501)
    assert argv[argv.index("--server.address") + 1] == "127.0.0.1"
    argv, _ = dashboard_command("/data/pp.db", 8501, "0.0.0.0")
    assert argv[argv.index("--server.address") + 1] == "0.0.0.0"


def test_dashboard_command_replaces_the_process(db, monkeypatch):
    """`price-pulse dashboard` becomes Streamlit (exec), so `docker stop` and Ctrl+C reach it directly."""
    import os

    calls = []
    monkeypatch.setattr(os, "execve", lambda path, argv, env: calls.append((path, argv, env)))
    code, out, _ = cli("--db", str(db), "dashboard", "--port", "8600", "--address", "0.0.0.0")
    assert code == 0 and "http://localhost:8600" in out
    [(path, argv, env)] = calls
    assert argv[argv.index("--server.port") + 1] == "8600" and argv[argv.index("--server.headless") + 1] == "true"
    assert env["DATABASE_PATH"] == str(db)

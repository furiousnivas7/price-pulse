"""Phase 07: schedule repository, monitor logging, worker, runner, CLI run/due, restart recovery.

AliExpress is wired with a fake HTTP session, so no network is used.
"""

import io
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import requests
from apscheduler.schedulers.background import BackgroundScheduler

from price_pulse.adapters import build_scraper_manager
from price_pulse.app import build_app
from price_pulse.cli import run
from price_pulse.config import load_settings
from price_pulse.core.exceptions import BlockedError, FetchError
from price_pulse.core.http import HttpClient
from price_pulse.core.schedule import CheckStatus
from price_pulse.scheduler import AlreadyRunningError, build_scheduler, single_instance_lock
from price_pulse.scheduler.runner import MONITOR_JOB, RETRY_ALERTS_JOB
from tests.conftest import ALIEXPRESS_URL, DARAZ_URL, FIXTURES, FakeResponse, QueueSession, ali_ok

PAGE = (FIXTURES / "daraz_in_stock.html").read_text(encoding="utf-8")
ALI_URL_2 = "https://www.aliexpress.com/item/1005006999999999.html"


SETTINGS = load_settings({"ALIEXPRESS_APP_KEY": "k123", "ALIEXPRESS_APP_SECRET": "sec456"})


@pytest.fixture
def make_app(tmp_path):
    apps = []

    def factory(session: QueueSession | None = None, settings=SETTINGS):
        session = session or QueueSession()
        http = HttpClient(
            allowed_hosts=[*settings.allowed_hosts, "api-sg.aliexpress.com"],
            user_agent="PricePulse/test",
            timeout_seconds=5,
            min_delay_seconds=0,
            session=session,
        )
        app = build_app(settings, database_path=tmp_path / "pp.db", manager=build_scraper_manager(settings, http))
        apps.append(app)
        return app, session

    yield factory
    for app in apps:
        app.close()


def make_due(app, product_id: int) -> None:
    """Pretend time has passed: move the product's next check into the past."""
    with app.db.transaction() as conn:
        conn.execute(
            "UPDATE check_schedule SET next_check_at = ? WHERE product_id = ?",
            ((datetime.now(UTC) - timedelta(minutes=1)).isoformat(), product_id),
        )


def add_ali(app, session, url=ALIEXPRESS_URL, price="12.99", target="10"):
    pid = int(url.rsplit("/", 1)[1].split(".")[0])
    session.queue.append(ali_ok(price, pid))
    product = app.products.add_product(url, Decimal(target), check_interval_hours=6).product
    app.monitor.record_added(product.id)
    return product


# ------------------------------------------------------------ schedule repository


def test_new_product_with_no_schedule_is_due(make_app):
    app, session = make_app()
    session.queue.append(ali_ok())
    p = app.products.add_product(ALIEXPRESS_URL, Decimal("10")).product
    assert app.schedule.get(p.id) is None
    assert app.schedule.due_product_ids(datetime.now(UTC), ["aliexpress"], 10) == [p.id]


def test_record_added_schedules_next_check_after_interval(make_app):
    app, session = make_app()
    p = add_ali(app, session)
    state = app.schedule.get(p.id)
    assert state.last_status is CheckStatus.OK and state.consecutive_failures == 0
    assert timedelta(hours=5, minutes=59) < state.next_check_at - datetime.now(UTC) <= timedelta(hours=6)
    assert app.schedule.due_product_ids(datetime.now(UTC), ["aliexpress"], 10) == []
    assert app.schedule.recent_log(p.id)[0].price_record_id == app.products.price_history(p.id)[-1].id


def test_due_excludes_paused_and_other_stores(make_app):
    app, session = make_app()
    a = add_ali(app, session)
    b = add_ali(app, session, ALI_URL_2)
    daraz = app.products.add_product(DARAZ_URL, Decimal("650"), saved_html=PAGE).product
    for pid in (a.id, b.id):
        make_due(app, pid)
    app.products.pause(b.id)
    now = datetime.now(UTC)
    assert app.schedule.due_product_ids(now, ["aliexpress"], 10) == [a.id]
    assert daraz.id in app.schedule.due_product_ids(now, ["daraz"], 10)
    assert app.schedule.due_product_ids(now, [], 10) == []


def test_due_oldest_first_and_limited(make_app):
    app, session = make_app()
    a = add_ali(app, session)
    b = add_ali(app, session, ALI_URL_2)
    old = datetime.now(UTC) - timedelta(hours=3)
    with app.db.transaction() as conn:
        conn.execute("UPDATE check_schedule SET next_check_at = ? WHERE product_id = ?", (old.isoformat(), b.id))
    make_due(app, a.id)
    assert app.schedule.due_product_ids(datetime.now(UTC), ["aliexpress"], 10) == [b.id, a.id]
    assert app.schedule.due_product_ids(datetime.now(UTC), ["aliexpress"], 1) == [b.id]


def test_failures_count_up_and_reset_on_success(make_app):
    app, session = make_app()
    p = add_ali(app, session)
    now = datetime.now(UTC)
    for _ in range(2):
        app.schedule.record(p.id, now, CheckStatus.FAILED, now, error_type="FetchError", error="timeout")
    state = app.schedule.get(p.id)
    assert state.consecutive_failures == 2 and state.last_error == "timeout"
    state = app.schedule.record(p.id, now, CheckStatus.OK, now + timedelta(hours=6))
    assert state.consecutive_failures == 0 and state.last_error is None
    assert app.schedule.stats().ok == 2 and app.schedule.stats().failed == 2
    assert app.schedule.stats(since=now + timedelta(seconds=1)).ok == 0


def test_removing_product_removes_its_schedule(make_app):
    app, session = make_app()
    p = add_ali(app, session)
    app.products.remove(p.id)
    assert app.db.conn.execute("SELECT COUNT(*) FROM check_schedule").fetchone()[0] == 0
    assert app.db.conn.execute("SELECT COUNT(*) FROM check_log").fetchone()[0] == 0


# ------------------------------------------------------------ monitor logging


def test_failed_check_is_logged_with_backoff_and_no_price(make_app):
    app, session = make_app()
    p = add_ali(app, session)
    session.queue.append(requests.ConnectionError("network down"))
    with pytest.raises(FetchError):
        app.monitor.check(p.id)
    state = app.schedule.get(p.id)
    assert state.last_status is CheckStatus.FAILED and state.consecutive_failures == 1
    assert timedelta(minutes=29) < state.next_check_at - datetime.now(UTC) <= timedelta(minutes=30)
    assert len(app.products.price_history(p.id)) == 1  # the failure stored no price
    assert app.schedule.recent_log(p.id)[-1].error_type == "FetchError"


def test_blocked_check_waits_longer(make_app):
    app, session = make_app()
    p = add_ali(app, session)
    session.queue.append(FakeResponse(429, headers={"Retry-After": "36000"}))
    with pytest.raises(BlockedError):
        app.monitor.check(p.id)
    wait = app.schedule.get(p.id).next_check_at - datetime.now(UTC)
    assert timedelta(hours=9, minutes=59) < wait <= timedelta(hours=10)  # Retry-After beat the 6h interval


def test_internal_error_logged_generically(make_app, monkeypatch):
    app, session = make_app()
    p = add_ali(app, session)

    def boom(*_a, **_k):
        raise KeyError("secret internal detail")

    monkeypatch.setattr(app.products, "record_check", boom)
    with pytest.raises(KeyError):
        app.monitor.check(p.id)
    entry = app.schedule.recent_log(p.id)[-1]
    assert entry.error_type == "KeyError" and entry.error == "internal error (see logs)"


# ------------------------------------------------------------ worker


def test_worker_checks_due_products_and_one_failure_does_not_stop_others(make_app):
    app, session = make_app()
    a = add_ali(app, session)
    b = add_ali(app, session, ALI_URL_2)
    make_due(app, a.id)
    make_due(app, b.id)
    session.queue += [requests.Timeout("slow"), ali_ok("9.50", 1005006999999999)]

    report = app.worker.run_due()
    assert (report.checked, report.ok, report.failed) == (2, 1, 1)
    assert "FetchError" in report.errors[0]
    assert app.products.analyze(b.id).current_price == Decimal("9.50")
    assert app.schedule.get(a.id).consecutive_failures == 1


def test_worker_survives_a_bug_in_one_check(make_app, monkeypatch):
    app, session = make_app()
    a = add_ali(app, session)
    b = add_ali(app, session, ALI_URL_2)
    make_due(app, a.id)
    make_due(app, b.id)
    real_check = app.monitor.check

    def flaky(pid, **kw):
        if pid == a.id:
            raise RuntimeError("bug")
        return real_check(pid, **kw)

    monkeypatch.setattr(app.monitor, "check", flaky)
    session.queue.append(ali_ok("11.00", 1005006999999999))
    report = app.worker.run_due()
    assert (report.ok, report.failed) == (1, 1)
    assert "internal error RuntimeError" in report.errors[0]


def test_worker_skips_saved_page_only_stores(make_app):
    app, session = make_app()
    app.products.add_product(DARAZ_URL, Decimal("650"), saved_html=PAGE)
    report = app.worker.run_due()
    assert report.checked == 0 and session.calls == []


def test_worker_does_nothing_when_aliexpress_not_configured(make_app):
    app, session = make_app(settings=load_settings({}))
    assert app.manager.live_stores == []
    assert app.worker.run_due().checked == 0


def test_worker_nothing_due_makes_no_requests(make_app):
    app, session = make_app()
    add_ali(app, session)
    calls = len(session.calls)
    assert app.worker.run_due().checked == 0
    assert len(session.calls) == calls


# ------------------------------------------------------------ restart recovery


def test_due_products_are_checked_after_restart(make_app):
    app, session = make_app()
    p = add_ali(app, session)
    make_due(app, p.id)  # it became due while the app was "down"
    app.close()

    app2, session2 = make_app()  # same database file, fresh process
    session2.queue.append(ali_ok("8.00"))
    report = app2.worker.run_due()
    assert report.ok == 1
    assert [r.price for r in app2.products.price_history(p.id)] == [Decimal("12.99"), Decimal("8.00")]
    assert app2.schedule.get(p.id).next_check_at > datetime.now(UTC)


# ------------------------------------------------------------ runner


def test_build_scheduler_jobs_without_overlap(make_app):
    app, _ = make_app()
    scheduler = build_scheduler(app.worker, app.notifier, tick_minutes=5, scheduler_cls=BackgroundScheduler)
    jobs = {job.id: job for job in scheduler.get_jobs()}
    assert set(jobs) == {MONITOR_JOB, RETRY_ALERTS_JOB}
    for job in jobs.values():
        assert job.max_instances == 1 and job.coalesce is True
    assert jobs[MONITOR_JOB].trigger.interval == timedelta(minutes=5)
    assert jobs[MONITOR_JOB].next_run_time is not None  # first tick runs straight away
    assert scheduler._executors["default"]._pool._max_workers == 1


def test_scheduler_runs_a_tick(make_app):
    app, session = make_app()
    p = add_ali(app, session)
    make_due(app, p.id)
    session.queue.append(ali_ok("7.00"))
    done = threading.Event()
    real_run_due = app.worker.run_due

    def run_due():
        try:
            return real_run_due()
        finally:
            done.set()

    app.worker.run_due = run_due
    scheduler = build_scheduler(app.worker, app.notifier, tick_minutes=5, scheduler_cls=BackgroundScheduler)
    scheduler.start()
    try:
        assert done.wait(timeout=5), "the first tick did not run"
    finally:
        scheduler.shutdown(wait=True)
    assert app.products.analyze(p.id).current_price == Decimal("7.00")


def test_single_instance_lock_blocks_second_scheduler(tmp_path):
    db = tmp_path / "pp.db"
    with single_instance_lock(db):
        with pytest.raises(AlreadyRunningError):
            with single_instance_lock(db):
                pass
    with single_instance_lock(db):  # released afterwards
        pass


def test_safe_job_logs_and_swallows_errors(caplog):
    from price_pulse.scheduler.runner import _safe

    def boom():
        raise RuntimeError("bug in a job")

    _safe(boom, "demo")()  # must not raise: one bad tick can't kill the scheduler
    assert "job demo failed" in caplog.text and "bug in a job" in caplog.text


def test_retry_alerts_does_nothing_without_ntfy(make_app):
    from price_pulse.scheduler.runner import retry_alerts

    app, _ = make_app()
    assert not app.notifier.configured
    retry_alerts(app.notifier)  # no error, no request


def test_retry_alerts_logs_what_it_delivered(caplog):
    from types import SimpleNamespace

    from price_pulse.scheduler.runner import retry_alerts

    sent, failed = SimpleNamespace(sent_at=datetime.now(UTC)), SimpleNamespace(sent_at=None)
    notifier = SimpleNamespace(configured=True, retry_undelivered=lambda: [sent, failed])
    caplog.set_level("INFO")
    retry_alerts(notifier)
    assert "retried 2 alert(s), 1 delivered" in caplog.text


def test_run_forever_stops_cleanly_on_sigterm(make_app, monkeypatch, caplog, tmp_path):
    import signal

    from price_pulse.scheduler import runner

    app, _ = make_app()
    handlers, events = {}, []

    class FakeScheduler:
        def start(self):
            events.append("start")
            handlers[signal.SIGTERM](signal.SIGTERM, None)  # as if `kill` arrived while running

        def shutdown(self, wait):
            events.append(f"shutdown(wait={wait})")

    monkeypatch.setattr(runner.signal, "signal", lambda sig, fn: handlers.__setitem__(sig, fn))
    monkeypatch.setattr(runner, "build_scheduler", lambda *a, **k: FakeScheduler())
    caplog.set_level("INFO")
    runner.run_forever(app.worker, app.notifier, database_path=tmp_path / "pp.db", tick_minutes=5)
    assert events == ["start", "shutdown(wait=True)"]  # finishes the current job before exiting
    assert set(handlers) == {signal.SIGTERM, signal.SIGINT}
    assert "received SIGTERM" in caplog.text and "scheduler stopped" in caplog.text


def test_real_scheduler_process_stops_on_sigterm(tmp_path):
    """End to end: `price-pulse run` as its own process, stopped with kill (what Docker/systemd send)."""
    import os
    import signal
    import subprocess
    import sys
    import time

    env = {k: v for k, v in os.environ.items() if not k.startswith(("NTFY_", "ALIEXPRESS_"))}
    env["PYTHONPATH"] = os.path.join(os.getcwd(), "src")
    proc = subprocess.Popen(
        [sys.executable, "-m", "price_pulse.main", "--db", str(tmp_path / "pp.db"), "run"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
    )
    try:
        deadline, seen = time.monotonic() + 30, ""
        while "scheduler started" not in seen:
            assert time.monotonic() < deadline, seen
            line = proc.stdout.readline()
            assert line or proc.poll() is None, seen
            seen += line
        proc.send_signal(signal.SIGTERM)
        rest, _ = proc.communicate(timeout=30)
        assert proc.returncode == 0, seen + rest
        assert "scheduler stopped" in rest
    finally:
        if proc.poll() is None:
            proc.kill()


def test_memory_database_needs_no_lock():
    with single_instance_lock(":memory:"):
        with single_instance_lock(":memory:"):
            pass


# ------------------------------------------------------------ CLI


def cli(tmp_path, *argv, settings=None):
    out, err = io.StringIO(), io.StringIO()
    code = run(["--db", str(tmp_path / "pp.db"), *argv], settings=settings or load_settings({}), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_cli_add_then_show_has_schedule_line(tmp_path):
    cli(tmp_path, "add", DARAZ_URL, "--target", "650", "--html", str(FIXTURES / "daraz_in_stock.html"))
    code, out, _ = cli(tmp_path, "show", "1")
    assert code == 0
    assert "Checks:         last ok at" in out and "(manual)" in out


def test_cli_due_lists_manual_daraz(tmp_path):
    cli(tmp_path, "add", DARAZ_URL, "--target", "650", "--html", str(FIXTURES / "daraz_in_stock.html"))
    code, out, _ = cli(tmp_path, "due")
    assert code == 0
    assert "Due now (checked automatically by 'price-pulse run'): 0" in out
    assert "Not due yet: 1" in out
    assert "AliExpress needs API keys" in out


def test_cli_run_once_with_nothing_live(tmp_path):
    code, out, _ = cli(tmp_path, "run", "--once")
    assert code == 0
    assert "Checked 0 product(s)" in out


def test_cli_run_once_refuses_when_scheduler_running(tmp_path):
    with single_instance_lock(tmp_path / "pp.db"):
        code, _, err = cli(tmp_path, "run", "--once")
    assert code == 1 and "already running" in err

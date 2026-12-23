"""Phase 10: the failure scenarios from PRD section 9, end to end through the real app.

The network is faked (no store or ntfy is contacted); the database is a real SQLite file.
For every failure: no fake price is stored, no alert is sent for it, the failure is
logged in check_log, and the product's monitoring state survives.
"""

import os
import signal
import sqlite3
import subprocess
import sys
import textwrap
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import requests

from price_pulse.adapters import build_scraper_manager
from price_pulse.app import build_app
from price_pulse.config import load_settings
from price_pulse.core.exceptions import (
    ApiError,
    BlockedError,
    DatabaseBusyError,
    FetchError,
    ParseError,
    PriceMissingError,
)
from price_pulse.core.history import NotificationStatus
from price_pulse.core.http import HttpClient
from price_pulse.core.schedule import CheckStatus
from price_pulse.database import connect
from price_pulse.notifications import NtfyClient
from price_pulse.scheduler import AlreadyRunningError, single_instance_lock
from price_pulse.scheduler.runner import retry_alerts
from tests.conftest import (
    ALIEXPRESS_URL,
    DARAZ_URL,
    FakeResponse,
    QueueSession,
    ali_ok,
    load_json_fixture,
    read_fixture,
)

ALI_2 = "https://www.aliexpress.com/item/1005006999999999.html"
SETTINGS = load_settings({
    "ALIEXPRESS_APP_KEY": "k123", "ALIEXPRESS_APP_SECRET": "sec456",
    "NTFY_SERVER": "http://localhost:8080", "NTFY_TOPIC": "pp-test-topic", "NOTIFY_MAX_ATTEMPTS": "1",
})


class NtfySession:
    """Fake requests.Session for the ntfy client: queued responses or exceptions."""

    def __init__(self) -> None:
        self.queue: list[object] = []
        self.sent: list[dict] = []

    def post(self, url, json=None, headers=None, timeout=None, allow_redirects=True):
        assert allow_redirects is False
        outcome = self.queue.pop(0) if self.queue else FakeResponse(200, json_data={"id": "m1"})
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome.status_code < 300:
            self.sent.append(json)
        return outcome


@pytest.fixture
def env(tmp_path):
    session, ntfy_session = QueueSession(), NtfySession()
    http = HttpClient(allowed_hosts=[*SETTINGS.allowed_hosts, "api-sg.aliexpress.com"], user_agent="t",
                      timeout_seconds=5, min_delay_seconds=0, session=session)
    ntfy = NtfyClient(server="http://localhost:8080", topic="pp-test-topic", session=ntfy_session)
    apps = []

    def open_app():
        app = build_app(SETTINGS, database_path=tmp_path / "pp.db",
                        manager=build_scraper_manager(SETTINGS, http), ntfy=ntfy)
        apps.append(app)
        return app

    app = open_app()
    yield app, session, ntfy_session, open_app
    for a in apps:
        a.close()


def add_ali(app, session, url=ALIEXPRESS_URL, price="12.99", target="10"):
    pid = int(url.rsplit("/", 1)[1].split(".")[0])
    session.queue.append(ali_ok(price, pid))
    p = app.products.add_product(url, Decimal(target)).product
    app.monitor.record_added(p.id)
    return p


def make_due(app, *ids):
    with app.db.transaction() as conn:
        for pid in ids:
            conn.execute("UPDATE check_schedule SET next_check_at = ? WHERE product_id = ?",
                         ((datetime.now(UTC) - timedelta(minutes=1)).isoformat(), pid))


def assert_failed_safely(app, pid, error_type, prices_before):
    """The shared promise of every failure scenario."""
    assert len(app.products.price_history(pid)) == prices_before, "a failed check stored a price"
    assert app.notifications.list_for_product(pid) == [], "a failed check sent an alert"
    last = app.schedule.recent_log(pid)[-1]
    assert last.status is CheckStatus.FAILED and last.error_type == error_type
    state = app.schedule.get(pid)
    assert state.next_check_at > datetime.now(UTC), "the product was not rescheduled"
    assert app.products.get_product(pid).status.value == "active"


# ------------------------------------------------------------ website unavailable / internet lost


@pytest.mark.parametrize(
    "outcome",
    [
        requests.ConnectionError("Name or service not known"),  # internet lost / DNS down
        requests.Timeout("read timed out"),
        FakeResponse(503),  # website unavailable
        FakeResponse(500),
    ],
    ids=["connection-lost", "timeout", "http-503", "http-500"],
)
def test_store_unreachable(env, outcome):
    app, session, _, _ = env
    p = add_ali(app, session)
    session.queue.append(outcome)
    make_due(app, p.id)
    report = app.worker.run_due()
    assert (report.checked, report.failed) == (1, 1)
    assert_failed_safely(app, p.id, "FetchError", prices_before=1)
    wait = app.schedule.get(p.id).next_check_at - datetime.now(UTC)
    assert timedelta(minutes=29) < wait <= timedelta(minutes=30)  # retried sooner than the 6 h interval


def test_connection_lost_midway_through_a_round(env):
    app, session, _, _ = env
    a = add_ali(app, session)
    b = add_ali(app, session, ALI_2, "20.00")
    make_due(app, a.id, b.id)
    session.queue += [ali_ok("11.00"), requests.ConnectionError("network is unreachable")]
    report = app.worker.run_due()
    assert (report.ok, report.failed) == (1, 1)
    assert app.products.analyze(a.id).current_price == Decimal("11.00")
    assert_failed_safely(app, b.id, "FetchError", prices_before=1)


# ------------------------------------------------------------ 403 / 429


@pytest.mark.parametrize(("status", "retry_after", "hours"), [(403, None, 6), (429, "36000", 10)])
def test_blocked_backs_off(env, status, retry_after, hours):
    app, session, _, _ = env
    p = add_ali(app, session)
    session.queue.append(FakeResponse(status, headers={"Retry-After": retry_after} if retry_after else {}))
    make_due(app, p.id)
    app.worker.run_due()
    assert_failed_safely(app, p.id, "BlockedError", prices_before=1)
    wait = app.schedule.get(p.id).next_check_at - datetime.now(UTC)
    assert timedelta(hours=hours) - timedelta(minutes=1) < wait <= timedelta(hours=hours)


def test_repeated_blocks_wait_longer_each_time_up_to_48h(env):
    app, session, _, _ = env
    p = add_ali(app, session)
    waits = []
    for _ in range(5):
        session.queue.append(FakeResponse(429))
        make_due(app, p.id)
        app.worker.run_due()
        waits.append(round((app.schedule.get(p.id).next_check_at - datetime.now(UTC)).total_seconds() / 3600))
    assert waits == [6, 12, 24, 48, 48]


# ------------------------------------------------------------ the page or API changed


def test_api_shape_changed(env):
    app, session, _, _ = env
    p = add_ali(app, session)
    data = load_json_fixture("aliexpress_productdetail_ok.json")
    product = data["aliexpress_affiliate_productdetail_get_response"]["resp_result"]["result"]["products"]["product"][0]
    del product["target_sale_price"], product["sale_price"]  # price fields renamed upstream
    session.queue.append(FakeResponse(200, json_data=data))
    make_due(app, p.id)
    app.worker.run_due()
    assert_failed_safely(app, p.id, "PriceMissingError", prices_before=1)


@pytest.mark.parametrize(
    ("response", "error_type"),
    [
        (FakeResponse(200, text="<html>maintenance</html>"), "FetchError"),  # not JSON at all
        (FakeResponse(200, json_data=load_json_fixture("aliexpress_error_response.json")), "ApiError"),
        (FakeResponse(200, json_data={"unexpected": True}), "ParseError"),
    ],
    ids=["not-json", "api-error", "unknown-shape"],
)
def test_api_returns_garbage(env, response, error_type):
    app, session, _, _ = env
    p = add_ali(app, session)
    session.queue.append(response)
    make_due(app, p.id)
    app.worker.run_due()
    assert_failed_safely(app, p.id, error_type, prices_before=1)


@pytest.mark.parametrize(
    ("fixture", "error"),
    [("daraz_missing_price.html", PriceMissingError), ("daraz_block_page.html", ParseError)],
    ids=["html-changed-price-missing", "captcha-page-saved"],
)
def test_daraz_saved_page_changed(env, fixture, error):
    app, _, _, _ = env
    p = app.products.add_product(DARAZ_URL, Decimal("650"), saved_html=read_fixture("daraz_in_stock.html")).product
    with pytest.raises(error):
        app.monitor.check(p.id, saved_html=read_fixture(fixture))
    assert_failed_safely(app, p.id, error.__name__, prices_before=1)


# ------------------------------------------------------------ out of stock / price missing


def test_out_of_stock_is_recorded_without_a_fake_price_or_alert(env):
    app, _, _, _ = env
    p = app.products.add_product(DARAZ_URL, Decimal("800"), saved_html=read_fixture("daraz_in_stock.html")).product
    outcome = app.monitor.check(p.id, saved_html=read_fixture("daraz_out_of_stock_no_price.html"))
    assert outcome.record.price is None and outcome.record.available is False
    assert outcome.analysis.target_reached is False  # out of stock never "reaches" the target
    assert app.notifications.list_for_product(p.id) == []
    assert app.products.analyze(p.id).lowest_price == Decimal("700.00")  # not 0


# ------------------------------------------------------------ ntfy unavailable


def test_ntfy_down_then_back(env):
    app, session, ntfy, _ = env
    p = add_ali(app, session, target="12.00")
    make_due(app, p.id)
    session.queue.append(ali_ok("11.50"))
    ntfy.queue.append(requests.ConnectionError("connection refused"))
    app.worker.run_due()

    [alert] = app.notifications.list_for_product(p.id)
    assert alert.status is NotificationStatus.FAILED and alert.attempts == 1
    assert app.products.analyze(p.id).current_price == Decimal("11.50")  # the price is kept

    make_due(app, p.id)  # another check while the alert is still undelivered: no second alert
    session.queue.append(ali_ok("11.40"))
    app.worker.run_due()
    assert len(app.notifications.list_for_product(p.id)) == 1

    retry_alerts(app.notifier)  # ntfy is back: the scheduler's 30-minute retry job delivers it
    [alert] = app.notifications.list_for_product(p.id)
    assert alert.status is NotificationStatus.SENT and len(ntfy.sent) == 1


def test_ntfy_redirect_is_not_followed(env):
    app, session, ntfy, _ = env
    p = add_ali(app, session, target="12.00")
    make_due(app, p.id)
    session.queue.append(ali_ok("11.50"))
    ntfy.queue.append(FakeResponse(301, headers={"Location": "https://elsewhere.example/"}))
    app.worker.run_due()
    [alert] = app.notifications.list_for_product(p.id)
    assert alert.status is NotificationStatus.FAILED and "redirect" in alert.last_error
    assert ntfy.sent == []


# ------------------------------------------------------------ database locked


def test_database_locked_by_another_program(env, tmp_path):
    app, session, _, _ = env
    p = add_ali(app, session)
    make_due(app, p.id)
    app.close()

    app = build_app(SETTINGS, database_path=tmp_path / "pp.db",
                    manager=build_scraper_manager(SETTINGS, HttpClient(
                        allowed_hosts=["api-sg.aliexpress.com"], user_agent="t", timeout_seconds=5,
                        min_delay_seconds=0, session=session)))
    app.db.conn.execute("PRAGMA busy_timeout = 50")  # don't wait 5 s in a test
    other = sqlite3.connect(tmp_path / "pp.db", isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")  # another program holds the write lock
    try:
        session.queue.append(ali_ok("9.00"))
        report = app.worker.run_due()
        assert (report.checked, report.failed) == (1, 1)
        assert "DatabaseBusyError" in report.errors[0]
    finally:
        other.execute("ROLLBACK")
        other.close()

    assert len(app.products.price_history(p.id)) == 1  # nothing half-written
    assert app.schedule.due_product_ids(datetime.now(UTC), ["aliexpress"], 10) == [p.id]  # still due
    session.queue.append(ali_ok("9.00"))
    assert app.worker.run_due().ok == 1  # works again once the lock is gone
    app.close()


def test_database_busy_error_is_clear(tmp_path):
    db = connect(tmp_path / "x.db", busy_timeout_ms=50)
    other = sqlite3.connect(tmp_path / "x.db", isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(DatabaseBusyError, match="busy"):
            with db.transaction():
                pass
    finally:
        other.execute("ROLLBACK")
        other.close()
        db.close()


# ------------------------------------------------------------ restart during a job


def test_crash_after_price_saved_before_rescheduling(env, monkeypatch):
    """The process dies between storing the price and moving the schedule: the next run checks again."""
    app, session, _, open_app = env
    p = add_ali(app, session, target="12.00")
    make_due(app, p.id)
    session.queue.append(ali_ok("11.50"))

    def crash(*_a, **_k):
        raise SystemExit("killed")  # like the process being stopped mid-job

    monkeypatch.setattr(app.schedule, "record", crash)
    with pytest.raises(SystemExit):
        app.monitor.check(p.id)
    monkeypatch.undo()
    app.close()

    app2 = open_app()  # restart
    assert app2.schedule.due_product_ids(datetime.now(UTC), ["aliexpress"], 10) == [p.id]  # not lost
    session.queue.append(ali_ok("11.50"))
    assert app2.worker.run_due().ok == 1
    prices = [r.price for r in app2.products.price_history(p.id)]
    assert prices == [Decimal("12.99"), Decimal("11.50"), Decimal("11.50")]  # at least once, never lost
    assert len(app2.notifications.list_for_product(p.id)) == 1  # the alert is not repeated


def test_killed_scheduler_releases_its_lock(tmp_path):
    """kill -9 on a running scheduler: the OS drops the lock, so a restart isn't blocked."""
    db = tmp_path / "pp.db"
    holder = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(f"""
            import sys, time
            sys.path.insert(0, {str(os.path.join(os.getcwd(), "src"))!r})
            from price_pulse.scheduler import single_instance_lock
            with single_instance_lock({str(db)!r}):
                print("locked", flush=True)
                time.sleep(60)
        """)],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "locked"
        with pytest.raises(AlreadyRunningError):
            with single_instance_lock(db):
                pass
        holder.send_signal(signal.SIGKILL)
        holder.wait(timeout=10)
        deadline = time.monotonic() + 5
        while True:
            try:
                with single_instance_lock(db):
                    break
            except AlreadyRunningError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
    finally:
        if holder.poll() is None:
            holder.kill()

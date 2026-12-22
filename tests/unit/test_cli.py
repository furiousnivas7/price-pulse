import io

import pytest

from price_pulse.app import build_app
from price_pulse.cli import run
from price_pulse.config import load_settings
from price_pulse.database import connect
from tests.conftest import ALIEXPRESS_URL, DARAZ_URL, FIXTURES


@pytest.fixture
def cli(tmp_path):
    db_file = tmp_path / "pp.db"
    settings = load_settings({})

    def call(*argv, confirm=lambda _: "n"):
        out, err = io.StringIO(), io.StringIO()
        code = run(["--db", str(db_file), *argv], settings=settings, out=out, err=err, confirm=confirm)
        return code, out.getvalue(), err.getvalue()

    return call


PAGE = str(FIXTURES / "daraz_in_stock.html")


def add_daraz(cli, *extra):
    return cli("add", DARAZ_URL, "--target", "650", "--html", PAGE, *extra)


def test_no_command_shows_banner():
    out = io.StringIO()
    assert run([], settings=load_settings({}), out=out) == 0
    assert "PRICE PULSE" in out.getvalue()
    assert "price-pulse --help" in out.getvalue()


def test_add_list_show(cli):
    code, out, err = add_daraz(cli, "--interval", "12", "--name", "Hangers")
    assert code == 0, err
    assert "Tracking product 1: Hangers" in out
    assert "Current price: Rs. 700.00 (in stock)" in out
    assert "Target price:  Rs. 650.00" in out

    code, out, _ = cli("list")
    assert code == 0
    assert "[1] Hangers" in out and "every 12h" in out and "active" in out

    code, out, _ = cli("show", "1")
    assert "Price history:" in out
    assert "Rs. 700.00" in out and "saved_page" in out


def test_target_already_met_message(cli):
    _, out, _ = cli("add", DARAZ_URL, "--target", "800", "--html", PAGE)
    assert "already meets your target" in out


def test_update_pause_resume(cli):
    add_daraz(cli)
    code, out, _ = cli("update", "1", "--target", "600", "--interval", "3")
    assert code == 0
    assert "target Rs. 600.00" in out and "every 3h" in out
    assert cli("pause", "1")[1].strip() == "Paused product 1."
    assert "paused" in cli("list", "--status", "paused")[1]
    assert "No tracked products" in cli("list", "--status", "active")[1]
    assert cli("resume", "1")[0] == 0


def test_update_is_all_or_nothing(cli):
    add_daraz(cli)
    code, _, err = cli("update", "1", "--target", "600", "--interval", "999")
    assert code == 1 and "interval" in err
    assert "target Rs. 650.00" in cli("list")[1]  # the valid target change was rolled back


def test_update_needs_a_field(cli):
    add_daraz(cli)
    code, _, err = cli("update", "1")
    assert code == 1 and "nothing to update" in err


def test_check_records_a_price(cli):
    add_daraz(cli)
    code, out, _ = cli("check", "1", "--html", PAGE)
    assert code == 0 and "Recorded price for product 1: Rs. 700.00" in out
    assert cli("show", "1")[1].count("(saved_page)") == 2


def test_remove_asks_for_confirmation(cli):
    add_daraz(cli)
    code, out, _ = cli("remove", "1")  # confirm answers "n"
    assert code == 0 and "Cancelled." in out
    assert "[1]" in cli("list")[1]
    code, out, _ = cli("remove", "1", confirm=lambda _: "y")
    assert "Removed product 1." in out
    assert "No tracked products" in cli("list")[1]


def test_remove_with_yes_flag(cli):
    add_daraz(cli)
    assert cli("remove", "1", "--yes")[0] == 0


@pytest.mark.parametrize(
    "argv, message",
    [
        (("show", "9"), "no tracked product"),
        (("add", "https://evil.example.com/x", "--target", "1"), "allowlist"),
        (("add", DARAZ_URL, "--target", "0", "--html", PAGE), "greater than zero"),
        (("add", DARAZ_URL, "--target", "650"), "Live fetching from Daraz is disabled"),
        (("add", DARAZ_URL, "--target", "650", "--html", "/nope/missing.html"), "saved page not found"),
        (("add", ALIEXPRESS_URL, "--target", "10"), "not configured"),
    ],
)
def test_errors_are_reported_cleanly(cli, argv, message):
    code, out, err = cli(*argv)
    assert code == 1
    assert message in err
    assert "Traceback" not in err


def test_duplicate_add_is_reported(cli):
    add_daraz(cli)
    code, _, err = add_daraz(cli)
    assert code == 1 and "already tracking this product (id 1)" in err


def test_newer_database_is_refused(tmp_path):
    db_file = tmp_path / "pp.db"
    db = connect(db_file)
    db.conn.execute("PRAGMA user_version = 99")
    db.close()
    err = io.StringIO()
    assert run(["--db", str(db_file), "list"], settings=load_settings({}), err=err) == 1
    assert "upgrade the app" in err.getvalue()


def test_cli_and_app_share_the_same_database(tmp_path, cli):
    add_daraz(cli)
    app = build_app(load_settings({}), database_path=tmp_path / "pp.db")
    try:
        assert len(app.products.list_products()) == 1
    finally:
        app.close()


def test_check_shows_price_drop_analysis(cli, tmp_path):
    add_daraz(cli)  # Rs. 700, target 650
    cheaper = tmp_path / "cheaper.html"
    cheaper.write_text((FIXTURES / "daraz_in_stock.html").read_text().replace("Rs. 700", "Rs. 600"))

    code, out, _ = cli("check", "1", "--html", str(cheaper))
    assert code == 0
    assert "Current price:  Rs. 600.00" in out
    assert "Previous price: Rs. 700.00  (down Rs. 100.00, -14.29%)" in out
    assert "Lowest seen:    Rs. 600.00  (new low!)" in out
    assert "Target reached: YES" in out
    assert ">>> Your target price has just been reached!" in out

    code, out, _ = cli("check", "1", "--html", str(cheaper))  # still below target
    assert "Previous price: Rs. 600.00  (no change)" in out
    assert "Target reached: YES" in out
    assert "just been reached" not in out


def test_show_reports_gap_to_target(cli):
    add_daraz(cli)
    out = cli("show", "1")[1]
    assert "Previous price: none yet (first observation)" in out
    assert "Target reached: no (Rs. 50.00 above target)" in out


def test_out_of_stock_check_output(cli):
    add_daraz(cli)
    code, out, _ = cli("check", "1", "--html", str(FIXTURES / "daraz_out_of_stock_no_price.html"))
    assert code == 0
    assert "Current price:  n/a  (out of stock)" in out
    assert "Last known:     Rs. 700.00" in out
    assert "Target reached: no (item is out of stock)" in out


# ---------------------------------------------------------------- notifications (Phase 06)
class _FakeNtfy:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def post(self, url, **kwargs):
        from tests.conftest import FakeResponse

        self.calls.append(kwargs["json"])
        return FakeResponse(503 if self.fail else 200, json_data={"id": "m1"})


@pytest.fixture
def ntfy_cli(tmp_path):
    from price_pulse.notifications import NtfyClient

    db_file = tmp_path / "pp.db"
    settings = load_settings({"NTFY_TOPIC": "pp-test", "NOTIFY_MAX_ATTEMPTS": "1"})
    session = _FakeNtfy()
    client = NtfyClient(server="http://localhost:8080", topic="pp-test", session=session)

    def factory(s, database_path=None):
        return build_app(s, database_path=database_path, ntfy=client)

    def call(*argv):
        out, err = io.StringIO(), io.StringIO()
        code = run(["--db", str(db_file), *argv], settings=settings, out=out, err=err, app_factory=factory)
        return code, out.getvalue(), err.getvalue()

    return call, session, tmp_path


def _cheaper_page(tmp_path, price="Rs. 600"):
    page = tmp_path / "cheaper.html"
    page.write_text((FIXTURES / "daraz_in_stock.html").read_text().replace("Rs. 700", price))
    return str(page)


def test_check_sends_alert_once(ntfy_cli):
    call, session, tmp_path = ntfy_cli
    call("add", DARAZ_URL, "--target", "650", "--html", PAGE)
    code, out, _ = call("check", "1", "--html", _cheaper_page(tmp_path))
    assert code == 0 and "Alert sent to your phone." in out
    assert session.calls[0]["topic"] == "pp-test" and "Rs. 600.00" in session.calls[0]["message"]
    code, out, _ = call("check", "1", "--html", _cheaper_page(tmp_path))
    assert "No alert: within cooldown of the last alert." in out
    assert len(session.calls) == 1
    out = call("alerts")[1]
    assert "#1" in out and "sent (attempts: 1)" in out


def test_failed_delivery_then_retry(ntfy_cli):
    call, session, tmp_path = ntfy_cli
    call("add", DARAZ_URL, "--target", "650", "--html", PAGE)
    session.fail = True
    out = call("check", "1", "--html", _cheaper_page(tmp_path))[1]
    assert "Alert could not be delivered: ntfy server error (HTTP 503)" in out
    assert "failed (attempts: 1)" in call("alerts", "1")[1]
    session.fail = False
    out = call("retry-alerts")[1]
    assert "sent (attempts: 2)" in out
    assert call("retry-alerts")[1].strip() == "Nothing to retry."


def test_notify_test_command(ntfy_cli):
    call, session, _ = ntfy_cli
    code, out, _ = call("notify-test")
    assert code == 0 and "Test notification sent" in out
    assert session.calls[0]["title"] == "Price Pulse test"


def test_notify_test_without_configuration(cli):
    code, _, err = cli("notify-test")
    assert code == 1 and "not configured" in err


def test_check_without_ntfy_explains(cli, tmp_path):
    add_daraz(cli)
    page = _cheaper_page(tmp_path)
    out = cli("check", "1", "--html", page)[1]
    assert "No alert: notifications are not configured (set NTFY_TOPIC)." in out

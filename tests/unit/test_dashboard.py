"""Phase 08: dashboard queries (framework-free) and the Streamlit pages (headless AppTest)."""

import ast
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import price_pulse.dashboard.streamlit_app as streamlit_module
from price_pulse.app import build_app
from price_pulse.cli import dashboard_command
from price_pulse.config import load_settings
from price_pulse.core.history import ObservationSource
from price_pulse.core.models import ProductData
from price_pulse.core.schedule import CheckStatus
from price_pulse.dashboard import queries
from price_pulse.database import SqlitePriceHistoryRepository
from tests.conftest import DARAZ_URL, FIXTURES

PAGE = (FIXTURES / "daraz_in_stock.html").read_text(encoding="utf-8")
SCRIPT = Path(streamlit_module.__file__)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "pp.db"


@pytest.fixture
def app(db_path):
    a = build_app(load_settings({}), database_path=db_path)
    yield a
    a.close()


def add_daraz(app, target="650"):
    p = app.products.add_product(DARAZ_URL, Decimal(target), saved_html=PAGE).product
    app.monitor.record_added(p.id)
    return p


def observe(app, product, price, *, available=True, when=None):
    """Store a later observation directly (stands in for a new saved page)."""
    data = ProductData(
        store=product.store,
        store_product_id=product.store_product_id,
        url=product.url,
        title=product.name,
        price=Decimal(price) if price is not None else None,
        currency="LKR" if price is not None else None,
        available=available,
    )
    return SqlitePriceHistoryRepository(app.db).add(
        product.id, data, when or datetime.now(UTC), ObservationSource.SAVED_PAGE
    )


# ------------------------------------------------------------ queries


def test_overview_empty(app):
    o = queries.overview(app)
    assert (o.total_products, o.at_target, o.checks_ok, o.alerts_total) == (0, 0, 0, 0)
    assert o.latest_changes == []


def test_overview_counts_and_latest_change(app):
    p = add_daraz(app)
    observe(app, p, "600")  # dropped below the 650 target
    second = add_daraz_like(app)
    app.products.pause(second.id)
    now = datetime.now(UTC)
    app.schedule.record(p.id, now, CheckStatus.FAILED, now, error_type="FetchError", error="timeout")

    o = queries.overview(app)
    assert (o.total_products, o.active, o.paused) == (2, 1, 1)
    assert o.at_target == 1
    assert (o.checks_ok, o.checks_failed) == (2, 1)
    assert o.checks_failed_24h == 1
    [change] = o.latest_changes
    assert change.previous == "Rs. 700.00" and change.current == "Rs. 600.00"
    assert change.change_percent == Decimal("-14.29") and change.direction == "dropped"


def add_daraz_like(app):
    """A second Daraz product: the fixture page with its item id changed."""
    url = DARAZ_URL.replace("i412496560", "i412496561")
    page = PAGE.replace("412496560", "412496561")
    p = app.products.add_product(url, Decimal("100"), saved_html=page).product
    app.monitor.record_added(p.id)
    return p


def test_product_rows_show_state_and_schedule(app):
    p = add_daraz(app)
    [row] = queries.product_rows(app)
    assert row.current_price == "Rs. 700.00" and row.target_price == "Rs. 650.00"
    assert row.state == "Rs. 50.00 above target"
    assert row.last_check == "ok" and row.automatic is False
    assert row.next_check_at > datetime.now(UTC)

    observe(app, p, None, available=False)
    [row] = queries.product_rows(app)
    assert row.current_price == "n/a" and row.state == "out of stock"


def test_product_rows_show_failures(app):
    p = add_daraz(app)
    now = datetime.now(UTC)
    for _ in range(2):
        app.schedule.record(p.id, now, CheckStatus.FAILED, now, error_type="ParseError", error="page changed")
    row = queries.product_row(app, p)
    assert row.last_check == "failed (2x)" and row.last_error == "page changed"


def test_price_history_stats_skip_unpriced_points(app):
    p = add_daraz(app)
    t0 = datetime.now(UTC)
    observe(app, p, "600", when=t0 + timedelta(hours=1))
    observe(app, p, None, available=False, when=t0 + timedelta(hours=2))
    h = queries.price_history(app, p.id)
    assert [pt.price for pt in h.points] == [Decimal("700.00"), Decimal("600.00"), None]
    assert len(h.priced_points) == 2
    assert (h.lowest, h.highest, h.average) == (Decimal("600.00"), Decimal("700.00"), Decimal("650.00"))
    assert all(isinstance(pt.price, Decimal) for pt in h.priced_points)  # never floats in the data layer


def test_price_history_average_rounds_to_cents(app):
    p = add_daraz(app)
    observe(app, p, "700.01")
    observe(app, p, "700.01")
    assert queries.price_history(app, p.id).average == Decimal("700.01")


def test_alert_rows_newest_first_with_names(app):
    p = add_daraz(app)
    now = datetime.now(UTC)
    first = app.notifications.add(p.id, "PRICE PULSE ALERT\nfirst", now)
    app.notifications.add(p.id, "Second alert\nbody", now + timedelta(minutes=1))
    app.notifications.mark_sent(first.id, now)
    rows = queries.alert_rows(app)
    assert [r.title for r in rows] == ["Second alert", "PRICE PULSE ALERT"]
    assert rows[0].product_name == p.name and rows[1].status == "sent"
    assert len(queries.alert_rows(app, product_id=p.id, limit=1)) == 1


def test_settings_rows_hide_secrets():
    s = load_settings({"NTFY_TOPIC": "pp-secret-topic", "ALIEXPRESS_APP_SECRET": "sec456", "ALIEXPRESS_APP_KEY": "k"})
    rows = {r.name: r.value for r in queries.settings_rows(s)}
    assert rows["NTFY_TOPIC"] == "set (hidden)"
    assert rows["ALIEXPRESS_APP_SECRET"] == "set (hidden)"
    assert rows["NTFY_TOKEN"] == "not set"
    assert rows["SCHEDULER_TICK_MINUTES"] == "5"
    assert "pp-secret-topic" not in str(rows) and "sec456" not in str(rows)


def test_queries_module_has_no_ui_imports():
    tree = ast.parse(Path(queries.__file__).read_text())
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not {m for m in imported if m.split(".")[0] in {"streamlit", "pandas", "flask"}}


# ------------------------------------------------------------ CLI launcher


def test_dashboard_command_binds_localhost_and_passes_db():
    argv, env = dashboard_command("/tmp/x.db", 8600)
    assert argv[1:4] == ["-m", "streamlit", "run"] and argv[4].endswith("streamlit_app.py")
    assert argv[argv.index("--server.address") + 1] == "127.0.0.1"
    assert argv[argv.index("--server.port") + 1] == "8600"
    assert argv[argv.index("--browser.gatherUsageStats") + 1] == "false"
    assert env["DATABASE_PATH"] == "/tmp/x.db"


# ------------------------------------------------------------ Streamlit pages (headless)


@pytest.fixture
def ui(db_path, monkeypatch):
    for var in ("NTFY_TOPIC", "NTFY_TOKEN", "ALIEXPRESS_APP_KEY", "ALIEXPRESS_APP_SECRET"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    def open_page(page="Overview"):
        at = AppTest.from_file(str(SCRIPT), default_timeout=20)
        at.run()
        if page != "Overview":
            at.sidebar.radio(key="page").set_value(page).run()
        assert not at.exception, at.exception
        return at

    return open_page


def seed(db_path):
    a = build_app(load_settings({}), database_path=db_path)
    try:
        p = add_daraz(a)
        observe(a, p, "600")
        return p
    finally:
        a.close()


def texts(at):
    parts = [m.value for m in at.markdown] + [str(m.value) for m in at.metric] + [m.label for m in at.metric]
    parts += [e.value for e in at.info] + [e.value for e in at.success] + [e.value for e in at.error]
    parts += [e.value for e in at.warning] + [c.value for c in at.caption]
    return "\n".join(parts)


def test_ui_every_page_renders_empty(ui):
    for page in streamlit_module.PAGES:
        ui(page)


def test_ui_overview_shows_metrics(ui, db_path):
    seed(db_path)
    at = ui("Overview")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Tracked products"] == "1"
    assert metrics["At target price"] == "1"
    assert "AliExpress needs API keys" in texts(at)
    assert len(at.dataframe) == 1  # latest price changes


def test_ui_add_product_validation_error(ui):
    at = ui("Add product")
    at.text_input[0].input("https://evil.example.com/products/x-i1-s2.html")
    at.text_input[1].input("650")
    at.button[0].click().run()
    assert any("not" in e.value.lower() or "unsupported" in e.value.lower() for e in at.error), texts(at)


def test_ui_add_daraz_without_page_explains(ui, db_path):
    at = ui("Add product")
    at.text_input[0].input(DARAZ_URL)
    at.text_input[1].input("650")
    at.button[0].click().run()
    assert at.error, texts(at)  # Daraz can't be fetched live: it needs the saved page
    a = build_app(load_settings({}), database_path=db_path)
    try:
        assert a.products.list_products() == []  # nothing stored
    finally:
        a.close()


def test_ui_add_rejects_zero_target(ui):
    at = ui("Add product")
    at.text_input[0].input(DARAZ_URL)
    at.text_input[1].input("0")
    at.button[0].click().run()
    assert at.error


def test_ui_products_pause_and_resume(ui, db_path):
    p = seed(db_path)
    at = ui("My products")
    assert len(at.dataframe) == 1
    pause = next(b for b in at.button if b.label == "Pause tracking")
    pause.click().run()
    assert "Paused." in texts(at)
    a = build_app(load_settings({}), database_path=db_path)
    try:
        assert a.products.get_product(p.id).status.value == "paused"
    finally:
        a.close()


def test_ui_products_update_target(ui, db_path):
    p = seed(db_path)
    at = ui("My products")
    target = next(t for t in at.text_input if t.label == "Target price")
    target.input("550")
    next(b for b in at.button if b.label == "Save changes").click().run()
    assert "Saved." in texts(at)
    a = build_app(load_settings({}), database_path=db_path)
    try:
        assert a.products.get_product(p.id).target_price == Decimal("550")
    finally:
        a.close()


def test_ui_products_invalid_update_changes_nothing(ui, db_path):
    p = seed(db_path)
    at = ui("My products")
    next(t for t in at.text_input if t.label == "Target price").input("-5")
    next(t for t in at.text_input if t.label == "Name").input("New name")
    next(b for b in at.button if b.label == "Save changes").click().run()
    assert at.error
    a = build_app(load_settings({}), database_path=db_path)
    try:
        assert a.products.get_product(p.id).name == p.name  # all or nothing
    finally:
        a.close()


def test_ui_remove_needs_confirmation(ui, db_path):
    seed(db_path)
    at = ui("My products")
    remove = next(b for b in at.button if b.label == "Remove product")
    assert remove.disabled
    at.checkbox[0].check().run()
    next(b for b in at.button if b.label == "Remove product").click().run()
    assert "Removed." in texts(at)


def test_ui_price_history_page(ui, db_path):
    seed(db_path)
    at = ui("Price history")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Lowest"] == "Rs. 600.00" and metrics["Highest"] == "Rs. 700.00"
    assert metrics["Average"] == "Rs. 650.00"
    assert len(at.dataframe) == 1


def test_ui_alerts_page_without_ntfy(ui):
    at = ui("Alerts")
    assert "Notifications are off" in texts(at)
    assert all(b.disabled for b in at.button)


def test_ui_settings_hides_secrets(ui, monkeypatch):
    monkeypatch.setenv("NTFY_TOPIC", "pp-very-secret-topic")
    at = ui("Settings")
    assert "pp-very-secret-topic" not in str(at.table[0].value.to_dict())
    assert {m.label: m.value for m in at.metric}["Notifications"] == "on"


def test_price_chart_fits_prices_and_shows_target(app):
    p = add_daraz(app)
    observe(app, p, "600")
    spec = streamlit_module.price_chart_spec(queries.price_history(app, p.id))
    line, target = spec["layer"]
    assert line["encoding"]["y"]["scale"] == {"zero": False}  # a 700 -> 600 drop is visible
    assert [v["price"] for v in line["data"]["values"]] == [700.0, 600.0]
    assert target["data"]["values"][0]["target"] == 650.0
    assert target["data"]["values"][0]["label"] == "target Rs. 650.00"


def test_ui_page_redraws_after_an_action(ui, db_path):
    """Found by the Selenium walkthrough: after Pause the page still offered 'Pause' instead of 'Resume'."""
    seed(db_path)
    at = ui("My products")
    next(b for b in at.button if b.label == "Pause tracking").click().run()
    labels = [b.label for b in at.button]
    assert "Resume tracking" in labels and "Pause tracking" not in labels
    assert "Paused." in texts(at)
    next(b for b in at.button if b.label == "Resume tracking").click().run()
    assert "Pause tracking" in [b.label for b in at.button]


def test_ui_removed_product_disappears(ui, db_path):
    seed(db_path)
    at = ui("My products")
    at.checkbox[0].check().run()
    next(b for b in at.button if b.label == "Remove product").click().run()
    assert "Removed." in texts(at)
    assert "No products to show." in texts(at) and len(at.dataframe) == 0


def test_ui_analytics_labels_every_figure(ui, db_path):
    p = seed(db_path)
    a = build_app(load_settings({}), database_path=db_path)
    try:
        observe(a, p, "620", when=datetime.now(UTC) + timedelta(days=2))  # 3 prices over 2 days -> a trend
    finally:
        a.close()
    at = ui("Analytics")
    headings = [h.value for h in at.subheader]
    assert headings[:3] == ["Observed", "Calculated", "Estimate"]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Lowest seen"] == "Rs. 600.00" and metrics["Highest seen"] == "Rs. 700.00"
    assert metrics["Trend"] == "falling"
    assert "Nothing to compare yet" in texts(at)


def test_ui_compare_group_saved_and_compared(ui, db_path):
    seed(db_path)
    a = build_app(load_settings({}), database_path=db_path)
    try:
        second = add_daraz_like(a)  # same page, another listing at Rs. 700
        a.products.set_compare_group(second.id, "Hangers")
    finally:
        a.close()
    at = ui("My products")
    next(t for t in at.text_input if t.label == "Compare group").input("hangers")
    next(b for b in at.button if b.label == "Save changes").click().run()
    assert "Saved." in texts(at)
    at = ui("Analytics")
    table = at.table[0].value
    assert list(table["Price"]) == ["Rs. 600.00", "Rs. 700.00"]
    assert list(table[""])[0] == "cheapest"
    assert any("saves" in m.value for m in at.markdown)

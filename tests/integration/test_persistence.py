"""Phase 04 acceptance: data survives an application restart."""

from decimal import Decimal

from price_pulse.app import build_app
from price_pulse.config import load_settings
from price_pulse.core.history import ObservationSource
from price_pulse.core.products import ProductStatus
from tests.conftest import DARAZ_URL, read_fixture


def test_products_history_and_notifications_survive_restart(tmp_path):
    db_file = tmp_path / "data" / "price_pulse.db"
    settings = load_settings({})

    # --- first run: add, update, check, notify
    app = build_app(settings, database_path=db_file)
    added = app.products.add_product(
        DARAZ_URL, "650", check_interval_hours=12, saved_html=read_fixture("daraz_in_stock.html")
    )
    pid = added.product.id
    app.products.update_target_price(pid, "680")
    app.products.pause(pid)
    second = app.products.record_check(pid, saved_html=read_fixture("daraz_in_stock.html"))
    app.notifications.add(pid, "test alert", second.checked_at, price_record_id=second.id)
    app.close()

    # --- second run: a brand-new connection sees everything
    app = build_app(settings, database_path=db_file)
    try:
        product = app.products.get_product(pid)
        assert product.target_price == Decimal("680.00")
        assert product.check_interval_hours == 12
        assert product.status is ProductStatus.PAUSED

        history = app.products.price_history(pid)
        assert [r.price for r in history] == [Decimal("700.00"), Decimal("700.00")]
        assert all(r.source is ObservationSource.SAVED_PAGE for r in history)

        notes = app.notifications.list_for_product(pid)
        assert [(n.message, n.price_record_id) for n in notes] == [("test alert", second.id)]
    finally:
        app.close()


def test_removing_a_product_removes_its_history_after_restart(tmp_path):
    db_file = tmp_path / "pp.db"
    settings = load_settings({})
    app = build_app(settings, database_path=db_file)
    pid = app.products.add_product(DARAZ_URL, "650", saved_html=read_fixture("daraz_in_stock.html")).product.id
    app.products.remove(pid)
    app.close()

    app = build_app(settings, database_path=db_file)
    try:
        assert app.products.list_products() == []
        count = app.db.conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0]
        assert count == 0
    finally:
        app.close()

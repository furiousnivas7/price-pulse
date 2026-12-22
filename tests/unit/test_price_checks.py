"""ProductService with price history: first price on add, record_check, atomic writes."""

from decimal import Decimal

import pytest

from price_pulse.adapters import build_scraper_manager
from price_pulse.config import load_settings
from price_pulse.core.exceptions import LiveAccessDisabledError, ParseError, PriceMissingError, ValidationError
from price_pulse.core.history import InMemoryPriceHistoryRepository, ObservationSource
from price_pulse.core.product_service import ProductService
from price_pulse.core.products import InMemoryProductRepository
from price_pulse.database import SqlitePriceHistoryRepository, SqliteProductRepository, connect, migrate
from tests.conftest import DARAZ_URL, read_fixture

PAGE = read_fixture("daraz_in_stock.html")


def memory_service():
    history = InMemoryPriceHistoryRepository()
    return ProductService(build_scraper_manager(load_settings({})), InMemoryProductRepository(), history=history), history


def test_add_stores_first_price():
    service, history = memory_service()
    result = service.add_product(DARAZ_URL, "650", saved_html=PAGE)
    assert result.price_record is not None
    assert result.price_record.price == Decimal("700.00")
    assert result.price_record.source is ObservationSource.SAVED_PAGE
    assert history.list_for_product(result.product.id) == [result.price_record]


def test_record_check_appends_history():
    service, _ = memory_service()
    pid = service.add_product(DARAZ_URL, "650", saved_html=PAGE).product.id
    record = service.record_check(pid, saved_html=PAGE)
    assert record.price == Decimal("700.00")
    assert len(service.price_history(pid)) == 2


def test_failed_check_records_nothing():
    service, _ = memory_service()
    pid = service.add_product(DARAZ_URL, "650", saved_html=PAGE).product.id
    with pytest.raises(PriceMissingError):
        service.record_check(pid, saved_html=read_fixture("daraz_missing_price.html"))
    with pytest.raises(ParseError):
        service.record_check(pid, saved_html=read_fixture("daraz_block_page.html"))
    with pytest.raises(LiveAccessDisabledError):
        service.record_check(pid)
    assert len(service.price_history(pid)) == 1


def test_check_with_page_for_another_item_is_refused():
    service, _ = memory_service()
    pid = service.add_product(DARAZ_URL, "650", saved_html=PAGE).product.id
    other = PAGE.replace('"itemId": "412496560"', '"itemId": "999"')
    with pytest.raises(ParseError, match="different|item"):
        service.record_check(pid, saved_html=other)


def test_record_check_needs_history_repository():
    service = ProductService(build_scraper_manager(load_settings({})), InMemoryProductRepository())
    pid = service.add_product(DARAZ_URL, "650", saved_html=PAGE).product.id
    with pytest.raises(RuntimeError):
        service.record_check(pid, saved_html=PAGE)
    assert service.price_history(pid) == []


def test_add_is_atomic_when_history_write_fails():
    db = connect(":memory:")
    migrate(db)

    class BrokenHistory(SqlitePriceHistoryRepository):
        def add(self, *args, **kwargs):
            raise RuntimeError("disk full")

    products = SqliteProductRepository(db)
    service = ProductService(
        build_scraper_manager(load_settings({})), products, history=BrokenHistory(db), transaction=db.transaction
    )
    with pytest.raises(RuntimeError):
        service.add_product(DARAZ_URL, "650", saved_html=PAGE)
    assert products.list() == []  # the product insert was rolled back too


def test_saved_page_refused_for_api_store_on_check():
    service, _ = memory_service()
    with pytest.raises(ValidationError):
        service.add_product("https://www.aliexpress.com/item/1.html", "5", saved_html=PAGE)

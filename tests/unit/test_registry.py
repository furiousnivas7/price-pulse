import pytest

from price_pulse.adapters import (
    AliExpressAdapter,
    BaseScraper,
    DarazAdapter,
    build_scraper_manager,
    register_adapter,
    registered_adapters,
)
from price_pulse.adapters.registry import ScraperManager
from price_pulse.config import load_settings
from price_pulse.core.exceptions import ApiError, InvalidURLError, LiveAccessDisabledError, UnsupportedStoreError
from tests.conftest import ALIEXPRESS_URL, DARAZ_URL


def test_both_stores_registered():
    adapters = registered_adapters()
    assert adapters["daraz"] is DarazAdapter
    assert adapters["aliexpress"] is AliExpressAdapter


def test_register_requires_store_and_hosts():
    class Broken(BaseScraper):
        def product_id_from_url(self, url):
            return "1"

        def extract_product(self, url):
            raise NotImplementedError

    with pytest.raises(TypeError):
        register_adapter(Broken)


def test_duplicate_store_name_rejected():
    class FakeDaraz(DarazAdapter):
        store = "daraz"

    with pytest.raises(ValueError):
        register_adapter(FakeDaraz)


def test_manager_routes_urls_to_the_right_adapter():
    manager = build_scraper_manager(load_settings({}))
    adapter, normalized = manager.resolve(DARAZ_URL + "?spm=abc")
    assert isinstance(adapter, DarazAdapter)
    assert normalized == DARAZ_URL
    adapter, _ = manager.resolve(ALIEXPRESS_URL)
    assert isinstance(adapter, AliExpressAdapter)
    assert manager.stores == ["daraz", "aliexpress"]


def test_manager_rejects_invalid_and_non_product_urls():
    manager = build_scraper_manager(load_settings({}))
    with pytest.raises(InvalidURLError):
        manager.resolve("https://www.amazon.com/dp/B000")
    with pytest.raises(InvalidURLError):
        manager.resolve("https://www.daraz.lk/catalog/?q=x")


def test_allowed_host_without_adapter_is_unsupported():
    manager = ScraperManager([DarazAdapter()], ["www.daraz.lk", "shop.example.com"])
    with pytest.raises(UnsupportedStoreError):
        manager.resolve("https://shop.example.com/item/1")


def test_extract_reports_clear_errors_without_network():
    manager = build_scraper_manager(load_settings({}))
    with pytest.raises(LiveAccessDisabledError):
        manager.extract(DARAZ_URL)
    with pytest.raises(ApiError, match="not configured"):
        manager.extract(ALIEXPRESS_URL)

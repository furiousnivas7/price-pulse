from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from price_pulse.adapters.aliexpress import AliExpressAdapter, AliExpressApiClient
from price_pulse.adapters.daraz import DarazAdapter
from price_pulse.adapters.registry import ScraperManager
from price_pulse.config import DEFAULT_ALLOWED_HOSTS
from price_pulse.core.exceptions import (
    DuplicateProductError,
    InvalidURLError,
    LiveAccessDisabledError,
    PriceMissingError,
    TrackedProductNotFoundError,
    ValidationError,
)
from price_pulse.core.http import HttpClient
from price_pulse.core.product_service import ProductService
from price_pulse.core.products import InMemoryProductRepository, ProductStatus
from tests.conftest import ALIEXPRESS_URL, DARAZ_URL, FakeResponse, FakeSession, load_json_fixture, read_fixture


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def tick(self, hours=1):
        self.now += timedelta(hours=hours)


def make_service(*api_responses):
    session = FakeSession(*api_responses)
    http = HttpClient(
        allowed_hosts=["api-sg.aliexpress.com"],
        user_agent="t",
        timeout_seconds=5,
        min_delay_seconds=0,
        session=session,
    )
    client = AliExpressApiClient(http, app_key="k", app_secret="s", api_url="https://api-sg.aliexpress.com/sync")
    manager = ScraperManager([DarazAdapter(), AliExpressAdapter(client)], DEFAULT_ALLOWED_HOSTS)
    clock = Clock()
    repo = InMemoryProductRepository()
    return ProductService(manager, repo, clock=clock), repo, clock, session


def api_ok():
    return FakeResponse(200, json_data=load_json_fixture("aliexpress_productdetail_ok.json"))


def add_daraz(service, **kw):
    kw.setdefault("saved_html", read_fixture("daraz_in_stock.html"))
    return service.add_product(DARAZ_URL, kw.pop("target", "650"), **kw)


# ----- add -----
def test_add_daraz_from_saved_page():
    service, _, clock, _ = make_service()
    result = add_daraz(service, check_interval_hours=12)
    p = result.product
    assert p.id == 1
    assert (p.store, p.store_product_id, p.currency) == ("daraz", "412496560-2182259626", "LKR")
    assert p.name.startswith("12 Pcs Plastic Cloth Hangers")
    assert p.target_price == Decimal("650.00")
    assert p.check_interval_hours == 12
    assert p.status is ProductStatus.ACTIVE
    assert p.created_at == p.updated_at == clock.now
    assert result.observation.price == Decimal("700.00")
    assert result.target_already_met is False


def test_add_aliexpress_via_api_uses_usd():
    service, _, _, session = make_service(api_ok())
    result = service.add_product(ALIEXPRESS_URL + "?spm=tracking", "15")
    assert result.product.currency == "USD"
    assert result.product.url == ALIEXPRESS_URL
    assert result.target_already_met is True  # 12.99 <= 15
    assert len(session.calls) == 1


def test_custom_name_and_default_interval():
    service, *_ = make_service()
    p = add_daraz(service, name="  My   hangers ").product
    assert p.name == "My hangers"
    assert p.check_interval_hours == 6


def test_out_of_stock_product_can_still_be_tracked():
    service, *_ = make_service()
    result = add_daraz(service, saved_html=read_fixture("daraz_out_of_stock_no_price.html"))
    assert result.observation.price is None
    assert result.target_already_met is False


def test_validation_happens_before_any_request():
    service, repo, _, session = make_service()
    with pytest.raises(ValidationError):
        service.add_product(ALIEXPRESS_URL, "0")
    with pytest.raises(ValidationError):
        service.add_product(ALIEXPRESS_URL, "10", check_interval_hours=0)
    with pytest.raises(InvalidURLError):
        service.add_product("https://evil.example.com/item/1.html", "10")
    assert session.calls == []
    assert repo.list() == []


def test_daraz_without_saved_page_explains_why():
    service, repo, *_ = make_service()
    with pytest.raises(LiveAccessDisabledError):
        service.add_product(DARAZ_URL, "650")
    assert repo.list() == []


def test_saved_page_not_allowed_for_api_store():
    service, *_ = make_service()
    with pytest.raises(ValidationError):
        service.add_product(ALIEXPRESS_URL, "10", saved_html="<html></html>")


def test_failed_extraction_saves_nothing():
    service, repo, *_ = make_service()
    with pytest.raises(PriceMissingError):
        add_daraz(service, saved_html=read_fixture("daraz_missing_price.html"))
    assert repo.list() == []


# ----- duplicates -----
def test_duplicate_detected_before_fetching():
    service, _, _, session = make_service(api_ok())
    first = service.add_product(ALIEXPRESS_URL, "15").product
    with pytest.raises(DuplicateProductError) as exc:
        service.add_product("https://aliexpress.com/item/1005006123456789.html?x=1", "10")
    assert exc.value.existing_id == first.id
    assert len(session.calls) == 1  # no second API call


def test_duplicate_daraz_url_variants():
    service, *_ = make_service()
    add_daraz(service)
    with pytest.raises(DuplicateProductError):
        add_daraz(service)
    with pytest.raises(DuplicateProductError):
        service.add_product(
            DARAZ_URL.replace("www.daraz.lk", "daraz.lk") + "?spm=a#x", "600",
            saved_html=read_fixture("daraz_in_stock.html"),
        )


# ----- read / update / pause / delete -----
def test_update_target_and_interval_and_rename():
    service, _, clock, _ = make_service()
    p = add_daraz(service).product
    clock.tick()
    updated = service.update_target_price(p.id, "600")
    assert updated.target_price == Decimal("600.00")
    assert updated.updated_at == clock.now
    assert updated.created_at == p.created_at
    assert service.update_interval(p.id, 3).check_interval_hours == 3
    assert service.rename(p.id, "Hangers").name == "Hangers"
    assert service.get_product(p.id).name == "Hangers"


def test_invalid_update_leaves_product_unchanged():
    service, *_ = make_service()
    p = add_daraz(service).product
    with pytest.raises(ValidationError):
        service.update_target_price(p.id, "-1")
    assert service.get_product(p.id) == p


def test_pause_and_resume_are_idempotent():
    service, _, clock, _ = make_service()
    p = add_daraz(service).product
    clock.tick()
    paused = service.pause(p.id)
    assert paused.status is ProductStatus.PAUSED
    clock.tick()
    again = service.pause(p.id)
    assert again.updated_at == paused.updated_at  # no-op keeps the timestamp
    assert service.list_products(ProductStatus.ACTIVE) == []
    assert service.resume(p.id).is_active


def test_remove():
    service, *_ = make_service()
    p = add_daraz(service).product
    service.remove(p.id)
    assert service.list_products() == []
    with pytest.raises(TrackedProductNotFoundError):
        service.remove(p.id)


@pytest.mark.parametrize(
    "call",
    [
        lambda s: s.get_product(42),
        lambda s: s.update_target_price(42, "5"),
        lambda s: s.update_interval(42, 5),
        lambda s: s.rename(42, "x"),
        lambda s: s.pause(42),
        lambda s: s.resume(42),
    ],
)
def test_unknown_id_raises(call):
    service, *_ = make_service()
    with pytest.raises(TrackedProductNotFoundError):
        call(service)


def test_removed_product_can_be_added_again():
    service, *_ = make_service()
    p = add_daraz(service).product
    service.remove(p.id)
    assert add_daraz(service).product.id == 2

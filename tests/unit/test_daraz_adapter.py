from decimal import Decimal

import pytest

from price_pulse.adapters.daraz import DarazAdapter
from price_pulse.core.exceptions import (
    InvalidURLError,
    LiveAccessDisabledError,
    ParseError,
    PriceMissingError,
)
from tests.conftest import DARAZ_URL, read_fixture


@pytest.fixture
def adapter():
    return DarazAdapter()


def test_real_page_returns_normalized_data(adapter):
    p = adapter.extract_from_html(read_fixture("daraz_in_stock.html"), DARAZ_URL)
    assert p.store == "daraz"
    assert p.store_product_id == "412496560-2182259626"
    assert p.title == "12 Pcs Plastic Cloth Hangers / Dress Hangers 12pcs / Quality Hanging Hangers"
    assert p.price == Decimal("700.00")
    assert p.currency == "LKR"
    assert p.available is True
    assert p.url == DARAZ_URL


def test_out_of_stock_without_price_is_not_zero(adapter):
    p = adapter.extract_from_html(read_fixture("daraz_out_of_stock_no_price.html"), DARAZ_URL)
    assert p.available is False
    assert p.price is None
    assert not p.has_price


def test_missing_price_on_available_product_raises(adapter):
    with pytest.raises(PriceMissingError):
        adapter.extract_from_html(read_fixture("daraz_missing_price.html"), DARAZ_URL)


def test_block_page_raises_parse_error(adapter):
    with pytest.raises(ParseError):
        adapter.extract_from_html(read_fixture("daraz_block_page.html"), DARAZ_URL)


def test_live_fetching_is_disabled(adapter):
    with pytest.raises(LiveAccessDisabledError):
        adapter.extract_product(DARAZ_URL)


def test_ld_json_offer_price_is_used_when_present(adapter):
    html = """<script type="application/ld+json">
    {"@type":"Product","name":"Phone","offers":{"price":"54999","priceCurrency":"LKR",
     "availability":"https://schema.org/InStock"}}</script>"""
    p = adapter.extract_from_html(html, "https://www.daraz.lk/products/phone-i9.html")
    assert (p.price, p.currency, p.store_product_id) == (Decimal("54999.00"), "LKR", "9")


def test_non_lkr_price_rejected(adapter):
    html = """<script type="application/ld+json">
    {"@type":"Product","name":"Phone","offers":{"price":"10","priceCurrency":"USD"}}</script>"""
    with pytest.raises(ParseError):
        adapter.extract_from_html(html, "https://www.daraz.lk/products/phone-i9.html")


def test_corrupt_module_data_raises_parse_error(adapter):
    html = "<script>var __moduleData__ = {broken json;</script>"
    with pytest.raises(ParseError):
        adapter.extract_from_html(html, DARAZ_URL)


def test_missing_title_raises(adapter):
    html = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"10"}}</script>'
    with pytest.raises(ParseError):
        adapter.extract_from_html(html, DARAZ_URL)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.daraz.lk/",
        "https://www.daraz.lk/catalog/?q=laptop",
        "https://www.daraz.lk/products/no-id.html",
        "https://www.daraz.lk/shop/some-store.htm",
    ],
)
def test_non_product_urls_rejected(adapter, url):
    with pytest.raises(InvalidURLError):
        adapter.product_id_from_url(url)


def test_saved_page_for_a_different_item_is_rejected(adapter):
    other_url = "https://www.daraz.lk/products/some-other-thing-i999-s1.html"
    with pytest.raises(ParseError, match="item 412496560"):
        adapter.extract_from_html(read_fixture("daraz_in_stock.html"), other_url)

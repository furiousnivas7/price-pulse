import hashlib
import hmac
from decimal import Decimal

import pytest

from price_pulse.adapters.aliexpress import (
    PRODUCT_DETAIL_METHOD,
    AliExpressAdapter,
    AliExpressApiClient,
    parse_product_detail_response,
    sign_params,
)
from price_pulse.core.exceptions import (
    ApiError,
    InvalidURLError,
    ParseError,
    PriceMissingError,
    ProductNotFoundError,
)
from price_pulse.core.http import HttpClient
from tests.conftest import ALIEXPRESS_URL, FakeResponse, FakeSession, load_json_fixture

API_URL = "https://api-sg.aliexpress.com/sync"


def make_client(*responses, tracking_id=""):
    session = FakeSession(*responses)
    http = HttpClient(
        allowed_hosts=["api-sg.aliexpress.com"],
        user_agent="PricePulse/test",
        timeout_seconds=5,
        min_delay_seconds=0,
        session=session,
    )
    client = AliExpressApiClient(
        http, app_key="12345", app_secret="s3cret", api_url=API_URL, tracking_id=tracking_id, now_ms=lambda: 1700000000000
    )
    return client, session


def test_sign_params_matches_hmac_sha256_of_sorted_pairs():
    params = {"b": "2", "a": "1", "method": "x"}
    expected = hmac.new(b"key", b"a1b2methodx", hashlib.sha256).hexdigest().upper()
    assert sign_params(params, "key") == expected


def test_build_params_signs_request_and_asks_for_usd():
    client, _ = make_client()
    params = client.build_params("1005006123456789")
    assert params["method"] == PRODUCT_DETAIL_METHOD
    assert params["product_ids"] == "1005006123456789"
    assert params["target_currency"] == "USD"
    assert params["timestamp"] == "1700000000000"
    assert "tracking_id" not in params
    unsigned = {k: v for k, v in params.items() if k != "sign"}
    assert params["sign"] == sign_params(unsigned, "s3cret")
    assert "s3cret" not in params.values()


def test_tracking_id_included_when_set():
    client, _ = make_client(tracking_id="pp")
    assert client.build_params("1")["tracking_id"] == "pp"


def test_extract_product_end_to_end_with_fake_api():
    client, session = make_client(FakeResponse(200, json_data=load_json_fixture("aliexpress_productdetail_ok.json")))
    p = AliExpressAdapter(client).extract_product(ALIEXPRESS_URL)
    assert p.store == "aliexpress"
    assert p.store_product_id == "1005006123456789"
    assert p.title == "Wireless Bluetooth Earbuds with Charging Case"
    assert p.price == Decimal("12.99")
    assert p.currency == "USD"
    assert p.available is None
    assert session.calls[0]["method"] == "POST"
    assert session.calls[0]["url"] == API_URL


def test_not_configured_raises_api_error():
    with pytest.raises(ApiError):
        AliExpressAdapter(None).extract_product(ALIEXPRESS_URL)


def test_error_response_raises_api_error():
    with pytest.raises(ApiError, match="IncompleteSignature"):
        parse_product_detail_response(load_json_fixture("aliexpress_error_response.json"))


def test_empty_result_is_product_not_found():
    with pytest.raises(ProductNotFoundError):
        parse_product_detail_response(load_json_fixture("aliexpress_productdetail_empty.json"))


def test_non_200_resp_code_raises_api_error():
    data = {"aliexpress_affiliate_productdetail_get_response": {"resp_result": {"resp_code": 402, "resp_msg": "bad"}}}
    with pytest.raises(ApiError):
        parse_product_detail_response(data)


@pytest.mark.parametrize("data", [[], {"unexpected": {}}, "text"])
def test_unexpected_shapes_raise_parse_error(data):
    with pytest.raises(ParseError):
        parse_product_detail_response(data)


def test_missing_price_raises_not_zero():
    adapter = AliExpressAdapter(None)
    with pytest.raises(PriceMissingError):
        adapter.to_product_data({"product_title": "X", "target_sale_price_currency": "USD"}, "1", ALIEXPRESS_URL)


def test_wrong_currency_rejected():
    adapter = AliExpressAdapter(None)
    with pytest.raises(ParseError):
        adapter.to_product_data(
            {"product_title": "X", "target_sale_price": "5", "target_sale_price_currency": "EUR"}, "1", ALIEXPRESS_URL
        )


@pytest.mark.parametrize(
    "url",
    [
        "https://www.aliexpress.com/",
        "https://www.aliexpress.com/item/abc.html",
        "https://www.aliexpress.com/store/123",
        "https://www.aliexpress.com/w/wholesale-earbuds.html",
    ],
)
def test_non_product_urls_rejected(url):
    with pytest.raises(InvalidURLError):
        AliExpressAdapter(None).product_id_from_url(url)

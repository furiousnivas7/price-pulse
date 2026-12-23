"""AliExpress adapter using the official Affiliate API (AliExpress Open Platform).

No page scraping: AliExpress's Terms of Use forbid systematic retrieval by
robots without written permission (docs/DECISIONS.md D-014, D-015). Prices are
requested in USD (D-016).

API: aliexpress.affiliate.productdetail.get on the IOP gateway (/sync).
Signing: HMAC-SHA256 over the sorted parameters concatenated as key+value,
keyed with the app secret, as upper-case hex.

UNVERIFIED until tested with real keys: the request/response shape follows the
Open Platform docs and SDKs, and tests use a synthetic response (BUGS.md).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from price_pulse.adapters.base import BaseScraper
from price_pulse.adapters.registry import register_adapter
from price_pulse.core.exceptions import (
    ApiError,
    InvalidURLError,
    ParseError,
    PriceMissingError,
    ProductNotFoundError,
)
from price_pulse.core.http import HttpClient
from price_pulse.core.models import ProductData
from price_pulse.core.money import parse_price

PRODUCT_DETAIL_METHOD = "aliexpress.affiliate.productdetail.get"
_RESPONSE_KEY = "aliexpress_affiliate_productdetail_get_response"
_ITEM_PATH = re.compile(r"^/item/(\d+)\.html$")
TARGET_CURRENCY = "USD"


def sign_params(params: dict[str, str], app_secret: str) -> str:
    """IOP signature for a business API called by method name."""
    payload = "".join(f"{key}{params[key]}" for key in sorted(params))
    return hmac.new(app_secret.encode(), payload.encode(), hashlib.sha256).hexdigest().upper()


class AliExpressApiClient:
    def __init__(
        self,
        http: HttpClient,
        *,
        app_key: str,
        app_secret: str,
        api_url: str,
        tracking_id: str = "",
        now_ms: Callable[[], int] = lambda: int(time.time() * 1000),
    ) -> None:
        self._http = http
        self._app_key = app_key
        self._app_secret = app_secret
        self._api_url = api_url
        self._tracking_id = tracking_id
        self._now_ms = now_ms

    def build_params(self, product_id: str) -> dict[str, str]:
        params = {
            "method": PRODUCT_DETAIL_METHOD,
            "app_key": self._app_key,
            "sign_method": "sha256",
            "timestamp": str(self._now_ms()),
            "product_ids": product_id,
            "target_currency": TARGET_CURRENCY,
            "target_language": "EN",
        }
        if self._tracking_id:
            params["tracking_id"] = self._tracking_id
        params["sign"] = sign_params(params, self._app_secret)
        return params

    def get_product(self, product_id: str) -> dict[str, Any]:
        data = self._http.post_json(self._api_url, self.build_params(product_id))
        return parse_product_detail_response(data)


def parse_product_detail_response(data: Any) -> dict[str, Any]:
    """Return the single product dict from an API response, or raise."""
    if not isinstance(data, dict):
        raise ParseError("AliExpress API response is not a JSON object")
    if "error_response" in data:
        err = data["error_response"] or {}
        raise ApiError(f"AliExpress API error {err.get('code')}: {err.get('msg')}")

    try:
        resp = data[_RESPONSE_KEY]["resp_result"]
    except (KeyError, TypeError):
        raise ParseError("unexpected AliExpress API response shape") from None

    code = resp.get("resp_code")
    if str(code) != "200":
        raise ApiError(f"AliExpress API resp_code {code}: {resp.get('resp_msg')}")

    products = (((resp.get("result") or {}).get("products") or {}).get("product")) or []
    if not products:
        raise ProductNotFoundError("AliExpress API returned no product (removed, or not in the affiliate program)")
    return products[0]


@register_adapter
class AliExpressAdapter(BaseScraper):
    store = "aliexpress"
    hosts = ("www.aliexpress.com", "aliexpress.com", "m.aliexpress.com")
    currency = TARGET_CURRENCY

    def __init__(self, client: AliExpressApiClient | None) -> None:
        self._client = client

    @property
    def can_fetch_live(self) -> bool:
        return self._client is not None  # only with API keys

    def product_id_from_url(self, url: str) -> str:
        match = _ITEM_PATH.match(urlsplit(url).path)
        if not match:
            raise InvalidURLError("not an AliExpress product URL (expected /item/<id>.html)")
        return match.group(1)

    def extract_product(self, url: str) -> ProductData:
        product_id = self.product_id_from_url(url)
        if self._client is None:
            raise ApiError("AliExpress API keys are not configured (ALIEXPRESS_APP_KEY / ALIEXPRESS_APP_SECRET)")
        return self.to_product_data(self._client.get_product(product_id), product_id, url)

    def to_product_data(self, product: dict[str, Any], product_id: str, url: str) -> ProductData:
        title = product.get("product_title")
        if not isinstance(title, str) or not title.strip():
            raise ParseError("AliExpress product has no title")

        price_text = product.get("target_sale_price") or product.get("sale_price")
        currency = product.get("target_sale_price_currency") or product.get("sale_price_currency")
        if not price_text:
            raise PriceMissingError("AliExpress API returned no sale price")
        if str(currency).upper() != TARGET_CURRENCY:
            raise ParseError(f"expected a {TARGET_CURRENCY} price from AliExpress, got {currency!r}")

        # The affiliate API does not report stock, so availability is unknown.
        return ProductData(
            self.store, product_id, url, title.strip(), parse_price(str(price_text)), TARGET_CURRENCY, None
        )

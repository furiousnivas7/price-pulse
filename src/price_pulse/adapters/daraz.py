"""Daraz (daraz.lk) adapter: parses saved product pages only.

Live fetching is disabled. Daraz's Terms of Use exclude "any collection and use
of any product listings, descriptions, or prices" and "data mining, robots" from
the site license (docs/DECISIONS.md D-014, D-017). Pages are saved by hand in a
browser and parsed with extract_from_html().

Where the data lives (checked against a real page on 2026-12-23):
- JSON-LD <script type="application/ld+json"> @type Product: name, offers.availability
- `var __moduleData__ = {...}` -> data.root.fields.tracking.pdt_price ("Rs. 700")
  and tracking.core.currencyCode / globalConfig.currency ("LKR")
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from price_pulse.adapters.base import BaseScraper
from price_pulse.adapters.registry import register_adapter
from price_pulse.core.exceptions import (
    InvalidURLError,
    LiveAccessDisabledError,
    ParseError,
    PriceMissingError,
)
from price_pulse.core.models import ProductData
from price_pulse.core.money import detect_currency, parse_price

_PRODUCT_PATH = re.compile(r"^/products/[^/]*?-i(\d+)(?:-s(\d+))?\.html$")
_MODULE_DATA = re.compile(r"var\s+__moduleData__\s*=\s*")

_IN_STOCK = {"instock", "limitedavailability", "preorder", "presale", "onlineonly"}
_OUT_OF_STOCK = {"outofstock", "soldout", "discontinued"}


def _availability(value: Any) -> bool | None:
    if not isinstance(value, str) or not value:
        return None
    token = value.rstrip("/").rsplit("/", 1)[-1].lower()
    if token in _IN_STOCK:
        return True
    if token in _OUT_OF_STOCK:
        return False
    return None


def _find_ld_product(soup: BeautifulSoup) -> dict[str, Any] | None:
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "Product":
                return item
    return None


def _find_module_fields(soup: BeautifulSoup) -> dict[str, Any] | None:
    for tag in soup.find_all("script"):
        text = tag.string or ""
        match = _MODULE_DATA.search(text)
        if not match:
            continue
        try:
            data, _ = json.JSONDecoder().raw_decode(text, match.end())
            fields = data["data"]["root"]["fields"]
        except (json.JSONDecodeError, KeyError, TypeError):
            raise ParseError("Daraz __moduleData__ is present but not in the expected shape") from None
        return fields if isinstance(fields, dict) else None
    return None


@register_adapter
class DarazAdapter(BaseScraper):
    store = "daraz"
    hosts = ("www.daraz.lk", "daraz.lk")
    currency = "LKR"
    supports_saved_pages = True

    def product_id_from_url(self, url: str) -> str:
        match = _PRODUCT_PATH.match(urlsplit(url).path)
        if not match:
            raise InvalidURLError("not a Daraz product URL (expected /products/...-i<id>-s<sku>.html)")
        item_id, sku_id = match.groups()
        return f"{item_id}-{sku_id}" if sku_id else item_id

    @property
    def can_fetch_live(self) -> bool:
        return False  # saved pages only (D-017)

    def extract_product(self, url: str) -> ProductData:
        raise LiveAccessDisabledError(
            "Live fetching from Daraz is disabled (Terms of Use). "
            "Save the product page in your browser and use extract_from_html()."
        )

    def extract_from_html(self, html: str, url: str) -> ProductData:
        product_id = self.product_id_from_url(url)
        soup = BeautifulSoup(html, "html.parser")

        ld = _find_ld_product(soup)
        fields = _find_module_fields(soup)
        if ld is None and fields is None:
            raise ParseError("no Daraz product data found (page changed, or a block/captcha page was saved)")

        tracking = (fields or {}).get("tracking") or {}
        offers = (ld or {}).get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}

        page_item_id = (
            ((fields or {}).get("primaryKey") or {}).get("itemId")
            or tracking.get("pdt_sku")
            or (ld or {}).get("mpn")
        )
        url_item_id = product_id.split("-", 1)[0]
        if page_item_id is not None and str(page_item_id) != url_item_id:
            raise ParseError(
                f"saved page is for Daraz item {page_item_id}, but the URL is for item {url_item_id}"
            )

        title = (ld or {}).get("name") or tracking.get("pdt_name")
        if not isinstance(title, str) or not title.strip():
            raise ParseError("Daraz page has no product title")

        available = _availability(offers.get("availability"))

        price_text = offers.get("price") or tracking.get("pdt_price")
        currency = (
            offers.get("priceCurrency")
            or (tracking.get("core") or {}).get("currencyCode")
            or ((fields or {}).get("globalConfig") or {}).get("currency")
            or (detect_currency(str(price_text)) if price_text else None)
        )

        if not price_text:
            if available is False:
                return ProductData(self.store, product_id, url, title.strip(), None, None, False)
            raise PriceMissingError("Daraz page has no price for an available product")

        price = parse_price(str(price_text))
        currency = str(currency).upper() if currency else None
        if currency != "LKR":
            raise ParseError(f"expected an LKR price on Daraz, got currency {currency!r}")

        return ProductData(self.store, product_id, url, title.strip(), price, currency, available)

"""Normalized product data shared by every store adapter."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

# v1: LKR for Daraz, USD allowed for AliExpress (docs/DECISIONS.md D-008, D-016).
SUPPORTED_CURRENCIES: frozenset[str] = frozenset({"LKR", "USD"})


@dataclass(frozen=True)
class ProductData:
    """One observation of a product, as returned by an adapter.

    price is None only when the product is genuinely unpriced (for example out
    of stock with no price shown). An adapter that fails to read the price of an
    available product raises PriceMissingError instead. Never use 0.
    """

    store: str
    store_product_id: str
    url: str
    title: str
    price: Decimal | None
    currency: str | None
    available: bool | None  # None = the source does not say

    def __post_init__(self) -> None:
        if not self.title or not self.title.strip():
            raise ValueError("title must not be empty")
        if not self.store_product_id:
            raise ValueError("store_product_id must not be empty")
        if self.price is not None:
            if not isinstance(self.price, Decimal):
                raise TypeError("price must be a Decimal, never a float")
            if not self.price.is_finite() or self.price <= 0:
                raise ValueError(f"price must be a positive amount, got {self.price}")
            if self.currency is None:
                raise ValueError("a price needs a currency")
        if self.currency is not None and self.currency not in SUPPORTED_CURRENCIES:
            raise ValueError(f"unsupported currency {self.currency!r}")

    @property
    def has_price(self) -> bool:
        """True when this observation can be stored as a price record."""
        return self.price is not None and self.currency is not None

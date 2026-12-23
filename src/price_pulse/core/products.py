"""Tracked products: the model and the repository interface.

ProductRepository is the storage boundary. Phase 03 uses the in-memory
version; Phase 04 adds a SQLite version with the same methods.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Protocol

from price_pulse.core.exceptions import DuplicateProductError, TrackedProductNotFoundError


class ProductStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"


@dataclass(frozen=True)
class TrackedProduct:
    id: int | None
    store: str
    store_product_id: str
    url: str
    name: str
    target_price: Decimal
    currency: str
    check_interval_hours: int
    status: ProductStatus
    created_at: datetime
    updated_at: datetime
    compare_group: str | None = None  # products you say are the same item, for cross-store comparison

    @property
    def is_active(self) -> bool:
        return self.status is ProductStatus.ACTIVE


class ProductRepository(Protocol):
    def add(self, product: TrackedProduct) -> TrackedProduct: ...
    def get(self, product_id: int) -> TrackedProduct | None: ...
    def get_by_url(self, url: str) -> TrackedProduct | None: ...
    def get_by_store_id(self, store: str, store_product_id: str) -> TrackedProduct | None: ...
    def list(self, status: ProductStatus | None = None) -> list[TrackedProduct]: ...
    def update(self, product: TrackedProduct) -> TrackedProduct: ...
    def delete(self, product_id: int) -> bool: ...


class InMemoryProductRepository:
    """Dict-backed repository. Enforces the same uniqueness rules the database will."""

    def __init__(self) -> None:
        self._rows: dict[int, TrackedProduct] = {}
        self._next_id = 1

    def _conflict(self, product: TrackedProduct) -> TrackedProduct | None:
        for row in self._rows.values():
            if row.id == product.id:
                continue
            if row.url == product.url or (
                row.store == product.store and row.store_product_id == product.store_product_id
            ):
                return row
        return None

    def add(self, product: TrackedProduct) -> TrackedProduct:
        if product.id is not None:
            raise ValueError("new products must not have an id")
        existing = self._conflict(product)
        if existing:
            raise DuplicateProductError("this product is already tracked", existing_id=existing.id)
        stored = replace(product, id=self._next_id)
        self._rows[stored.id] = stored
        self._next_id += 1
        return stored

    def get(self, product_id: int) -> TrackedProduct | None:
        return self._rows.get(product_id)

    def get_by_url(self, url: str) -> TrackedProduct | None:
        return next((p for p in self._rows.values() if p.url == url), None)

    def get_by_store_id(self, store: str, store_product_id: str) -> TrackedProduct | None:
        return next(
            (p for p in self._rows.values() if p.store == store and p.store_product_id == store_product_id),
            None,
        )

    def list(self, status: ProductStatus | None = None) -> list[TrackedProduct]:
        rows = sorted(self._rows.values(), key=lambda p: p.id or 0)
        return [p for p in rows if status is None or p.status is status]

    def update(self, product: TrackedProduct) -> TrackedProduct:
        if product.id not in self._rows:
            raise TrackedProductNotFoundError(f"no tracked product with id {product.id}")
        existing = self._conflict(product)
        if existing:
            raise DuplicateProductError("another tracked product has the same URL", existing_id=existing.id)
        self._rows[product.id] = product
        return product

    def delete(self, product_id: int) -> bool:
        return self._rows.pop(product_id, None) is not None

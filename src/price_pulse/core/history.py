"""Price history and notification records, and their repository interfaces."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Protocol

from price_pulse.core.models import ProductData


class ObservationSource(str, Enum):
    SAVED_PAGE = "saved_page"  # a page the user saved in their browser (Daraz)
    FETCHED = "fetched"  # read by Price Pulse itself (AliExpress API)


@dataclass(frozen=True)
class PriceRecord:
    """One successful observation. price is None only for an unpriced, out-of-stock product."""

    id: int | None
    product_id: int
    price: Decimal | None
    currency: str | None
    available: bool | None
    checked_at: datetime
    source: ObservationSource


class PriceHistoryRepository(Protocol):
    def add(
        self, product_id: int, observation: ProductData, checked_at: datetime, source: ObservationSource
    ) -> PriceRecord: ...
    def list_for_product(self, product_id: int, limit: int | None = None) -> list[PriceRecord]: ...
    def latest(self, product_id: int) -> PriceRecord | None: ...


class InMemoryPriceHistoryRepository:
    def __init__(self) -> None:
        self._rows: list[PriceRecord] = []

    def add(
        self, product_id: int, observation: ProductData, checked_at: datetime, source: ObservationSource
    ) -> PriceRecord:
        record = PriceRecord(
            id=len(self._rows) + 1,
            product_id=product_id,
            price=observation.price,
            currency=observation.currency,
            available=observation.available,
            checked_at=checked_at,
            source=source,
        )
        self._rows.append(record)
        return record

    def list_for_product(self, product_id: int, limit: int | None = None) -> list[PriceRecord]:
        rows = sorted((r for r in self._rows if r.product_id == product_id), key=lambda r: (r.checked_at, r.id))
        return rows[-limit:] if limit else rows

    def latest(self, product_id: int) -> PriceRecord | None:
        rows = self.list_for_product(product_id)
        return rows[-1] if rows else None


class NotificationStatus(str, Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"


@dataclass(frozen=True)
class NotificationRecord:
    id: int
    product_id: int
    price_record_id: int | None
    price: Decimal | None  # the price the alert was about (product currency)
    message: str
    status: NotificationStatus
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None


class NotificationRepository(Protocol):
    def add(
        self,
        product_id: int,
        message: str,
        created_at: datetime,
        price_record_id: int | None = None,
        price: Decimal | None = None,
    ) -> NotificationRecord: ...
    def get(self, notification_id: int) -> NotificationRecord | None: ...
    def mark_sent(self, notification_id: int, sent_at: datetime) -> NotificationRecord: ...
    def mark_failed(self, notification_id: int, error: str) -> NotificationRecord: ...
    def list_for_product(self, product_id: int) -> list[NotificationRecord]: ...
    def list_recent(self, limit: int = 20) -> list[NotificationRecord]: ...
    def list_undelivered(self) -> list[NotificationRecord]: ...
    def last_sent(self, product_id: int) -> NotificationRecord | None: ...
    def exists_for_price_record(self, price_record_id: int) -> bool: ...

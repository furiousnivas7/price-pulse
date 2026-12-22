"""One monitoring step for one product: read the price, store it, analyze, maybe alert.

The scheduler (Phase 07) calls Monitor.check() for each product that is due.
A failed read raises before anything is stored or sent.
"""

from __future__ import annotations

from dataclasses import dataclass

from price_pulse.core.history import PriceRecord
from price_pulse.core.price_engine import PriceAnalysis
from price_pulse.core.product_service import ProductService
from price_pulse.notifications.service import NotificationService, NotifyOutcome


@dataclass(frozen=True)
class CheckOutcome:
    record: PriceRecord
    analysis: PriceAnalysis
    notify: NotifyOutcome


class Monitor:
    def __init__(self, products: ProductService, notifier: NotificationService) -> None:
        self._products = products
        self._notifier = notifier

    def check(self, product_id: int, *, saved_html: str | None = None) -> CheckOutcome:
        record = self._products.record_check(product_id, saved_html=saved_html)
        product = self._products.get_product(product_id)
        analysis = self._products.analyze(product_id)
        outcome = self._notifier.maybe_notify(product, analysis, record)
        return CheckOutcome(record=record, analysis=analysis, notify=outcome)

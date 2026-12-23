"""One monitoring step for one product: read the price, store it, analyze, maybe alert.

Every check (manual or scheduled) is written to the check log and moves the
product's next due time (core/schedule.py). A failed read stores no price and
sends no alert: it is logged as a failed check and the error is re-raised.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from price_pulse.core.exceptions import BlockedError, PricePulseError
from price_pulse.core.history import PriceRecord
from price_pulse.core.price_engine import PriceAnalysis
from price_pulse.core.product_service import ProductService
from price_pulse.core.schedule import CheckStatus, ScheduleRepository, ScheduleState, next_check_time
from price_pulse.notifications.service import NotificationService, NotifyOutcome

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckOutcome:
    record: PriceRecord
    analysis: PriceAnalysis
    notify: NotifyOutcome
    schedule: ScheduleState | None = None


class Monitor:
    def __init__(
        self,
        products: ProductService,
        notifier: NotificationService,
        schedule: ScheduleRepository | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._products = products
        self._notifier = notifier
        self._schedule = schedule
        self._clock = clock

    def check(self, product_id: int, *, saved_html: str | None = None) -> CheckOutcome:
        product = self._products.get_product(product_id)  # unknown id: raise before logging anything
        try:
            record = self._products.record_check(product_id, saved_html=saved_html)
        except Exception as exc:
            self._log_failure(product_id, product.check_interval_hours, exc)
            raise

        analysis = self._products.analyze(product_id)
        outcome = self._notifier.maybe_notify(product, analysis, record)
        state = None
        if self._schedule is not None:
            now = self._clock()
            state = self._schedule.record(
                product_id,
                now,
                CheckStatus.OK,
                next_check_time(now, product.check_interval_hours, ok=True),
                price_record_id=record.id,
            )
        return CheckOutcome(record=record, analysis=analysis, notify=outcome, schedule=state)

    def record_added(self, product_id: int) -> ScheduleState | None:
        """Adding a product reads its first price: count that as a check so the next one waits the interval."""
        if self._schedule is None:
            return None
        product = self._products.get_product(product_id)
        latest = self._products.price_history(product_id, limit=1)
        now = self._clock()
        return self._schedule.record(
            product_id,
            now,
            CheckStatus.OK,
            next_check_time(now, product.check_interval_hours, ok=True),
            price_record_id=latest[-1].id if latest else None,
        )

    def _log_failure(self, product_id: int, interval_hours: int, exc: Exception) -> None:
        if self._schedule is None:
            return
        previous = self._schedule.get(product_id)
        failures = (previous.consecutive_failures if previous else 0) + 1
        blocked = isinstance(exc, BlockedError)
        now = self._clock()
        next_at = next_check_time(
            now,
            interval_hours,
            ok=False,
            consecutive_failures=failures,
            blocked=blocked,
            retry_after_seconds=exc.retry_after if blocked else None,  # type: ignore[union-attr]
        )
        # Internal errors (bugs) get their type logged but a generic message, never a traceback in the DB.
        message = str(exc) if isinstance(exc, PricePulseError) else "internal error (see logs)"
        try:
            self._schedule.record(
                product_id, now, CheckStatus.FAILED, next_at, error_type=type(exc).__name__, error=message
            )
        except Exception:  # never hide the original error behind a logging failure
            logger.exception("could not record failed check for product %s", product_id)

"""The scheduled job: check every product that is due, one at a time.

Products are picked from the database (check_schedule), so nothing is lost on
restart: anything that became due while the app was down is checked on the
first tick. One product failing never stops the others.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from price_pulse.adapters.registry import ScraperManager
from price_pulse.core.exceptions import PricePulseError
from price_pulse.core.monitor import Monitor
from price_pulse.core.schedule import ScheduleRepository

logger = logging.getLogger(__name__)


@dataclass
class TickReport:
    started_at: datetime
    checked: int = 0
    ok: int = 0
    failed: int = 0
    alerts_sent: int = 0
    errors: list[str] = field(default_factory=list)


class MonitorWorker:
    def __init__(
        self,
        monitor: Monitor,
        schedule: ScheduleRepository,
        manager: ScraperManager,
        *,
        max_checks_per_tick: int = 20,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._monitor = monitor
        self._schedule = schedule
        self._manager = manager
        self._max = max_checks_per_tick
        self._clock = clock

    def run_due(self) -> TickReport:
        report = TickReport(started_at=self._clock())
        stores = self._manager.live_stores
        due = self._schedule.due_product_ids(report.started_at, stores, self._max)
        if not due:
            logger.debug("no products due")
            return report

        logger.info("checking %d due product(s)", len(due))
        for product_id in due:
            report.checked += 1
            try:
                outcome = self._monitor.check(product_id)
            except PricePulseError as exc:
                report.failed += 1
                report.errors.append(f"product {product_id}: {type(exc).__name__}: {exc}")
                logger.warning("product %s check failed: %s: %s", product_id, type(exc).__name__, exc)
            except Exception as exc:  # a bug must not stop the other products
                report.failed += 1
                report.errors.append(f"product {product_id}: internal error {type(exc).__name__}")
                logger.exception("product %s check crashed", product_id)
            else:
                report.ok += 1
                if outcome.notify.delivered:
                    report.alerts_sent += 1
                logger.info(
                    "product %s: %s %s (%s)%s",
                    product_id,
                    outcome.analysis.current_price,
                    outcome.analysis.currency,
                    outcome.analysis.direction.value,
                    ", alert sent" if outcome.notify.delivered else "",
                )
        logger.info(
            "tick done: %d checked, %d ok, %d failed, %d alert(s)",
            report.checked, report.ok, report.failed, report.alerts_sent,
        )
        return report

"""Decide when to alert, deliver with retries, and record every attempt.

Idempotency rules (docs/DECISIONS.md D-036):
1. No alert unless the target is reached right now (price <= target, not out of stock).
2. Never two alerts for the same price observation.
3. If an earlier alert for this product is still undelivered, retry it instead of making a new one.
4. Nothing within the cooldown after the last sent alert.
5. Alert when the target is newly reached, or reached with no alert ever sent
   (e.g. notifications were set up later), or when the price is below the last
   alerted price ("dropped again").
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from price_pulse.core.history import NotificationRecord, NotificationRepository, NotificationStatus, PriceRecord
from price_pulse.core.price_engine import PriceAnalysis
from price_pulse.core.products import TrackedProduct
from price_pulse.notifications.ntfy import AlertMessage, NotificationError, NtfyClient
from price_pulse.notifications.templates import AlertReason, price_alert, retry_alert, setup_check_message

logger = logging.getLogger(__name__)

MAX_TOTAL_ATTEMPTS = 10  # across all retry rounds; after this an alert stays "failed"


@dataclass(frozen=True)
class NotifyOutcome:
    reason: AlertReason | None
    notification: NotificationRecord | None
    skipped: str | None = None  # why no alert was created

    @property
    def delivered(self) -> bool:
        return self.notification is not None and self.notification.status is NotificationStatus.SENT


def decide(
    analysis: PriceAnalysis,
    last_sent: NotificationRecord | None,
    now: datetime,
    cooldown: timedelta,
) -> tuple[AlertReason | None, str | None]:
    """Pure decision: (reason, None) to alert, or (None, why_not)."""
    if not analysis.target_reached:
        return None, "target not reached"
    if last_sent is not None and last_sent.sent_at is not None and now - last_sent.sent_at < cooldown:
        return None, "within cooldown of the last alert"
    if analysis.newly_reached_target or last_sent is None:
        return AlertReason.TARGET_REACHED, None
    if last_sent.price is not None and analysis.current_price is not None and analysis.current_price < last_sent.price:
        return AlertReason.DROPPED_FURTHER, None
    return None, "already alerted at this price or lower"


class NotificationService:
    def __init__(
        self,
        repository: NotificationRepository,
        sender: NtfyClient | None,
        *,
        cooldown_hours: int = 24,
        max_attempts: int = 3,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], None] = time.sleep,
        backoff_seconds: float = 2.0,
    ) -> None:
        self._repo = repository
        self._sender = sender
        self._cooldown = timedelta(hours=cooldown_hours)
        self._max_attempts = max_attempts
        self._clock = clock
        self._sleep = sleep
        self._backoff = backoff_seconds

    @property
    def configured(self) -> bool:
        return self._sender is not None

    def maybe_notify(self, product: TrackedProduct, analysis: PriceAnalysis, record: PriceRecord) -> NotifyOutcome:
        """Create and deliver an alert for this observation if the rules say so."""
        if self._sender is None:
            return NotifyOutcome(None, None, "notifications are not configured (set NTFY_TOPIC)")
        if record.id is not None and self._repo.exists_for_price_record(record.id):
            return NotifyOutcome(None, None, "already alerted for this observation")
        if any(n.product_id == product.id for n in self._repo.list_undelivered()):
            return NotifyOutcome(None, None, "an earlier alert is still waiting to be delivered")

        reason, why_not = decide(analysis, self._repo.last_sent(product.id), self._clock(), self._cooldown)  # type: ignore[arg-type]
        if reason is None:
            return NotifyOutcome(None, None, why_not)

        message = price_alert(product, analysis, reason)
        notification = self._repo.add(
            product.id,  # type: ignore[arg-type]
            message.body,
            self._clock(),
            price_record_id=record.id,
            price=analysis.current_price,
        )
        return NotifyOutcome(reason, self.deliver(notification, message))

    def deliver(self, notification: NotificationRecord, message: AlertMessage) -> NotificationRecord:
        """Try up to max_attempts times with exponential backoff. Every attempt is recorded."""
        if self._sender is None:
            raise RuntimeError("no notification sender configured")
        current = notification
        for attempt in range(self._max_attempts):
            if current.attempts >= MAX_TOTAL_ATTEMPTS:
                break
            try:
                self._sender.send(message)
            except NotificationError as exc:
                current = self._repo.mark_failed(current.id, str(exc))
                logger.warning("alert %s attempt %s failed: %s", current.id, current.attempts, exc)
                if not exc.retryable or attempt == self._max_attempts - 1:
                    break
                self._sleep(self._backoff * (2**attempt))
            else:
                return self._repo.mark_sent(current.id, self._clock())
        return current

    def retry_undelivered(self) -> list[NotificationRecord]:
        """Retry pending/failed alerts that haven't used up MAX_TOTAL_ATTEMPTS. Phase 07 runs this on a schedule."""
        results = []
        for notification in self._repo.list_undelivered():
            if notification.attempts < MAX_TOTAL_ATTEMPTS:
                results.append(self.deliver(notification, retry_alert(notification.message)))
        return results

    def send_test(self) -> str | None:
        """Send a test message (not recorded). Raises NotificationError on failure."""
        if self._sender is None:
            raise NotificationError("notifications are not configured (set NTFY_TOPIC)", retryable=False)
        return self._sender.send(setup_check_message())

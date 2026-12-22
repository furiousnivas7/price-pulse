from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from price_pulse.core.history import NotificationStatus, ObservationSource
from price_pulse.core.models import ProductData
from price_pulse.core.price_engine import analyze
from price_pulse.core.products import ProductStatus, TrackedProduct
from price_pulse.database import (
    SqliteNotificationRepository,
    SqlitePriceHistoryRepository,
    SqliteProductRepository,
    connect,
    migrate,
)
from price_pulse.notifications import AlertReason, NotificationError, NotificationService, decide
from price_pulse.notifications.service import MAX_TOTAL_ATTEMPTS
from price_pulse.notifications.templates import price_alert

T0 = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
URL = "https://www.daraz.lk/products/laptop-i1.html"


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


class FakeSender:
    """Fails with the queued errors, then succeeds."""

    def __init__(self, *errors):
        self.errors = list(errors)
        self.sent = []

    def send(self, message):
        if self.errors:
            raise self.errors.pop(0)
        self.sent.append(message)
        return "id"


class Env:
    def __init__(self, sender=None, cooldown_hours=24, max_attempts=3):
        self.db = connect(":memory:")
        migrate(self.db)
        self.clock = Clock()
        self.products = SqliteProductRepository(self.db)
        self.history = SqlitePriceHistoryRepository(self.db)
        self.repo = SqliteNotificationRepository(self.db)
        self.sender = sender if sender is not None else FakeSender()
        self.sleeps = []
        self.service = NotificationService(
            self.repo, self.sender, cooldown_hours=cooldown_hours, max_attempts=max_attempts,
            clock=self.clock, sleep=self.sleeps.append,
        )
        self.product = self.products.add(
            TrackedProduct(None, "daraz", "1", URL, "Gaming Laptop", Decimal("220000"), "LKR", 6,
                           ProductStatus.ACTIVE, T0, T0)
        )

    def observe(self, price, available=True, hours=6):
        """Record an observation, analyze, and run the alert rules, like Monitor.check does."""
        self.clock.advance(hours=hours)
        data = ProductData("daraz", "1", URL, "Gaming Laptop", Decimal(price) if price else None,
                           "LKR" if price else None, available)
        record = self.history.add(self.product.id, data, self.clock(), ObservationSource.SAVED_PAGE)
        analysis = analyze(self.product, self.history.list_for_product(self.product.id))
        return self.service.maybe_notify(self.product, analysis, record)


# ---------------------------------------------------------------- happy path
def test_alert_when_target_newly_reached():
    env = Env()
    assert env.observe("250000").notification is None
    outcome = env.observe("215000")
    assert outcome.reason is AlertReason.TARGET_REACHED
    assert outcome.delivered
    n = outcome.notification
    assert (n.status, n.attempts, n.price) == (NotificationStatus.SENT, 1, Decimal("215000.00"))
    assert len(env.sender.sent) == 1
    body = env.sender.sent[0].body
    assert "Previous price: Rs. 250,000.00" in body and "Current price: Rs. 215,000.00" in body
    assert "Your target: Rs. 220,000.00" in body and URL in body


def test_five_checks_below_target_send_one_alert():
    """PRD idempotency example: checked five times while below target -> one alert."""
    env = Env()
    env.observe("250000")
    outcomes = [env.observe("215000") for _ in range(5)]
    assert [o.delivered for o in outcomes] == [True, False, False, False, False]
    assert len(env.sender.sent) == 1
    assert len(env.repo.list_for_product(env.product.id)) == 1


def test_dropped_further_after_cooldown():
    env = Env(cooldown_hours=24)
    env.observe("215000")  # first alert (first observation already at target)
    assert env.observe("210000", hours=6).skipped == "within cooldown of the last alert"
    outcome = env.observe("205000", hours=24)
    assert outcome.reason is AlertReason.DROPPED_FURTHER and outcome.delivered
    assert "Price dropped again" in env.sender.sent[-1].title


def test_not_cheaper_than_last_alert_after_cooldown():
    env = Env(cooldown_hours=1)
    env.observe("215000")
    assert env.observe("218000", hours=48).skipped == "already alerted at this price or lower"


def test_recross_after_rising_above_target():
    env = Env(cooldown_hours=24)
    env.observe("215000")
    env.observe("230000", hours=30)
    assert env.observe("219000", hours=30).reason is AlertReason.TARGET_REACHED


def test_out_of_stock_at_target_does_not_alert():
    env = Env()
    assert env.observe("200000", available=False).skipped == "target not reached"
    assert env.sender.sent == []


def test_unpriced_observation_never_alerts():
    env = Env()
    assert env.observe(None, available=False).notification is None


def test_not_configured_skips_and_records_nothing():
    env = Env()
    env.service = NotificationService(env.repo, None, clock=env.clock)
    outcome = env.observe("200000")
    assert outcome.notification is None and "not configured" in outcome.skipped
    assert env.repo.list_for_product(env.product.id) == []


def test_alert_once_configured_later_even_without_a_new_crossing():
    env = Env()
    env.service = NotificationService(env.repo, None, clock=env.clock)
    env.observe("200000")
    env.service = NotificationService(env.repo, env.sender, clock=env.clock, sleep=env.sleeps.append)
    assert env.observe("200000").reason is AlertReason.TARGET_REACHED


def test_same_observation_never_alerted_twice():
    env = Env()
    env.clock.advance(hours=1)
    data = ProductData("daraz", "1", URL, "L", Decimal("200000"), "LKR", True)
    record = env.history.add(env.product.id, data, env.clock(), ObservationSource.SAVED_PAGE)
    analysis = analyze(env.product, env.history.list_for_product(env.product.id))
    assert env.service.maybe_notify(env.product, analysis, record).delivered
    assert env.service.maybe_notify(env.product, analysis, record).skipped == "already alerted for this observation"


# ---------------------------------------------------------------- retries
def test_retryable_failures_back_off_then_succeed():
    env = Env(sender=FakeSender(NotificationError("timeout", retryable=True), NotificationError("503", retryable=True)))
    env.observe("250000")
    outcome = env.observe("215000")
    assert outcome.delivered
    assert outcome.notification.attempts == 3
    assert env.sleeps == [2.0, 4.0]


def test_permanent_failure_stops_immediately():
    env = Env(sender=FakeSender(NotificationError("HTTP 401", retryable=False)))
    outcome = env.observe("215000")
    n = outcome.notification
    assert (n.status, n.attempts, n.last_error) == (NotificationStatus.FAILED, 1, "HTTP 401")
    assert env.sleeps == []


def test_all_attempts_fail_then_no_duplicate_on_next_check():
    errors = [NotificationError("down", retryable=True) for _ in range(3)]
    env = Env(sender=FakeSender(*errors))
    first = env.observe("215000").notification
    assert (first.status, first.attempts) == (NotificationStatus.FAILED, 3)
    outcome = env.observe("210000")
    assert outcome.skipped == "an earlier alert is still waiting to be delivered"
    assert len(env.repo.list_for_product(env.product.id)) == 1


def test_retry_undelivered_sends_stored_body():
    errors = [NotificationError("down", retryable=True) for _ in range(3)]
    env = Env(sender=FakeSender(*errors))
    failed = env.observe("215000").notification
    results = env.service.retry_undelivered()
    assert [n.status for n in results] == [NotificationStatus.SENT]
    assert results[0].attempts == 4
    assert env.sender.sent[-1].body == failed.message
    assert env.service.retry_undelivered() == []  # nothing left


def test_total_attempts_are_capped():
    errors = [NotificationError("down", retryable=True) for _ in range(50)]
    env = Env(sender=FakeSender(*errors))
    env.observe("215000")
    for _ in range(10):
        env.service.retry_undelivered()
    n = env.repo.list_for_product(env.product.id)[0]
    assert n.attempts == MAX_TOTAL_ATTEMPTS
    assert n.status is NotificationStatus.FAILED


def test_send_test_requires_configuration():
    env = Env()
    assert env.service.send_test() == "id"
    with pytest.raises(NotificationError):
        NotificationService(env.repo, None).send_test()


# ---------------------------------------------------------------- pure rules
def test_decide_rules_directly():
    product = TrackedProduct(1, "daraz", "1", URL, "L", Decimal("100"), "LKR", 6, ProductStatus.ACTIVE, T0, T0)
    from price_pulse.core.history import PriceRecord

    def rec(i, price):
        return PriceRecord(i, 1, Decimal(price), "LKR", True, T0 + timedelta(hours=i), ObservationSource.FETCHED)

    above = analyze(product, [rec(1, "150")])
    assert decide(above, None, T0, timedelta(hours=24)) == (None, "target not reached")
    reached = analyze(product, [rec(1, "150"), rec(2, "90")])
    assert decide(reached, None, T0, timedelta(0))[0] is AlertReason.TARGET_REACHED


def test_template_marks_new_low_and_truncates_title():
    long_name = "Laptop " * 40
    product = TrackedProduct(1, "daraz", "1", URL, long_name, Decimal("100"), "LKR", 6, ProductStatus.ACTIVE, T0, T0)
    from price_pulse.core.history import PriceRecord

    history = [
        PriceRecord(1, 1, Decimal("150"), "LKR", True, T0, ObservationSource.FETCHED),
        PriceRecord(2, 1, Decimal("90"), "LKR", True, T0 + timedelta(hours=1), ObservationSource.FETCHED),
    ]
    msg = price_alert(product, analyze(product, history), AlertReason.TARGET_REACHED)
    assert len(msg.title) == 120 and msg.title.endswith("…")
    assert "Lowest price seen so far!" in msg.body
    assert msg.click == URL and msg.priority == 4

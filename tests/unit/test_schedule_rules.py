from datetime import UTC, datetime, timedelta

import pytest

from price_pulse.core.schedule import BLOCKED_MAX_WAIT, next_check_time

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def test_ok_waits_the_interval():
    assert next_check_time(NOW, 6, ok=True) == NOW + timedelta(hours=6)


@pytest.mark.parametrize(
    ("failures", "wait"),
    [(1, timedelta(minutes=30)), (2, timedelta(hours=1)), (3, timedelta(hours=2)), (4, timedelta(hours=4))],
)
def test_failure_backs_off_from_30_minutes(failures, wait):
    assert next_check_time(NOW, 24, ok=False, consecutive_failures=failures) == NOW + wait


def test_failure_retry_never_later_than_interval():
    assert next_check_time(NOW, 3, ok=False, consecutive_failures=10) == NOW + timedelta(hours=3)


def test_zero_failures_treated_as_first():
    assert next_check_time(NOW, 6, ok=False, consecutive_failures=0) == NOW + timedelta(minutes=30)


def test_blocked_waits_at_least_the_interval_and_doubles():
    assert next_check_time(NOW, 6, ok=False, consecutive_failures=1, blocked=True) == NOW + timedelta(hours=6)
    assert next_check_time(NOW, 6, ok=False, consecutive_failures=2, blocked=True) == NOW + timedelta(hours=12)


def test_blocked_honours_long_retry_after():
    got = next_check_time(NOW, 1, ok=False, consecutive_failures=1, blocked=True, retry_after_seconds=4 * 3600)
    assert got == NOW + timedelta(hours=4)


def test_blocked_capped_at_48_hours():
    got = next_check_time(NOW, 24, ok=False, consecutive_failures=6, blocked=True)
    assert got == NOW + BLOCKED_MAX_WAIT

"""When is a product next due? Pure rules plus the schedule records.

- After a successful check: wait the product's interval.
- After a failure (network, parse, API error): retry sooner, backing off
  30 min, 1 h, 2 h, ... but never later than the normal interval.
- After the site refused us (HTTP 403/429): wait LONGER than usual, at least
  the interval or the site's Retry-After, doubling each time, up to 48 h.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Protocol

FAILURE_FIRST_RETRY = timedelta(minutes=30)
BLOCKED_MAX_WAIT = timedelta(hours=48)


class CheckStatus(str, Enum):
    OK = "ok"
    FAILED = "failed"


@dataclass(frozen=True)
class ScheduleState:
    product_id: int
    next_check_at: datetime
    consecutive_failures: int
    last_checked_at: datetime | None
    last_status: CheckStatus | None
    last_error: str | None


@dataclass(frozen=True)
class CheckLogEntry:
    id: int
    product_id: int
    checked_at: datetime
    status: CheckStatus
    error_type: str | None
    error: str | None
    price_record_id: int | None


@dataclass(frozen=True)
class CheckStats:
    ok: int
    failed: int


def next_check_time(
    now: datetime,
    interval_hours: int,
    *,
    ok: bool,
    consecutive_failures: int = 0,
    blocked: bool = False,
    retry_after_seconds: float | None = None,
) -> datetime:
    """consecutive_failures counts the failure just recorded (1 = first failure)."""
    interval = timedelta(hours=interval_hours)
    if ok:
        return now + interval
    n = max(1, consecutive_failures)
    if blocked:
        base = max(interval, timedelta(seconds=retry_after_seconds or 0))
        return now + min(base * 2 ** (n - 1), BLOCKED_MAX_WAIT)
    return now + min(FAILURE_FIRST_RETRY * 2 ** (n - 1), interval)


class ScheduleRepository(Protocol):
    def get(self, product_id: int) -> ScheduleState | None: ...
    def due_product_ids(self, now: datetime, stores: list[str], limit: int) -> list[int]: ...
    def record(
        self,
        product_id: int,
        checked_at: datetime,
        status: CheckStatus,
        next_check_at: datetime,
        *,
        error_type: str | None = None,
        error: str | None = None,
        price_record_id: int | None = None,
    ) -> ScheduleState: ...
    def recent_log(self, product_id: int, limit: int = 10) -> list[CheckLogEntry]: ...
    def stats(self, since: datetime | None = None) -> CheckStats: ...

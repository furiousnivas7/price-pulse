"""Price statistics for one product, from its recorded history only.

Every number is labelled with how it was obtained (FR-12, D-057):
- observed:   a price that was actually seen (lowest, highest, current, ...)
- calculated: exact arithmetic on observations (averages, % changes, volatility)
- estimate:   a model of the data, not a fact (trend line, days to target)

Pure functions, Decimal only, no UI or database imports.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from price_pulse.core.history import PriceRecord
from price_pulse.core.money import format_money
from price_pulse.core.price_engine import percent_change

CENT = Decimal("0.01")
TENTH = Decimal("0.1")
SECONDS_PER_DAY = Decimal(86400)
TREND_WINDOW_DAYS = 30
TREND_MIN_POINTS = 3
TREND_MIN_SPAN = timedelta(days=1)
FLAT_TREND_PERCENT = Decimal(1)  # under 1% change across the window reads as flat
MAX_ESTIMATE_DAYS = Decimal(365)


class FigureKind(str, Enum):
    OBSERVED = "observed"
    CALCULATED = "calculated"
    ESTIMATE = "estimate"


@dataclass(frozen=True)
class Figure:
    key: str
    label: str
    value: Decimal | int | str | None
    kind: FigureKind
    unit: str = ""  # a currency code, "%", "days", "per day" or ""
    note: str = ""
    at: datetime | None = None  # when an observed value was seen


@dataclass(frozen=True)
class PricePoint:
    at: datetime
    price: Decimal


@dataclass(frozen=True)
class Trend:
    """Least-squares line through the recent prices. An estimate, never a fact."""

    slope_per_day: Decimal  # currency units per day, negative = falling
    direction: str  # "falling", "rising" or "flat"
    window_days: int
    points: int
    days_to_target: Decimal | None  # only when falling towards a target above it
    note: str
    start_at: datetime  # the fitted line, for drawing it
    fitted_start: Decimal
    end_at: datetime
    fitted_end: Decimal


@dataclass(frozen=True)
class ProductStats:
    currency: str
    target_price: Decimal
    observations: int  # priced observations
    unpriced: int  # out of stock with no price shown
    first_at: datetime | None
    last_at: datetime | None
    current: PricePoint | None  # latest observation, if it had a price
    last_known: PricePoint | None  # latest priced observation
    lowest: PricePoint | None  # first time the lowest price was seen
    highest: PricePoint | None
    mean: Decimal | None
    time_weighted_mean: Decimal | None
    median: Decimal | None
    change_since_first: Decimal | None
    change_since_first_pct: Decimal | None
    below_highest_pct: Decimal | None
    volatility_pct: Decimal | None
    drops: int
    rises: int
    largest_drop: Decimal | None
    largest_drop_pct: Decimal | None
    largest_drop_at: datetime | None
    trend: Trend | None

    def figures(self) -> list[Figure]:
        c, obs, calc, est = self.currency, FigureKind.OBSERVED, FigureKind.CALCULATED, FigureKind.ESTIMATE
        n = f"over {self.observations} observation{'s' if self.observations != 1 else ''}"
        out = [
            Figure("current", "Current price", self.current.price if self.current else None, obs, c,
                   "" if self.current else "the latest check showed no price",
                   self.current.at if self.current else None),
            Figure("lowest", "Lowest seen", self.lowest.price if self.lowest else None, obs, c,
                   "", self.lowest.at if self.lowest else None),
            Figure("highest", "Highest seen", self.highest.price if self.highest else None, obs, c,
                   "", self.highest.at if self.highest else None),
            Figure("mean", "Average price", self.mean, calc, c, f"mean {n}"),
            Figure("time_weighted_mean", "Average over time", self.time_weighted_mean, calc, c,
                   "each price weighted by how long it lasted"),
            Figure("median", "Median price", self.median, calc, c, n),
            Figure("change_since_first", "Change since first seen", self.change_since_first_pct, calc, "%",
                   _money_note(self.change_since_first, c)),
            Figure("below_highest", "Below the highest price", self.below_highest_pct, calc, "%"),
            Figure("volatility", "Volatility", self.volatility_pct, calc, "%",
                   "standard deviation as a % of the average (0 = never changed)"),
            Figure("drops", "Price drops", self.drops, calc, "", f"and {self.rises} rise(s)"),
            Figure("largest_drop", "Largest single drop", self.largest_drop_pct, calc, "%",
                   _money_note(-self.largest_drop if self.largest_drop else None, c), self.largest_drop_at),
        ]
        t = self.trend
        out.append(Figure("trend", "Trend", t.direction if t else None, est, "",
                          t.note if t else "needs 3+ prices over at least a day"))
        out.append(Figure("trend_slope", "Trend per day", t.slope_per_day if t else None, est, c,
                          f"fitted line over the last {t.window_days} days" if t else ""))
        out.append(Figure("days_to_target", "Days to target at this trend", t.days_to_target if t else None, est,
                          "days", self._days_to_target_note()))
        return out

    def _days_to_target_note(self) -> str:
        t, last = self.trend, self.last_known
        if t is None:
            return ""
        if t.days_to_target is not None:
            return "if the trend simply continued: not a prediction"
        if last is not None and last.price <= self.target_price:
            return "already at or below the target"
        if t.direction != "falling":
            return f"the trend is {t.direction}, not falling"
        return "more than a year away at this rate"


def figure_text(f: Figure) -> str:
    """The value as people read it: 'Rs. 215,000.00', '-14.00%', '1.3 days', 'falling', or '-'."""
    if f.value is None:
        return "-"
    if isinstance(f.value, Decimal) and f.unit and f.unit not in {"%", "days"}:
        text = ("-" if f.value < 0 else "") + format_money(abs(f.value), f.unit)
        return text + (" per day" if f.key == "trend_slope" else "")
    if f.unit == "%":
        return f"{'+' if f.value > 0 and f.key in {'change_since_first'} else ''}{f.value}%"  # type: ignore[operator]
    if f.unit == "days":
        return f"{f.value} days"
    return str(f.value)


def _money_note(value: Decimal | None, currency: str) -> str:
    """A signed money change in words: 'down Rs. 50.00', 'up US $1.20', 'no change'."""
    if value is None:
        return ""
    if value == 0:
        return "no change"
    return f"{'down' if value < 0 else 'up'} {format_money(abs(value), currency)}"


def _q(value: Decimal, step: Decimal = CENT) -> Decimal:
    return value.quantize(step, rounding=ROUND_HALF_UP)


def _days(delta: timedelta) -> Decimal:
    return Decimal(delta.total_seconds()) / SECONDS_PER_DAY


def priced_points(records: Sequence[PriceRecord]) -> list[PricePoint]:
    """Observations that had a price, oldest first. Out-of-stock readings with a price count (D-035)."""
    return [PricePoint(r.checked_at, r.price) for r in sorted(records, key=lambda r: r.checked_at) if r.price is not None]


def time_weighted_mean(records: Sequence[PriceRecord]) -> Decimal | None:
    """Each price holds until the next observation. Needs two observations to have any duration."""
    ordered = sorted(records, key=lambda r: r.checked_at)
    total, weight = Decimal(0), Decimal(0)
    for current, following in zip(ordered, ordered[1:], strict=False):
        if current.price is None:
            continue
        seconds = Decimal((following.checked_at - current.checked_at).total_seconds())
        total += current.price * seconds
        weight += seconds
    return _q(total / weight) if weight > 0 else None


def trend(
    points: Sequence[PricePoint], target: Decimal, *, window_days: int = TREND_WINDOW_DAYS
) -> Trend | None:
    """Fit price = a + b * days over the last window. None when there isn't enough data to fit."""
    if not points:
        return None
    end = points[-1].at
    recent = [p for p in points if p.at >= end - timedelta(days=window_days)]
    if len(recent) < TREND_MIN_POINTS or recent[-1].at - recent[0].at < TREND_MIN_SPAN:
        return None
    xs = [_days(p.at - recent[0].at) for p in recent]
    ys = [p.price for p in recent]
    x_mean, y_mean = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - x_mean) ** 2 for x in xs)
    if sxx == 0:
        return None
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys, strict=True)) / sxx
    span = xs[-1]
    change_over_window = slope * span
    if abs(change_over_window) < y_mean * FLAT_TREND_PERCENT / 100:
        direction = "flat"
    else:
        direction = "falling" if slope < 0 else "rising"

    days_to_target = None
    latest = recent[-1].price
    note = f"fitted to {len(recent)} prices over {_q(span, TENTH)} days"
    if direction == "falling" and latest > target:
        days = (latest - target) / -slope
        if days <= MAX_ESTIMATE_DAYS:
            days_to_target = _q(days, TENTH)
        else:
            note += "; the target is more than a year away at this rate"
    intercept = y_mean - slope * x_mean
    return Trend(
        slope_per_day=_q(slope), direction=direction, window_days=window_days,
        points=len(recent), days_to_target=days_to_target, note=note,
        start_at=recent[0].at, fitted_start=_q(intercept), end_at=end, fitted_end=_q(intercept + slope * span),
    )


def product_stats(records: Sequence[PriceRecord], currency: str, target_price: Decimal) -> ProductStats:
    ordered = sorted(records, key=lambda r: r.checked_at)
    points = priced_points(ordered)
    prices = [p.price for p in points]
    latest = ordered[-1] if ordered else None

    lowest = min(points, key=lambda p: p.price) if points else None  # min/max keep the first occurrence
    highest = max(points, key=lambda p: p.price) if points else None
    current = PricePoint(latest.checked_at, latest.price) if latest and latest.price is not None else None
    last_known = points[-1] if points else None

    drops = rises = 0
    largest_drop: Decimal | None = None
    largest_drop_pct: Decimal | None = None
    largest_drop_at: datetime | None = None
    for before, after in zip(points, points[1:], strict=False):
        if after.price < before.price:
            drops += 1
            drop = before.price - after.price
            if largest_drop is None or drop > largest_drop:
                largest_drop, largest_drop_at = drop, after.at
                largest_drop_pct = percent_change(before.price, after.price)
        elif after.price > before.price:
            rises += 1

    exact_mean = sum(prices) / len(prices) if prices else None
    mean = _q(exact_mean) if exact_mean is not None else None
    volatility = _q(statistics.pstdev(prices) / exact_mean * 100) if len(prices) >= 2 and exact_mean else None

    first = points[0] if points else None
    reference = last_known
    return ProductStats(
        currency=currency,
        target_price=target_price,
        observations=len(points),
        unpriced=len(ordered) - len(points),
        first_at=ordered[0].checked_at if ordered else None,
        last_at=latest.checked_at if latest else None,
        current=current,
        last_known=last_known,
        lowest=lowest,
        highest=highest,
        mean=mean,
        time_weighted_mean=time_weighted_mean(ordered),
        median=_q(statistics.median(prices)) if prices else None,
        change_since_first=(reference.price - first.price) if first and reference and len(points) > 1 else None,
        change_since_first_pct=percent_change(first.price, reference.price)
        if first and reference and len(points) > 1 else None,
        below_highest_pct=_q((highest.price - reference.price) / highest.price * 100)
        if highest and reference and len(points) > 1 else None,
        volatility_pct=volatility,
        drops=drops,
        rises=rises,
        largest_drop=largest_drop,
        largest_drop_pct=largest_drop_pct,
        largest_drop_at=largest_drop_at,
        trend=trend(points, target_price),
    )

"""Price comparison engine: turn a product's history into a decision-ready analysis.

Pure functions only: no network, no database. Rules:
- Only priced observations count as prices. An unpriced record (out of stock,
  no price shown) is never treated as 0. Failed reads never reach this module
  (they are not stored, D-030).
- Never compare across currencies: a record in another currency raises.
- The target is "reached" only when the latest observation has a price at or
  below the target AND the product is not known to be out of stock.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from price_pulse.core.exceptions import CurrencyMismatchError
from price_pulse.core.history import PriceRecord
from price_pulse.core.products import TrackedProduct

_PERCENT = Decimal("0.01")


class PriceDirection(str, Enum):
    FIRST = "first"  # no earlier price to compare with
    DROPPED = "dropped"
    ROSE = "rose"
    UNCHANGED = "unchanged"
    UNKNOWN = "unknown"  # the latest observation has no price


class ObservationStatus(str, Enum):
    NO_DATA = "no_data"  # nothing recorded yet
    PRICED = "priced"
    OUT_OF_STOCK = "out_of_stock"  # priced or not, the store says it can't be bought
    NO_PRICE = "no_price"  # observed, but no price shown


@dataclass(frozen=True)
class PriceAnalysis:
    product_id: int | None
    currency: str
    target_price: Decimal
    status: ObservationStatus
    current_price: Decimal | None
    previous_price: Decimal | None
    change: Decimal | None  # current - previous (negative = cheaper)
    change_percent: Decimal | None  # rounded to 2 places, e.g. -8.51
    direction: PriceDirection
    lowest_price: Decimal | None  # over all priced observations, including current
    highest_price: Decimal | None
    observations: int  # priced observations
    target_reached: bool
    target_previously_reached: bool  # did the observation just before this one meet the target?
    gap_to_target: Decimal | None  # current - target (positive = still above target)
    previous_lowest: Decimal | None  # lowest price before the current observation

    @property
    def newly_reached_target(self) -> bool:
        """True when this observation crossed into the target zone. Phase 06 alerts on this."""
        return self.target_reached and not self.target_previously_reached

    @property
    def is_new_low(self) -> bool:
        """True when the current price is strictly below every earlier price."""
        return (
            self.current_price is not None
            and self.previous_lowest is not None
            and self.current_price < self.previous_lowest
        )


def percent_change(previous: Decimal, current: Decimal) -> Decimal:
    """((current - previous) / previous) * 100, rounded half-up to 2 places."""
    if previous <= 0:
        raise ValueError("previous price must be positive")
    return ((current - previous) / previous * 100).quantize(_PERCENT, rounding=ROUND_HALF_UP)


def meets_target(price: Decimal | None, target: Decimal, available: bool | None) -> bool:
    """A price meets the target only if it exists, is <= target, and the item isn't out of stock."""
    return price is not None and price <= target and available is not False


def _direction(previous: Decimal | None, current: Decimal | None) -> PriceDirection:
    if current is None:
        return PriceDirection.UNKNOWN
    if previous is None:
        return PriceDirection.FIRST
    if current < previous:
        return PriceDirection.DROPPED
    if current > previous:
        return PriceDirection.ROSE
    return PriceDirection.UNCHANGED


def analyze(product: TrackedProduct, history: Sequence[PriceRecord]) -> PriceAnalysis:
    """Analyze a product's history (oldest first). The last record is the current observation."""
    for record in history:
        if record.currency is not None and record.currency != product.currency:
            raise CurrencyMismatchError(
                f"product {product.id} is tracked in {product.currency} but a price is in {record.currency}"
            )

    latest = history[-1] if history else None
    earlier = list(history[:-1])
    priced_all = [r for r in history if r.price is not None]
    priced_earlier = [r for r in earlier if r.price is not None]
    previous = priced_earlier[-1] if priced_earlier else None

    current_price = latest.price if latest else None
    previous_price = previous.price if previous else None

    if latest is None:
        status = ObservationStatus.NO_DATA
    elif latest.available is False:
        status = ObservationStatus.OUT_OF_STOCK
    elif latest.price is None:
        status = ObservationStatus.NO_PRICE
    else:
        status = ObservationStatus.PRICED

    change = change_pct = None
    if current_price is not None and previous_price is not None:
        change = current_price - previous_price
        change_pct = percent_change(previous_price, current_price)

    prices = [r.price for r in priced_all]
    return PriceAnalysis(
        product_id=product.id,
        currency=product.currency,
        target_price=product.target_price,
        status=status,
        current_price=current_price,
        previous_price=previous_price,
        change=change,
        change_percent=change_pct,
        direction=_direction(previous_price, current_price),
        lowest_price=min(prices) if prices else None,
        highest_price=max(prices) if prices else None,
        observations=len(prices),
        target_reached=meets_target(current_price, product.target_price, latest.available if latest else None),
        # The observation right before this one, priced or not: an item that went out of
        # stock and came back at target counts as newly reached (worth an alert).
        target_previously_reached=(
            meets_target(earlier[-1].price, product.target_price, earlier[-1].available) if earlier else False
        ),
        gap_to_target=(current_price - product.target_price) if current_price is not None else None,
        previous_lowest=min((r.price for r in priced_earlier), default=None),  # type: ignore[type-var]
    )

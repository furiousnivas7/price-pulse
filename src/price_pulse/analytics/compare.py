"""Compare the same item across stores.

Products are compared only when you put them in the same compare group (you
decide they are the same item and variant). Prices are compared only within one
currency: Price Pulse never converts LKR and USD (D-008, D-016). Shipping and
import costs are not known, so they are never included.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from price_pulse.core.history import PriceRecord
from price_pulse.core.products import TrackedProduct

MIN_STALE_AFTER = timedelta(hours=24)
NOTE_SHIPPING = "Shipping, fees and import costs are not included."
NOTE_CURRENCIES = "Offers in different currencies are not ranked against each other: Price Pulse doesn't convert currencies."


@dataclass(frozen=True)
class Offer:
    product_id: int
    name: str
    store: str
    currency: str
    price: Decimal | None  # latest observed price
    available: bool | None
    observed_at: datetime | None
    stale: bool  # not checked for a while: may no longer be true
    usable: bool  # priced, not out of stock, not stale
    reason: str  # why it isn't usable, or ""


@dataclass(frozen=True)
class Comparison:
    group: str
    offers: list[Offer]  # usable first (cheapest first), then the rest
    cheapest: dict[str, Offer]  # per currency
    savings: dict[str, Decimal]  # per currency: most expensive usable minus cheapest
    notes: list[str] = field(default_factory=list)


def group_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def stale_after(product: TrackedProduct) -> timedelta:
    return max(timedelta(hours=2 * product.check_interval_hours), MIN_STALE_AFTER)


def make_offer(product: TrackedProduct, latest: PriceRecord | None, now: datetime) -> Offer:
    if latest is None:
        return Offer(product.id, product.name, product.store, product.currency, None, None, None,  # type: ignore[arg-type]
                     False, False, "no price recorded yet")
    stale = now - latest.checked_at > stale_after(product)
    if latest.price is None:
        reason = "no price at the last check"
    elif latest.available is False:
        reason = "out of stock"
    elif stale:
        reason = f"last checked {latest.checked_at.astimezone().strftime('%Y-%m-%d')}: may be out of date"
    else:
        reason = ""
    return Offer(
        product_id=product.id,  # type: ignore[arg-type]
        name=product.name,
        store=product.store,
        currency=product.currency,
        price=latest.price,
        available=latest.available,
        observed_at=latest.checked_at,
        stale=stale,
        usable=not reason,
        reason=reason,
    )


def compare(group: str, offers: Sequence[Offer]) -> Comparison:
    usable = sorted((o for o in offers if o.usable), key=lambda o: (o.currency, o.price))
    rest = [o for o in offers if not o.usable]
    cheapest: dict[str, Offer] = {}
    savings: dict[str, Decimal] = {}
    for offer in usable:
        cheapest.setdefault(offer.currency, offer)
    for currency, best in cheapest.items():
        dearest = max(o.price for o in usable if o.currency == currency)  # type: ignore[type-var]
        if dearest > best.price:  # type: ignore[operator]
            savings[currency] = dearest - best.price  # type: ignore[operator]
    notes = [NOTE_SHIPPING]
    if len({o.currency for o in offers}) > 1:
        notes.append(NOTE_CURRENCIES)
    if len(usable) < 2:
        notes.append("At least two current, in-stock offers in the same currency are needed to compare.")
    return Comparison(group=group, offers=[*usable, *rest], cheapest=cheapest, savings=savings, notes=notes)

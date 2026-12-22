from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from price_pulse.core.exceptions import CurrencyMismatchError
from price_pulse.core.history import ObservationSource, PriceRecord
from price_pulse.core.price_engine import (
    ObservationStatus,
    PriceDirection,
    analyze,
    meets_target,
    percent_change,
)
from price_pulse.core.products import ProductStatus, TrackedProduct

T0 = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)


def product(target="220000", currency="LKR"):
    return TrackedProduct(
        1, "daraz", "1", "https://www.daraz.lk/products/x-i1.html", "Gaming Laptop",
        Decimal(target), currency, 6, ProductStatus.ACTIVE, T0, T0,
    )


def history(*points, currency="LKR"):
    """points: price strings, None (no price), or (price, available) tuples."""
    records = []
    for i, point in enumerate(points):
        price, available = point if isinstance(point, tuple) else (point, True)
        records.append(
            PriceRecord(
                id=i + 1,
                product_id=1,
                price=Decimal(price) if price is not None else None,
                currency=currency if price is not None else None,
                available=available,
                checked_at=T0 + timedelta(days=i),
                source=ObservationSource.SAVED_PAGE,
            )
        )
    return records


def test_prd_example_price_drop_reaches_target():
    """PRD: 250,000 -> 245,000 -> 235,000 -> 215,000 with a 220,000 target."""
    a = analyze(product(), history("250000", "245000", "235000", "215000"))
    assert a.status is ObservationStatus.PRICED
    assert a.current_price == Decimal("215000")
    assert a.previous_price == Decimal("235000")
    assert a.change == Decimal("-20000")
    assert a.change_percent == Decimal("-8.51")
    assert a.direction is PriceDirection.DROPPED
    assert (a.lowest_price, a.highest_price, a.observations) == (Decimal("215000"), Decimal("250000"), 4)
    assert a.target_reached is True
    assert a.newly_reached_target is True
    assert a.is_new_low is True
    assert a.gap_to_target == Decimal("-5000")


def test_no_history():
    a = analyze(product(), [])
    assert a.status is ObservationStatus.NO_DATA
    assert a.direction is PriceDirection.UNKNOWN
    assert a.current_price is None and a.lowest_price is None
    assert a.target_reached is False and a.newly_reached_target is False
    assert a.observations == 0


def test_first_observation():
    a = analyze(product(), history("250000"))
    assert a.direction is PriceDirection.FIRST
    assert a.previous_price is None and a.change is None and a.change_percent is None
    assert a.is_new_low is False
    assert a.gap_to_target == Decimal("30000")


def test_first_observation_already_at_target_is_newly_reached():
    assert analyze(product(), history("200000")).newly_reached_target is True


@pytest.mark.parametrize(
    "prices, direction, change, pct",
    [
        (("100", "120"), PriceDirection.ROSE, "20", "20.00"),
        (("100", "100"), PriceDirection.UNCHANGED, "0", "0.00"),
        (("3", "2"), PriceDirection.DROPPED, "-1", "-33.33"),
        (("6", "7"), PriceDirection.ROSE, "1", "16.67"),
    ],
)
def test_direction_and_change(prices, direction, change, pct):
    a = analyze(product(target="1"), history(*prices))
    assert a.direction is direction
    assert a.change == Decimal(change)
    assert a.change_percent == Decimal(pct)


def test_percent_rounds_half_up():
    assert percent_change(Decimal("400.00"), Decimal("400.02")) == Decimal("0.01")  # 0.005% -> 0.01
    assert percent_change(Decimal("400.00"), Decimal("399.98")) == Decimal("-0.01")


def test_percent_change_needs_positive_previous():
    with pytest.raises(ValueError):
        percent_change(Decimal("0"), Decimal("5"))


def test_price_exactly_at_target_counts():
    assert analyze(product(), history("250000", "220000")).target_reached is True


def test_staying_below_target_is_not_newly_reached():
    """The basis for not sending the same alert on every check (Phase 06)."""
    a = analyze(product(), history("250000", "215000", "210000"))
    assert a.target_reached is True
    assert a.target_previously_reached is True
    assert a.newly_reached_target is False


def test_rising_back_above_target():
    a = analyze(product(), history("215000", "225000"))
    assert a.target_reached is False
    assert a.target_previously_reached is True
    assert a.direction is PriceDirection.ROSE


def test_out_of_stock_at_target_price_does_not_count():
    a = analyze(product(), history("250000", ("210000", False)))
    assert a.status is ObservationStatus.OUT_OF_STOCK
    assert a.current_price == Decimal("210000")
    assert a.target_reached is False


def test_back_in_stock_at_target_is_newly_reached():
    a = analyze(product(), history("210000", (None, False), "210000"))
    assert a.target_previously_reached is False  # the observation just before was out of stock
    assert a.newly_reached_target is True
    assert a.previous_price == Decimal("210000")  # compared with the last *priced* observation
    assert a.direction is PriceDirection.UNCHANGED


def test_unpriced_observation_is_never_zero():
    a = analyze(product(), history("250000", "240000", (None, False)))
    assert a.status is ObservationStatus.OUT_OF_STOCK
    assert a.current_price is None
    assert a.direction is PriceDirection.UNKNOWN
    assert a.previous_price == Decimal("240000")
    assert a.lowest_price == Decimal("240000")  # not 0
    assert a.observations == 2
    assert a.change is None and a.gap_to_target is None
    assert a.target_reached is False


def test_no_price_but_not_out_of_stock():
    a = analyze(product(), history("250000", (None, None)))
    assert a.status is ObservationStatus.NO_PRICE
    assert a.target_reached is False


def test_unknown_availability_can_reach_target():
    """AliExpress's API doesn't report stock: unknown is not 'out of stock'."""
    a = analyze(product(target="15", currency="USD"), history(("12.99", None), currency="USD"))
    assert a.target_reached is True


def test_equal_to_previous_low_is_not_a_new_low():
    a = analyze(product(), history("215000", "230000", "215000"))
    assert a.lowest_price == Decimal("215000")
    assert a.is_new_low is False


def test_currency_mismatch_raises():
    with pytest.raises(CurrencyMismatchError):
        analyze(product(currency="LKR"), history("10", currency="USD"))


@pytest.mark.parametrize(
    "price, target, available, expected",
    [
        ("100", "100", True, True),
        ("100.01", "100", True, False),
        ("50", "100", False, False),
        ("50", "100", None, True),
        (None, "100", True, False),
    ],
)
def test_meets_target(price, target, available, expected):
    assert meets_target(Decimal(price) if price else None, Decimal(target), available) is expected

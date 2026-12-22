from decimal import Decimal

import pytest

from price_pulse.core.exceptions import ValidationError
from price_pulse.core.validation import validate_interval_hours, validate_name, validate_target_price


@pytest.mark.parametrize(
    "value, expected",
    [
        (220000, "220000.00"),
        ("220000", "220000.00"),
        ("220,000", "220000.00"),
        (" 12.99 ", "12.99"),
        (Decimal("12.5"), "12.50"),
        ("1e3", "1000.00"),
        ("0.01", "0.01"),
        ("100000000", "100000000.00"),
    ],
)
def test_valid_target_prices(value, expected):
    assert validate_target_price(value) == Decimal(expected)


@pytest.mark.parametrize(
    "value",
    [0, -1, "0", "-5", "", "   ", "abc", "Rs. 220000", "NaN", "Infinity", "12.999", "100000000.01", 12.5, True, None],
)
def test_invalid_target_prices(value):
    with pytest.raises(ValidationError):
        validate_target_price(value)


def test_validation_error_is_also_a_value_error():
    with pytest.raises(ValueError):
        validate_target_price(0)


@pytest.mark.parametrize("value, expected", [(1, 1), (6, 6), ("12", 12), (" 168 ", 168)])
def test_valid_intervals(value, expected):
    assert validate_interval_hours(value) == expected


@pytest.mark.parametrize("value", [0, -1, 169, "6.5", 6.0, "", "six", True])
def test_invalid_intervals(value):
    with pytest.raises(ValidationError):
        validate_interval_hours(value)


def test_name_is_trimmed_and_whitespace_collapsed():
    assert validate_name("  Gaming   Laptop \n") == "Gaming Laptop"


@pytest.mark.parametrize("value", ["", "   ", "x" * 201, None, 5])
def test_invalid_names(value):
    with pytest.raises(ValidationError):
        validate_name(value)

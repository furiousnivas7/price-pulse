from decimal import Decimal

import pytest

from price_pulse.core.exceptions import ParseError
from price_pulse.core.money import detect_currency, parse_price


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Rs. 700", "700.00"),
        ("Rs. 250,000", "250000.00"),
        ("Rs.250,000.00", "250000.00"),
        ("LKR 215000", "215000.00"),
        ("LKR250000", "250000.00"),
        ("රු. 1,500", "1500.00"),
        ("US $12.99", "12.99"),
        ("$1,234.56", "1234.56"),
        ("12.99", "12.99"),
        ("12,99", "12.99"),
        ("1.234,56", "1234.56"),
        ("1.234.567", "1234567.00"),
        ("  Rs. 250 000 ", "250000.00"),
        ("0.5", "0.50"),
    ],
)
def test_parse_price_formats(text, expected):
    assert parse_price(text) == Decimal(expected)


def test_parse_price_returns_decimal():
    assert isinstance(parse_price("Rs. 700"), Decimal)


@pytest.mark.parametrize(
    "text",
    [None, "", "   ", "Rs.", "Price on request", "Rs. 0", "0.00", "Rs. 700 - Rs. 900", "1 to 2"],
)
def test_parse_price_rejects_bad_input_instead_of_returning_zero(text):
    with pytest.raises(ParseError):
        parse_price(text)


@pytest.mark.parametrize(
    "text, code",
    [
        ("Rs. 700", "LKR"),
        ("Rs.700", "LKR"),
        ("LKR 1", "LKR"),
        ("LKR250000", "LKR"),
        ("රු. 1,500", "LKR"),
        ("US $12.99", "USD"),
        ("USD 5", "USD"),
        ("$5", "USD"),
        ("12.99", None),
        ("Rsvp 12", None),
    ],
)
def test_detect_currency(text, code):
    assert detect_currency(text) == code

"""Parse price strings into Decimal amounts and detect their currency."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from price_pulse.core.exceptions import ParseError

_SYMBOLS = {"LKR": "Rs. ", "USD": "US $"}
_CENT = Decimal("0.01")


def format_money(amount: Decimal | None, currency: str | None) -> str:
    """Human-readable amount, e.g. 'Rs. 250,000.00' or 'US $12.99'. None -> 'n/a'."""
    if amount is None:
        return "n/a"
    symbol = _SYMBOLS.get(currency or "", f"{currency} " if currency else "")
    return f"{symbol}{amount.quantize(_CENT):,}"


def to_minor_units(amount: Decimal) -> int:
    """Decimal amount -> whole cents. Refuses fractions of a cent instead of rounding."""
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise ValueError(f"{amount} has more than 2 decimal places")
    return int(cents)


def from_minor_units(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(_CENT)

_CURRENCY_MARKERS: tuple[tuple[str, str], ...] = (
    # Order matters: check the specific markers before the bare "$".
    (r"\bLKR", "LKR"),
    (r"\bRs\.?(?=[\s\d]|$)", "LKR"),
    ("රු", "LKR"),
    (r"\bUSD", "USD"),
    (r"\bUS\s?\$", "USD"),
    (r"\$", "USD"),
)

_NUMBER = re.compile(r"\d[\d.,\s]*")


def detect_currency(text: str) -> str | None:
    """Return the ISO code for the currency named in text, or None."""
    for pattern, code in _CURRENCY_MARKERS:
        if re.search(pattern, text, re.IGNORECASE):
            return code
    return None


def _normalize_number(raw: str) -> str:
    s = re.sub(r"\s", "", raw).rstrip(".,")
    has_comma, has_dot = "," in s, "." in s
    if has_comma and has_dot:
        # The right-most separator is the decimal point: 1,234.56 or 1.234,56
        if s.rfind(",") > s.rfind("."):
            return s.replace(".", "").replace(",", ".")
        return s.replace(",", "")
    if has_comma:
        parts = s.split(",")
        # A single comma followed by exactly two digits is a decimal comma: 12,99
        if len(parts) == 2 and len(parts[1]) == 2:
            return f"{parts[0]}.{parts[1]}"
        return s.replace(",", "")
    if s.count(".") > 1:
        return s.replace(".", "")  # 1.234.567 = thousands separators
    return s


def parse_price(text: str | None) -> Decimal:
    """Parse a single price such as 'Rs. 250,000' or 'US $12.99'.

    Raises ParseError for empty input, ranges ('Rs. 700 - Rs. 900'), or
    anything that isn't a positive amount. Never returns 0.
    """
    if text is None or not str(text).strip():
        raise ParseError("empty price text")
    text = str(text).strip()

    numbers = _NUMBER.findall(text)
    numbers = [n for n in numbers if n.strip(" .,")]
    if not numbers:
        raise ParseError(f"no number in price text {text!r}")
    if len(numbers) > 1:
        raise ParseError(f"ambiguous price text (range or several numbers): {text!r}")

    try:
        value = Decimal(_normalize_number(numbers[0]))
    except InvalidOperation as exc:
        raise ParseError(f"cannot parse price {text!r}") from exc

    if not value.is_finite() or value <= 0:
        raise ParseError(f"price must be positive, got {text!r}")
    return value.quantize(Decimal("0.01"))

"""Validate user input. Never trust raw values from a form, CLI, or API."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from price_pulse.core.exceptions import ValidationError

MAX_TARGET_PRICE = Decimal("100000000")  # 100 million in any supported currency
MIN_INTERVAL_HOURS = 1
MAX_INTERVAL_HOURS = 168  # one week
DEFAULT_INTERVAL_HOURS = 6
MAX_NAME_LENGTH = 200
MAX_GROUP_LENGTH = 80


def validate_target_price(value: Decimal | int | str) -> Decimal:
    """Return the target as a 2-decimal Decimal. Floats are refused (rounding errors)."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationError("target price must be a whole number, Decimal or numeric string, not a float")
    if isinstance(value, str):
        value = value.strip().replace(",", "")
        if not value:
            raise ValidationError("target price is required")
    try:
        price = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f"target price {value!r} is not a number") from None

    if not price.is_finite():
        raise ValidationError("target price must be a finite number")
    if price <= 0:
        raise ValidationError("target price must be greater than zero")
    if price > MAX_TARGET_PRICE:
        raise ValidationError(f"target price must be at most {MAX_TARGET_PRICE}")
    if price != price.quantize(Decimal("0.01")):
        raise ValidationError("target price can have at most 2 decimal places")
    return price.quantize(Decimal("0.01"))


def validate_interval_hours(value: int | str) -> int:
    """Return a check interval in whole hours between 1 and 168."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationError("check interval must be a whole number of hours")
    try:
        hours = int(str(value).strip())
    except ValueError:
        raise ValidationError(f"check interval {value!r} is not a whole number") from None
    if not MIN_INTERVAL_HOURS <= hours <= MAX_INTERVAL_HOURS:
        raise ValidationError(
            f"check interval must be between {MIN_INTERVAL_HOURS} and {MAX_INTERVAL_HOURS} hours"
        )
    return hours


def validate_compare_group(value: str | None) -> str | None:
    """A compare group name (1 to 80 characters), or None / blank to leave every group."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("compare group must be text")
    group = " ".join(value.split())
    if not group:
        return None
    if len(group) > MAX_GROUP_LENGTH:
        raise ValidationError(f"compare group must be at most {MAX_GROUP_LENGTH} characters")
    return group


def validate_name(value: str) -> str:
    """Return a trimmed display name of 1 to 200 characters."""
    if not isinstance(value, str):
        raise ValidationError("name must be text")
    name = " ".join(value.split())
    if not name:
        raise ValidationError("name must not be empty")
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(f"name must be at most {MAX_NAME_LENGTH} characters")
    return name

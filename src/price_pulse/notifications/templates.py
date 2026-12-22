"""Notification message templates."""

from __future__ import annotations

from enum import Enum

from price_pulse.core.money import format_money
from price_pulse.core.price_engine import PriceAnalysis
from price_pulse.core.products import TrackedProduct
from price_pulse.notifications.ntfy import AlertMessage

MAX_TITLE = 120


class AlertReason(str, Enum):
    TARGET_REACHED = "target_reached"
    DROPPED_FURTHER = "dropped_further"  # already at target, and cheaper than the last alert


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def price_alert(product: TrackedProduct, analysis: PriceAnalysis, reason: AlertReason) -> AlertMessage:
    money = lambda v: format_money(v, product.currency)  # noqa: E731
    headline = "Target price reached" if reason is AlertReason.TARGET_REACHED else "Price dropped again"

    lines = ["PRICE PULSE ALERT!", "", f"Product: {product.name}"]
    if analysis.previous_price is not None:
        lines.append(f"Previous price: {money(analysis.previous_price)}")
    lines.append(f"Current price: {money(analysis.current_price)}")
    lines.append(f"Your target: {money(product.target_price)}")
    if analysis.is_new_low:
        lines.append("Lowest price seen so far!")
    lines += ["", f"Store: {product.store}", f"Product URL: {product.url}"]

    return AlertMessage(
        title=_short(f"{headline}: {product.name}", MAX_TITLE),
        body="\n".join(lines),
        tags=("moneybag", "chart_with_downwards_trend"),
        priority=4,
        click=product.url,
    )


def retry_alert(body: str) -> AlertMessage:
    """Re-send a stored alert body (title and link aren't stored)."""
    return AlertMessage(title="Price Pulse alert", body=body, tags=("moneybag",), priority=4)


def setup_check_message() -> AlertMessage:
    return AlertMessage(
        title="Price Pulse test",
        body="Notifications are working. You'll get an alert here when a product reaches its target price.",
        tags=("white_check_mark",),
        priority=3,
    )

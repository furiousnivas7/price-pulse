"""Notifications: ntfy delivery, message templates and alert rules."""

from price_pulse.notifications.ntfy import AlertMessage, NotificationError, NtfyClient
from price_pulse.notifications.service import NotificationService, NotifyOutcome, decide
from price_pulse.notifications.templates import AlertReason

__all__ = [
    "AlertMessage",
    "AlertReason",
    "NotificationError",
    "NotificationService",
    "NotifyOutcome",
    "NtfyClient",
    "decide",
]

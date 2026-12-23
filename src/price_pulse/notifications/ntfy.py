"""ntfy client: publish a message to a (self-hosted) ntfy server.

Uses ntfy's JSON publishing (POST to the server root with a JSON body) rather
than header-based publishing, because product names can contain non-ASCII
text (e.g. Sinhala) that HTTP headers can't carry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import requests

from price_pulse.core.exceptions import PricePulseError


class NotificationError(PricePulseError):
    """Delivery failed. retryable=True for timeouts, network errors, 429 and 5xx."""

    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class AlertMessage:
    title: str
    body: str
    tags: tuple[str, ...] = ()
    priority: int = 3  # ntfy: 1 (min) to 5 (max)
    click: str | None = None  # URL opened when the notification is tapped

    def __post_init__(self) -> None:
        if not 1 <= self.priority <= 5:
            raise ValueError("priority must be 1-5")
        if not self.body.strip():
            raise ValueError("body must not be empty")


@dataclass
class NtfyClient:
    server: str
    topic: str = field(repr=False)
    token: str = field(default="", repr=False)
    timeout_seconds: float = 10
    user_agent: str = "PricePulse"
    session: Any = None

    def __post_init__(self) -> None:
        self.server = self.server.rstrip("/")
        self.session = self.session or requests.Session()

    def payload(self, message: AlertMessage) -> dict[str, Any]:
        data: dict[str, Any] = {
            "topic": self.topic,
            "title": message.title,
            "message": message.body,
            "priority": message.priority,
        }
        if message.tags:
            data["tags"] = list(message.tags)
        if message.click:
            data["click"] = message.click
        return data

    def send(self, message: AlertMessage) -> str | None:
        """Publish the message. Returns ntfy's message id, or raises NotificationError."""
        headers = {"User-Agent": self.user_agent}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = self.session.post(
                f"{self.server}/", json=self.payload(message), headers=headers, timeout=self.timeout_seconds,
                allow_redirects=False,  # never resend the token somewhere else (D-060)
            )
        except requests.Timeout:
            raise NotificationError(f"ntfy timed out after {self.timeout_seconds}s", retryable=True) from None
        except requests.RequestException as exc:
            raise NotificationError(f"cannot reach ntfy server: {type(exc).__name__}", retryable=True) from None

        status = response.status_code
        if 300 <= status < 400:
            raise NotificationError(
                f"ntfy answered with a redirect (HTTP {status}): check NTFY_SERVER (http vs https?)", retryable=False
            )
        if status in (401, 403):
            raise NotificationError(f"ntfy rejected the request (HTTP {status}): check NTFY_TOKEN", retryable=False)
        if status == 429:
            raise NotificationError("ntfy rate limit hit (HTTP 429)", retryable=True)
        if status >= 500:
            raise NotificationError(f"ntfy server error (HTTP {status})", retryable=True)
        if status >= 400:
            raise NotificationError(f"ntfy refused the message (HTTP {status})", retryable=False)
        try:
            return response.json().get("id")
        except (ValueError, AttributeError):
            return None

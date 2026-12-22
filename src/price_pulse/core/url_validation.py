"""Validate and normalize product URLs before any request is made.

This is the SSRF guard: only https/http URLs on the approved-host allowlist
pass. IP addresses, credentials in the URL, and non-default ports are rejected.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from urllib.parse import urlsplit, urlunsplit

from price_pulse.core.exceptions import InvalidURLError

MAX_URL_LENGTH = 2048


def validate_url(url: str, allowed_hosts: Iterable[str]) -> str:
    """Return a normalized https URL (no query, no fragment) or raise InvalidURLError."""
    if not isinstance(url, str) or not url.strip():
        raise InvalidURLError("URL is empty")
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise InvalidURLError("URL is too long")
    if any(c.isspace() for c in url) or any(ord(c) < 32 for c in url):
        raise InvalidURLError("URL contains whitespace or control characters")

    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise InvalidURLError(f"malformed URL: {exc}") from exc

    if parts.scheme.lower() not in {"http", "https"}:
        raise InvalidURLError("only http and https URLs are allowed")
    if parts.username is not None or parts.password is not None:
        raise InvalidURLError("URLs with credentials are not allowed")
    if port not in (None, 80, 443):
        raise InvalidURLError("non-standard ports are not allowed")

    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise InvalidURLError("URL has no host")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise InvalidURLError("IP-address URLs are not allowed")

    allowed = {h.strip().lower() for h in allowed_hosts if h.strip()}
    if host not in allowed:
        raise InvalidURLError(f"host {host!r} is not on the approved-store allowlist")

    path = parts.path or "/"
    # Query strings are dropped: they carry tracking data, and Daraz's robots.txt
    # disallows URLs containing "from=".
    return urlunsplit(("https", host, path, "", ""))

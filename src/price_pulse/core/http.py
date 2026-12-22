"""Polite HTTP client: allowlisted hosts, timeouts, per-host delay, clear errors."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import urlsplit

import requests

from price_pulse.core.exceptions import BlockedError, FetchError, InvalidURLError, ProductNotFoundError

logger = logging.getLogger(__name__)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None  # HTTP-date form: not worth parsing here


class HttpClient:
    def __init__(
        self,
        *,
        allowed_hosts: Iterable[str],
        user_agent: str,
        timeout_seconds: float,
        min_delay_seconds: float,
        session: requests.Session | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._allowed = {h.lower() for h in allowed_hosts}
        self._timeout = timeout_seconds
        self._min_delay = min_delay_seconds
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": user_agent})
        self._clock = clock
        self._sleep = sleep
        self._last_request: dict[str, float] = {}

    def get_text(self, url: str) -> str:
        return self._request("GET", url).text

    def post_json(self, url: str, data: dict[str, str]) -> Any:
        response = self._request("POST", url, data=data)
        try:
            return response.json()
        except ValueError as exc:
            raise FetchError(f"response from {urlsplit(url).hostname} is not JSON") from exc

    def _wait_for_host(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            remaining = self._min_delay - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def _request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        host = (urlsplit(url).hostname or "").lower()
        if host not in self._allowed:
            raise InvalidURLError(f"refusing request to non-allowlisted host {host!r}")

        self._wait_for_host(host)
        try:
            response = self._session.request(method, url, timeout=self._timeout, **kwargs)
        except requests.Timeout as exc:
            raise FetchError(f"timed out after {self._timeout}s contacting {host}") from exc
        except requests.RequestException as exc:
            raise FetchError(f"network error contacting {host}: {type(exc).__name__}") from exc

        status = response.status_code
        if status in (403, 429):
            raise BlockedError(
                f"{host} refused the request (HTTP {status}); backing off",
                status_code=status,
                retry_after=_retry_after_seconds(response.headers.get("Retry-After")),
            )
        if status == 404:
            raise ProductNotFoundError(f"{host} returned 404")
        if status >= 400:
            raise FetchError(f"{host} returned HTTP {status}")
        logger.debug("%s %s -> %s", method, host, status)  # host only: URLs may carry secrets
        return response

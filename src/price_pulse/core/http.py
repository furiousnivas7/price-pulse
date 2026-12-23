"""Polite HTTP client: allowlisted hosts, timeouts, per-host delay, clear errors.

Security (Phase 10, D-060):
- Redirects are never followed blindly: each hop must be https and on the
  allowlist again, at most MAX_REDIRECTS hops. Otherwise a store could bounce
  us to an internal address (SSRF).
- Bodies are read in chunks and capped at MAX_RESPONSE_BYTES, so a huge or
  endless response can't exhaust memory.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests

from price_pulse.core.exceptions import BlockedError, FetchError, InvalidURLError, ProductNotFoundError

logger = logging.getLogger(__name__)

MAX_REDIRECTS = 3
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
REDIRECT_CODES = {301, 302, 303, 307, 308}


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
        response, body = self._request("GET", url)
        return body.decode(response.encoding or "utf-8", errors="replace")

    def post_json(self, url: str, data: dict[str, str]) -> Any:
        _, body = self._request("POST", url, data=data)
        try:
            return json.loads(body)
        except ValueError as exc:
            raise FetchError(f"response from {urlsplit(url).hostname} is not JSON") from exc

    def _wait_for_host(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            remaining = self._min_delay - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def _check_url(self, url: str) -> str:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if host not in self._allowed:
            raise InvalidURLError(f"refusing request to non-allowlisted host {host!r}")
        if parts.scheme != "https":
            raise InvalidURLError(f"refusing non-https request to {host}")
        return host

    def _request(self, method: str, url: str, **kwargs: Any) -> tuple[requests.Response, bytes]:
        for _hop in range(MAX_REDIRECTS + 1):
            host = self._check_url(url)
            response = self._send(method, url, host, **kwargs)
            if response.status_code not in REDIRECT_CODES:
                return response, self._checked_body(response, host)
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise FetchError(f"{host} sent a redirect without a location")
            url = urljoin(url, location)
            if response.status_code == 303:
                method, kwargs = "GET", {k: v for k, v in kwargs.items() if k != "data"}
            logger.debug("%s redirected to %s", host, (urlsplit(url).hostname or "?"))
        raise FetchError(f"too many redirects (more than {MAX_REDIRECTS}) starting from {urlsplit(url).hostname}")

    def _send(self, method: str, url: str, host: str, **kwargs: Any) -> requests.Response:
        self._wait_for_host(host)
        try:
            return self._session.request(
                method, url, timeout=self._timeout, allow_redirects=False, stream=True, **kwargs
            )
        except requests.Timeout as exc:
            raise FetchError(f"timed out after {self._timeout}s contacting {host}") from exc
        except requests.RequestException as exc:
            raise FetchError(f"network error contacting {host}: {type(exc).__name__}") from exc

    def _read_capped(self, response: requests.Response, host: str) -> bytes:
        declared = response.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
            response.close()
            raise FetchError(f"response from {host} is too large ({int(declared)} bytes)")
        chunks, size = [], 0
        try:
            for chunk in response.iter_content(chunk_size=64 * 1024):
                size += len(chunk)
                if size > MAX_RESPONSE_BYTES:
                    raise FetchError(f"response from {host} is larger than {MAX_RESPONSE_BYTES} bytes")
                chunks.append(chunk)
        except requests.RequestException as exc:
            raise FetchError(f"network error reading from {host}: {type(exc).__name__}") from exc
        finally:
            response.close()
        return b"".join(chunks)

    def _checked_body(self, response: requests.Response, host: str) -> bytes:
        status = response.status_code
        if status >= 400:
            response.close()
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
        logger.debug("%s -> %s", host, status)  # host only: URLs may carry secrets
        return self._read_capped(response, host)

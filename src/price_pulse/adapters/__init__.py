"""Store adapters. Importing this package registers every adapter."""

from __future__ import annotations

from urllib.parse import urlsplit

from price_pulse.adapters.aliexpress import AliExpressAdapter, AliExpressApiClient
from price_pulse.adapters.base import BaseScraper
from price_pulse.adapters.daraz import DarazAdapter
from price_pulse.adapters.registry import ScraperManager, register_adapter, registered_adapters
from price_pulse.config import Settings
from price_pulse.core.http import HttpClient

__all__ = [
    "AliExpressAdapter",
    "BaseScraper",
    "DarazAdapter",
    "ScraperManager",
    "build_scraper_manager",
    "register_adapter",
    "registered_adapters",
]


def build_scraper_manager(settings: Settings, http: HttpClient | None = None) -> ScraperManager:
    """Wire the adapters from settings. AliExpress works only when API keys are set."""
    api_host = (urlsplit(settings.aliexpress_api_url).hostname or "").lower()
    if http is None:
        http = HttpClient(
            allowed_hosts=(*settings.allowed_hosts, api_host),
            user_agent=settings.user_agent,
            timeout_seconds=settings.request_timeout_seconds,
            min_delay_seconds=settings.min_request_delay_seconds,
        )

    client = None
    if settings.aliexpress_configured:
        client = AliExpressApiClient(
            http,
            app_key=settings.aliexpress_app_key,
            app_secret=settings.aliexpress_app_secret,
            api_url=settings.aliexpress_api_url,
            tracking_id=settings.aliexpress_tracking_id,
        )

    return ScraperManager([DarazAdapter(), AliExpressAdapter(client)], settings.allowed_hosts)

"""Adapter registry and the ScraperManager that routes URLs to adapters.

Adding a store: write one module with a BaseScraper subclass decorated with
@register_adapter, and import it in adapters/__init__.py. Nothing else changes.
"""

from __future__ import annotations

from collections.abc import Iterable

from price_pulse.adapters.base import BaseScraper
from price_pulse.core.exceptions import UnsupportedStoreError
from price_pulse.core.models import ProductData
from price_pulse.core.url_validation import validate_url

_REGISTRY: dict[str, type[BaseScraper]] = {}


def register_adapter(cls: type[BaseScraper]) -> type[BaseScraper]:
    """Class decorator: add an adapter class to the registry."""
    store = getattr(cls, "store", None)
    if not store or not getattr(cls, "hosts", None) or not getattr(cls, "currency", None):
        raise TypeError(f"{cls.__name__} must define `store`, `hosts` and `currency`")
    existing = _REGISTRY.get(store)
    if existing is not None and existing is not cls:
        raise ValueError(f"an adapter for store {store!r} is already registered")
    _REGISTRY[store] = cls
    return cls


def registered_adapters() -> dict[str, type[BaseScraper]]:
    return dict(_REGISTRY)


class ScraperManager:
    """Validates a URL, picks the adapter for its host, and runs it."""

    def __init__(self, adapters: Iterable[BaseScraper], allowed_hosts: Iterable[str]) -> None:
        self._adapters = list(adapters)
        self._allowed_hosts = tuple(allowed_hosts)

    @property
    def stores(self) -> list[str]:
        return [a.store for a in self._adapters]

    @property
    def live_stores(self) -> list[str]:
        """Stores the scheduler can check unattended right now."""
        return [a.store for a in self._adapters if a.can_fetch_live]

    def resolve(self, url: str) -> tuple[BaseScraper, str]:
        """Return (adapter, normalized_url). Raises InvalidURLError or UnsupportedStoreError."""
        normalized = validate_url(url, self._allowed_hosts)
        for adapter in self._adapters:
            if adapter.handles(normalized):
                adapter.product_id_from_url(normalized)  # rejects non-product pages early
                return adapter, normalized
        raise UnsupportedStoreError(f"no adapter supports {normalized}")

    def extract(self, url: str) -> ProductData:
        adapter, normalized = self.resolve(url)
        return adapter.extract_product(normalized)

"""The common interface every store adapter implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar
from urllib.parse import urlsplit

from price_pulse.core.models import ProductData


class BaseScraper(ABC):
    """One adapter per store. All store-specific logic lives in the subclass.

    Subclasses set `store` (a short id such as "daraz") and `hosts` (the
    hostnames they handle), and implement extract_product().
    """

    store: ClassVar[str]
    hosts: ClassVar[tuple[str, ...]]

    @classmethod
    def handles(cls, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host in cls.hosts

    @abstractmethod
    def product_id_from_url(self, url: str) -> str:
        """Return the store's product id, or raise InvalidURLError if the URL isn't a product page."""

    @abstractmethod
    def extract_product(self, url: str) -> ProductData:
        """Return normalized product data for a validated URL, or raise a ScrapeError."""

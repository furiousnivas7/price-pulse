"""The common interface every store adapter implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar
from urllib.parse import urlsplit

from price_pulse.core.exceptions import ScrapeError
from price_pulse.core.models import ProductData


class BaseScraper(ABC):
    """One adapter per store. All store-specific logic lives in the subclass.

    Subclasses set `store` (a short id such as "daraz"), `hosts` (the
    hostnames they handle) and `currency` (the one currency the store's
    prices come in), and implement extract_product().
    """

    store: ClassVar[str]
    hosts: ClassVar[tuple[str, ...]]
    currency: ClassVar[str]
    supports_saved_pages: ClassVar[bool] = False

    @property
    def can_fetch_live(self) -> bool:
        """True if extract_product() can run unattended (the scheduler only checks these stores)."""
        return True

    def extract_from_html(self, html: str, url: str) -> ProductData:
        """Parse a page the user saved in their browser. Only some stores support this."""
        raise ScrapeError(f"{self.store} does not support saved pages")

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

"""Exception hierarchy for Price Pulse.

Every scraping failure is an exception, never a fake price. Callers catch
ScrapeError to record a failed check without raising an alert.
"""

from __future__ import annotations


class PricePulseError(Exception):
    """Base class for all Price Pulse errors."""


class InvalidURLError(PricePulseError):
    """The URL is malformed, unsafe, or not on the approved-host allowlist."""


class UnsupportedStoreError(PricePulseError):
    """The URL is allowed but no adapter handles its host."""


class ValidationError(PricePulseError, ValueError):
    """User input (target price, interval, name) failed validation."""


class DuplicateProductError(PricePulseError):
    """The product is already being tracked."""

    def __init__(self, message: str, existing_id: int | None = None):
        super().__init__(message)
        self.existing_id = existing_id


class CurrencyMismatchError(PricePulseError):
    """Prices in different currencies were about to be compared."""


class DatabaseBusyError(PricePulseError):
    """Another program held the database for longer than the busy timeout."""


class TrackedProductNotFoundError(PricePulseError):
    """No tracked product has the given id."""


class ScrapeError(PricePulseError):
    """Base class for failures while extracting product data."""


class FetchError(ScrapeError):
    """Network failure, timeout, or unexpected HTTP status."""


class BlockedError(FetchError):
    """The site refused the request (HTTP 403 or 429). Back off."""

    def __init__(self, message: str, status_code: int, retry_after: float | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class ProductNotFoundError(ScrapeError):
    """The product does not exist (404, or the API returned no product)."""


class ParseError(ScrapeError):
    """The page or API response did not have the expected structure."""


class PriceMissingError(ParseError):
    """The product was found but no valid price could be extracted."""


class LiveAccessDisabledError(ScrapeError):
    """Live fetching is turned off for this store (see docs/DECISIONS.md)."""


class ApiError(ScrapeError):
    """An official store API returned an error (auth, quota, bad request)."""

"""Product management: add, view, update, pause, resume and remove tracked products."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal

from price_pulse.adapters.base import BaseScraper
from price_pulse.adapters.registry import ScraperManager
from price_pulse.core.exceptions import DuplicateProductError, TrackedProductNotFoundError, ValidationError
from price_pulse.core.history import ObservationSource, PriceHistoryRepository, PriceRecord
from price_pulse.core.models import ProductData
from price_pulse.core.price_engine import PriceAnalysis, analyze, meets_target
from price_pulse.core.products import ProductRepository, ProductStatus, TrackedProduct
from price_pulse.core.validation import (
    DEFAULT_INTERVAL_HOURS,
    validate_compare_group,
    validate_interval_hours,
    validate_name,
    validate_target_price,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class AddProductResult:
    product: TrackedProduct
    observation: ProductData  # the first reading
    price_record: PriceRecord | None = None  # set when a history repository is configured

    @property
    def target_already_met(self) -> bool:
        obs = self.observation
        return meets_target(obs.price, self.product.target_price, obs.available)


class ProductService:
    def __init__(
        self,
        manager: ScraperManager,
        repository: ProductRepository,
        clock: Callable[[], datetime] = _utc_now,
        *,
        history: PriceHistoryRepository | None = None,
        transaction: Callable[[], AbstractContextManager[object]] = nullcontext,
    ) -> None:
        self._manager = manager
        self._repo = repository
        self._clock = clock
        self._history = history
        self._transaction = transaction  # Database.transaction for SQLite

    # ----- create -----
    def add_product(
        self,
        url: str,
        target_price: Decimal | int | str,
        *,
        check_interval_hours: int | str = DEFAULT_INTERVAL_HOURS,
        name: str | None = None,
        saved_html: str | None = None,
    ) -> AddProductResult:
        """Validate everything, refuse duplicates, read the product once, then save it.

        saved_html: a page the user saved in their browser (required for Daraz).
        """
        target = validate_target_price(target_price)
        interval = validate_interval_hours(check_interval_hours)
        custom_name = validate_name(name) if name is not None else None

        adapter, normalized = self._manager.resolve(url)
        store_product_id = adapter.product_id_from_url(normalized)

        existing = self._repo.get_by_url(normalized) or self._repo.get_by_store_id(adapter.store, store_product_id)
        if existing:
            raise DuplicateProductError(
                f"already tracking this product (id {existing.id})", existing_id=existing.id
            )

        observation, source = self._observe(adapter, normalized, saved_html)

        now = self._clock()
        new_product = TrackedProduct(
            id=None,
            store=adapter.store,
            store_product_id=observation.store_product_id,
            url=normalized,
            name=custom_name or validate_name(observation.title[:200]),
            target_price=target,
            currency=adapter.currency,
            check_interval_hours=interval,
            status=ProductStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )
        with self._transaction():  # product and first price are saved together or not at all
            product = self._repo.add(new_product)
            record = self._history.add(product.id, observation, now, source) if self._history else None
        return AddProductResult(product=product, observation=observation, price_record=record)

    # ----- price checks -----
    def record_check(self, product_id: int, *, saved_html: str | None = None) -> PriceRecord:
        """Read the product's current price and store it in price history.

        Daraz needs saved_html (a freshly saved page). Raises a ScrapeError and
        stores nothing if the read fails: a failed check is never a price.
        """
        if self._history is None:
            raise RuntimeError("record_check needs a price history repository")
        product = self.get_product(product_id)
        adapter, normalized = self._manager.resolve(product.url)
        observation, source = self._observe(adapter, normalized, saved_html)
        if observation.store_product_id != product.store_product_id:
            raise ValidationError("the saved page is for a different product variant")
        with self._transaction():
            return self._history.add(product.id, observation, self._clock(), source)  # type: ignore[arg-type]

    def price_history(self, product_id: int, limit: int | None = None) -> list[PriceRecord]:
        self.get_product(product_id)
        return self._history.list_for_product(product_id, limit) if self._history else []

    def analyze(self, product_id: int) -> PriceAnalysis:
        """Compare the latest observation with the history and the target."""
        product = self.get_product(product_id)
        history = self._history.list_for_product(product_id) if self._history else []
        return analyze(product, history)

    def _observe(
        self, adapter: BaseScraper, url: str, saved_html: str | None
    ) -> tuple[ProductData, ObservationSource]:
        if saved_html is not None:
            if not adapter.supports_saved_pages:
                raise ValidationError(f"{adapter.store} products can't be read from a saved page")
            observation = adapter.extract_from_html(saved_html, url)
            source = ObservationSource.SAVED_PAGE
        else:
            observation = adapter.extract_product(url)
            source = ObservationSource.FETCHED
        if observation.currency is not None and observation.currency != adapter.currency:
            raise ValidationError(f"expected {adapter.currency} from {adapter.store}, got {observation.currency}")
        return observation, source

    # ----- read -----
    def get_product(self, product_id: int) -> TrackedProduct:
        product = self._repo.get(product_id)
        if product is None:
            raise TrackedProductNotFoundError(f"no tracked product with id {product_id}")
        return product

    def list_products(self, status: ProductStatus | None = None) -> list[TrackedProduct]:
        return self._repo.list(status)

    # ----- update -----
    def update_target_price(self, product_id: int, target_price: Decimal | int | str) -> TrackedProduct:
        return self._change(product_id, target_price=validate_target_price(target_price))

    def update_interval(self, product_id: int, hours: int | str) -> TrackedProduct:
        return self._change(product_id, check_interval_hours=validate_interval_hours(hours))

    def rename(self, product_id: int, name: str) -> TrackedProduct:
        return self._change(product_id, name=validate_name(name))

    def set_compare_group(self, product_id: int, group: str | None) -> TrackedProduct:
        """Put the product in a compare group (same item at other stores); None or blank removes it."""
        return self._change(product_id, compare_group=validate_compare_group(group))

    def pause(self, product_id: int) -> TrackedProduct:
        """Stop checking a product. Pausing a paused product changes nothing."""
        return self._change(product_id, status=ProductStatus.PAUSED)

    def resume(self, product_id: int) -> TrackedProduct:
        """Start checking a paused product again. Resuming an active product changes nothing."""
        return self._change(product_id, status=ProductStatus.ACTIVE)

    # ----- delete -----
    def remove(self, product_id: int) -> None:
        if not self._repo.delete(product_id):
            raise TrackedProductNotFoundError(f"no tracked product with id {product_id}")

    def _change(self, product_id: int, **changes: object) -> TrackedProduct:
        current = self.get_product(product_id)
        if all(getattr(current, key) == value for key, value in changes.items()):
            return current  # nothing changed: keep updated_at as is
        return self._repo.update(replace(current, **changes, updated_at=self._clock()))

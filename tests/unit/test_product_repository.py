from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from price_pulse.core.exceptions import DuplicateProductError, TrackedProductNotFoundError
from price_pulse.core.products import InMemoryProductRepository, ProductStatus, TrackedProduct

NOW = datetime(2026, 12, 23, tzinfo=UTC)


def make(url="https://www.daraz.lk/products/a-i1.html", store_product_id="1", **kw):
    base = dict(
        id=None,
        store="daraz",
        store_product_id=store_product_id,
        url=url,
        name="A",
        target_price=Decimal("100.00"),
        currency="LKR",
        check_interval_hours=6,
        status=ProductStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
    )
    base.update(kw)
    return TrackedProduct(**base)


def test_add_assigns_increasing_ids():
    repo = InMemoryProductRepository()
    a = repo.add(make())
    b = repo.add(make(url="https://www.daraz.lk/products/b-i2.html", store_product_id="2"))
    assert (a.id, b.id) == (1, 2)
    assert repo.get(1) == a


def test_add_rejects_preset_id():
    with pytest.raises(ValueError):
        InMemoryProductRepository().add(make(id=5))


def test_duplicate_url_rejected():
    repo = InMemoryProductRepository()
    repo.add(make())
    with pytest.raises(DuplicateProductError) as exc:
        repo.add(make(store_product_id="999"))
    assert exc.value.existing_id == 1


def test_duplicate_store_product_id_rejected():
    repo = InMemoryProductRepository()
    repo.add(make())
    with pytest.raises(DuplicateProductError):
        repo.add(make(url="https://daraz.lk/products/a-i1.html"))


def test_same_product_id_in_different_stores_is_fine():
    repo = InMemoryProductRepository()
    repo.add(make())
    repo.add(make(store="aliexpress", url="https://www.aliexpress.com/item/1.html", currency="USD"))
    assert len(repo.list()) == 2


def test_lookups_and_status_filter():
    repo = InMemoryProductRepository()
    a = repo.add(make())
    b = repo.add(make(url="https://www.daraz.lk/products/b-i2.html", store_product_id="2", status=ProductStatus.PAUSED))
    assert repo.get_by_url(a.url) == a
    assert repo.get_by_store_id("daraz", "2") == b
    assert repo.list(ProductStatus.ACTIVE) == [a]
    assert repo.list(ProductStatus.PAUSED) == [b]
    assert repo.get(99) is None


def test_update_and_delete():
    repo = InMemoryProductRepository()
    a = repo.add(make())
    repo.update(replace(a, name="New"))
    assert repo.get(a.id).name == "New"
    assert repo.delete(a.id) is True
    assert repo.delete(a.id) is False


def test_update_missing_product_raises():
    with pytest.raises(TrackedProductNotFoundError):
        InMemoryProductRepository().update(make(id=7))

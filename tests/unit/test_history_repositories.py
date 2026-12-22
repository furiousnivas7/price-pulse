from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from price_pulse.core.history import InMemoryPriceHistoryRepository, NotificationStatus, ObservationSource
from price_pulse.core.models import ProductData
from price_pulse.core.products import ProductStatus, TrackedProduct
from price_pulse.database import (
    SqliteNotificationRepository,
    SqlitePriceHistoryRepository,
    SqliteProductRepository,
    connect,
    migrate,
)

T0 = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
URL = "https://www.daraz.lk/products/laptop-i1.html"


def obs(price="250000", available=True):
    return ProductData(
        store="daraz", store_product_id="1", url=URL, title="Laptop",
        price=Decimal(price) if price else None, currency="LKR" if price else None, available=available,
    )


@pytest.fixture
def db():
    database = connect(":memory:")
    migrate(database)
    yield database
    database.close()


@pytest.fixture
def product_id(db):
    product = SqliteProductRepository(db).add(
        TrackedProduct(None, "daraz", "1", URL, "Laptop", Decimal("220000"), "LKR", 6, ProductStatus.ACTIVE, T0, T0)
    )
    return product.id


@pytest.fixture(params=["memory", "sqlite"])
def history(request, db):
    return InMemoryPriceHistoryRepository() if request.param == "memory" else SqlitePriceHistoryRepository(db)


# ---------------------------------------------------------- price history contract
def test_add_and_read_back(history, product_id):
    rec = history.add(product_id, obs("250000"), T0, ObservationSource.SAVED_PAGE)
    assert rec.id is not None
    assert (rec.price, rec.currency, rec.available) == (Decimal("250000.00"), "LKR", True)
    assert rec.source is ObservationSource.SAVED_PAGE
    assert history.list_for_product(product_id) == [rec]


def test_history_is_chronological_and_limit_returns_most_recent(history, product_id):
    prices = ["250000", "245000", "235000", "215000"]  # the PRD example, Dec 20 to 23
    for day, price in enumerate(prices):
        history.add(product_id, obs(price), T0 + timedelta(days=day), ObservationSource.FETCHED)
    assert [r.price for r in history.list_for_product(product_id)] == [Decimal(p) for p in prices]
    assert [r.price for r in history.list_for_product(product_id, limit=2)] == [Decimal("235000"), Decimal("215000")]
    assert history.latest(product_id).price == Decimal("215000")


def test_unpriced_out_of_stock_observation(history, product_id):
    rec = history.add(product_id, obs(None, available=False), T0, ObservationSource.SAVED_PAGE)
    assert rec.price is None and rec.currency is None and rec.available is False


def test_unknown_availability_round_trips(history, product_id):
    rec = history.add(product_id, obs("10", available=None), T0, ObservationSource.FETCHED)
    assert history.latest(product_id).available is None
    assert rec.available is None


def test_empty_history(history, product_id):
    assert history.list_for_product(product_id) == []
    assert history.latest(product_id) is None


def test_sqlite_timestamps_are_utc_and_aware(db, product_id):
    from datetime import timezone

    colombo = timezone(timedelta(hours=5, minutes=30))
    rec = SqlitePriceHistoryRepository(db).add(
        product_id, obs(), datetime(2026, 12, 23, 15, 30, tzinfo=colombo), ObservationSource.FETCHED
    )
    assert rec.checked_at == datetime(2026, 12, 23, 10, 0, tzinfo=UTC)


def test_sqlite_refuses_naive_timestamps(db, product_id):
    with pytest.raises(ValueError):
        SqlitePriceHistoryRepository(db).add(product_id, obs(), datetime(2026, 12, 23), ObservationSource.FETCHED)


# ---------------------------------------------------------- notifications
def test_notification_lifecycle(db, product_id):
    repo = SqliteNotificationRepository(db)
    rec = SqlitePriceHistoryRepository(db).add(product_id, obs("215000"), T0, ObservationSource.FETCHED)
    n = repo.add(product_id, "Price dropped to Rs. 215,000", T0, price_record_id=rec.id)
    assert (n.status, n.attempts, n.sent_at, n.price_record_id) == (NotificationStatus.PENDING, 0, None, rec.id)

    failed = repo.mark_failed(n.id, "ntfy unreachable " + "x" * 1000)
    assert failed.status is NotificationStatus.FAILED
    assert failed.attempts == 1
    assert len(failed.last_error) == 500

    sent = repo.mark_sent(n.id, T0 + timedelta(minutes=5))
    assert sent.status is NotificationStatus.SENT
    assert sent.attempts == 2
    assert sent.last_error is None
    assert sent.sent_at == T0 + timedelta(minutes=5)
    assert repo.list_for_product(product_id) == [sent]


def test_notification_unknown_id(db):
    repo = SqliteNotificationRepository(db)
    assert repo.get(42) is None
    with pytest.raises(LookupError):
        repo.mark_sent(42, T0)

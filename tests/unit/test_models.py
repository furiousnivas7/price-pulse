from decimal import Decimal

import pytest

from price_pulse.core.models import ProductData


def make(**overrides):
    base = dict(
        store="daraz",
        store_product_id="1",
        url="https://www.daraz.lk/products/x-i1.html",
        title="Laptop",
        price=Decimal("250000"),
        currency="LKR",
        available=True,
    )
    base.update(overrides)
    return ProductData(**base)


def test_valid_product():
    p = make()
    assert p.has_price


def test_unpriced_out_of_stock_product_is_allowed():
    p = make(price=None, currency=None, available=False)
    assert not p.has_price


@pytest.mark.parametrize("price", [Decimal("0"), Decimal("-1"), Decimal("NaN"), Decimal("Infinity")])
def test_zero_negative_and_non_finite_prices_rejected(price):
    with pytest.raises(ValueError):
        make(price=price)


def test_float_price_rejected():
    with pytest.raises(TypeError):
        make(price=250000.0)


def test_price_without_currency_rejected():
    with pytest.raises(ValueError):
        make(currency=None)


def test_unsupported_currency_rejected():
    with pytest.raises(ValueError):
        make(currency="EUR")


@pytest.mark.parametrize("field", ["title", "store_product_id"])
def test_required_text_fields(field):
    with pytest.raises(ValueError):
        make(**{field: "  " if field == "title" else ""})


def test_usd_allowed():
    assert make(store="aliexpress", currency="USD", price=Decimal("12.99")).currency == "USD"

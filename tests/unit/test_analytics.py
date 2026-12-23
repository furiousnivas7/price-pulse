"""Phase 09: statistics, trend estimates, observed/calculated/estimate labels, cross-store comparison."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from price_pulse.analytics import FigureKind, compare, group_key, make_offer, product_stats
from price_pulse.analytics.compare import NOTE_CURRENCIES, NOTE_SHIPPING
from price_pulse.analytics.stats import time_weighted_mean, trend, priced_points
from price_pulse.core.exceptions import ValidationError
from price_pulse.core.history import ObservationSource, PriceRecord
from price_pulse.core.products import ProductStatus, TrackedProduct

T0 = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
LKR = "LKR"


def rec(day: float, price: str | None, available: bool | None = True, currency: str = LKR, pid: int = 1) -> PriceRecord:
    return PriceRecord(
        id=None, product_id=pid, price=Decimal(price) if price is not None else None,
        currency=currency if price is not None else None, available=available,
        checked_at=T0 + timedelta(days=day), source=ObservationSource.FETCHED,
    )


PRD = [rec(0, "250000"), rec(1, "245000"), rec(2, "235000"), rec(3, "215000")]


def test_prd_example_statistics():
    s = product_stats(PRD, LKR, Decimal("220000"))
    assert s.observations == 4 and s.unpriced == 0
    assert (s.lowest.price, s.lowest.at) == (Decimal("215000"), T0 + timedelta(days=3))
    assert (s.highest.price, s.highest.at) == (Decimal("250000"), T0)
    assert s.current.price == Decimal("215000")
    assert s.mean == Decimal("236250.00")
    assert s.median == Decimal("240000.00")
    assert s.time_weighted_mean == Decimal("243333.33")  # 250k, 245k, 235k each lasted one day
    assert (s.change_since_first, s.change_since_first_pct) == (Decimal("-35000"), Decimal("-14.00"))
    assert s.below_highest_pct == Decimal("14.00")
    assert s.volatility_pct == Decimal("5.67")  # population stdev / mean (5.6739...)
    assert (s.drops, s.rises) == (3, 0)
    assert (s.largest_drop, s.largest_drop_pct) == (Decimal("20000"), Decimal("-8.51"))
    assert s.largest_drop_at == T0 + timedelta(days=3)


def test_all_numbers_are_decimal_never_float():
    s = product_stats(PRD, LKR, Decimal("200000"))
    for f in s.figures():
        assert not isinstance(f.value, float), f.key


def test_prd_example_trend_is_an_estimate():
    s = product_stats(PRD, LKR, Decimal("200000"))
    t = s.trend
    assert t.direction == "falling"
    assert t.slope_per_day == Decimal("-11500.00")  # least squares over x = 0..3 days
    assert t.days_to_target == Decimal("1.3")  # (215000 - 200000) / 11500
    assert (t.fitted_start, t.fitted_end) == (Decimal("253500.00"), Decimal("219000.00"))  # 236250 + 1.5 x 11500
    kinds = {f.key: f.kind for f in s.figures()}
    assert kinds["trend"] is kinds["trend_slope"] is kinds["days_to_target"] is FigureKind.ESTIMATE


def test_no_days_to_target_when_already_below_it():
    assert product_stats(PRD, LKR, Decimal("220000")).trend.days_to_target is None


def test_days_to_target_beyond_a_year_is_not_given():
    slow = [rec(0, "1000.00"), rec(10, "999.00"), rec(20, "998.00")]
    t = product_stats(slow, LKR, Decimal("100")).trend
    assert t.direction == "flat" and t.days_to_target is None  # 0.2% over 20 days reads as flat
    falling = [rec(0, "1000.00"), rec(10, "980.00"), rec(20, "960.00")]
    t = product_stats(falling, LKR, Decimal("100")).trend
    assert t.direction == "falling" and t.days_to_target is None and "more than a year" in t.note


def test_rising_and_flat_trends():
    assert product_stats([rec(0, "100"), rec(1, "110"), rec(2, "120")], LKR, Decimal("90")).trend.direction == "rising"
    flat = product_stats([rec(0, "100"), rec(1, "100"), rec(2, "100")], LKR, Decimal("90"))
    assert flat.trend.direction == "flat" and flat.trend.slope_per_day == Decimal("0.00")
    assert flat.volatility_pct == Decimal("0.00")


@pytest.mark.parametrize(
    "records",
    [
        [rec(0, "100"), rec(1, "90")],  # only two prices
        [rec(0, "100"), rec(0.1, "90"), rec(0.2, "80")],  # all within one day
    ],
)
def test_no_trend_without_enough_data(records):
    s = product_stats(records, LKR, Decimal("50"))
    assert s.trend is None
    trend_fig = next(f for f in s.figures() if f.key == "trend")
    assert trend_fig.value is None and "3+ prices" in trend_fig.note


def test_trend_uses_only_the_last_30_days():
    old = [rec(0, "500"), rec(1, "500")]
    recent = [rec(60, "100"), rec(61, "100"), rec(62, "100")]
    t = trend(priced_points(old + recent), Decimal("50"))
    assert t.points == 3 and t.direction == "flat"


def test_unpriced_observations_are_never_prices():
    records = [rec(0, "700"), rec(1, "650"), rec(2, None, available=False)]
    s = product_stats(records, LKR, Decimal("600"))
    assert s.observations == 2 and s.unpriced == 1
    assert s.current is None and s.last_known.price == Decimal("650")
    assert s.lowest.price == Decimal("650")  # the out-of-stock reading is not a 0
    current = next(f for f in s.figures() if f.key == "current")
    assert current.value is None and "no price" in current.note
    # the 650 lasted from day 1 to day 2, even though day 2 had no price
    assert time_weighted_mean(records) == Decimal("675.00")


def test_single_observation():
    s = product_stats([rec(0, "700")], LKR, Decimal("600"))
    assert s.mean == Decimal("700.00") and s.median == Decimal("700.00")
    assert s.change_since_first is None and s.volatility_pct is None
    assert s.time_weighted_mean is None and s.trend is None


def test_no_history():
    s = product_stats([], LKR, Decimal("600"))
    assert s.observations == 0 and s.lowest is None and s.mean is None and s.trend is None


def test_lowest_keeps_its_first_occurrence():
    s = product_stats([rec(0, "500"), rec(1, "400"), rec(2, "450"), rec(3, "400")], LKR, Decimal("300"))
    assert s.lowest.at == T0 + timedelta(days=1)
    assert (s.drops, s.rises) == (2, 1)


def test_figure_kinds():
    kinds = {f.key: f.kind for f in product_stats(PRD, LKR, Decimal("200000")).figures()}
    assert kinds["current"] is kinds["lowest"] is kinds["highest"] is FigureKind.OBSERVED
    assert kinds["mean"] is kinds["volatility"] is kinds["change_since_first"] is FigureKind.CALCULATED


# ------------------------------------------------------------ compare


NOW = T0 + timedelta(days=3)


def product(pid: int, store: str = "daraz", currency: str = LKR, interval: int = 6, group: str = "Laptop X") -> TrackedProduct:
    return TrackedProduct(
        id=pid, store=store, store_product_id=str(pid), url=f"https://example/{pid}", name=f"Item {pid}",
        target_price=Decimal("1"), currency=currency, check_interval_hours=interval, status=ProductStatus.ACTIVE,
        created_at=T0, updated_at=T0, compare_group=group,
    )


def latest(pid: int, price: str | None, hours_ago: float = 1, available: bool | None = True, currency: str = LKR):
    return PriceRecord(None, pid, Decimal(price) if price else None, currency if price else None, available,
                       NOW - timedelta(hours=hours_ago), ObservationSource.FETCHED)


def test_cheapest_offer_and_saving():
    offers = [make_offer(product(1), latest(1, "250000"), NOW), make_offer(product(2), latest(2, "228000"), NOW)]
    c = compare("Laptop X", offers)
    assert c.cheapest[LKR].product_id == 2
    assert c.savings[LKR] == Decimal("22000")
    assert [o.product_id for o in c.offers] == [2, 1]
    assert NOTE_SHIPPING in c.notes


def test_unusable_offers_are_listed_with_a_reason_but_never_cheapest():
    offers = [
        make_offer(product(1), latest(1, "200000", available=False), NOW),  # out of stock
        make_offer(product(2), latest(2, "190000", hours_ago=72), NOW),  # stale: 72 h > max(12 h, 24 h)
        make_offer(product(3), None, NOW),  # never priced
        make_offer(product(4), latest(4, None, available=False), NOW),  # no price shown
        make_offer(product(5), latest(5, "235000"), NOW),
    ]
    c = compare("Laptop X", offers)
    assert c.cheapest[LKR].product_id == 5
    reasons = {o.product_id: o.reason for o in c.offers}
    assert reasons[1] == "out of stock"
    assert "may be out of date" in reasons[2]
    assert reasons[3] == "no price recorded yet" and reasons[4] == "no price at the last check"
    assert LKR not in c.savings  # only one usable offer
    assert any("At least two" in n for n in c.notes)


def test_long_interval_products_go_stale_later():
    assert not make_offer(product(1, interval=48), latest(1, "100", hours_ago=72), NOW).stale  # 2 x 48 h
    assert make_offer(product(1, interval=48), latest(1, "100", hours_ago=97), NOW).stale


def test_currencies_are_never_ranked_together():
    offers = [
        make_offer(product(1), latest(1, "60000"), NOW),
        make_offer(product(2, store="aliexpress", currency="USD"), latest(2, "150", currency="USD"), NOW),
        make_offer(product(3, store="aliexpress", currency="USD"), latest(3, "140", currency="USD"), NOW),
    ]
    c = compare("Laptop X", offers)
    assert c.cheapest[LKR].product_id == 1 and c.cheapest["USD"].product_id == 3
    assert c.savings == {"USD": Decimal("10")}
    assert NOTE_CURRENCIES in c.notes


def test_group_key_ignores_case_and_spacing():
    assert group_key("  Gaming   Laptop X ") == group_key("gaming laptop x")


# ------------------------------------------------------------ compare groups on products (SQLite)


@pytest.fixture
def app(tmp_path):
    from price_pulse.app import build_app
    from price_pulse.config import load_settings

    a = build_app(load_settings({}), database_path=tmp_path / "pp.db")
    yield a
    a.close()


def add_daraz(app, item: str, price: str, target: str = "500"):
    from tests.conftest import DARAZ_URL, FIXTURES

    page = (FIXTURES / "daraz_in_stock.html").read_text(encoding="utf-8")
    page = page.replace('"pdt_price": "Rs. 700"', f'"pdt_price": "Rs. {price}"').replace("412496560", item)
    return app.products.add_product(DARAZ_URL.replace("412496560", item), Decimal(target), saved_html=page).product


def test_set_and_clear_compare_group(app):
    p = add_daraz(app, "412496560", "700")
    assert app.products.set_compare_group(p.id, "  Cloth   hangers ").compare_group == "Cloth hangers"
    assert app.products.get_product(p.id).compare_group == "Cloth hangers"  # persisted
    assert app.products.set_compare_group(p.id, "   ").compare_group is None
    with pytest.raises(ValidationError):
        app.products.set_compare_group(p.id, "x" * 81)


def test_comparisons_group_products_ignoring_case(app):
    from price_pulse.dashboard import queries

    a = add_daraz(app, "412496560", "700")
    b = add_daraz(app, "412496561", "650")
    alone = add_daraz(app, "412496562", "600")
    app.products.set_compare_group(a.id, "Cloth Hangers")
    app.products.set_compare_group(b.id, "cloth hangers")
    app.products.set_compare_group(alone.id, "Something else")  # a group of one isn't compared
    [c] = queries.comparisons(app)
    assert c.group == "Cloth Hangers"
    assert c.cheapest[LKR].product_id == b.id and c.savings[LKR] == Decimal("50.00")
    assert queries.compare_groups(app) == ["Cloth Hangers", "Something else"]


def test_product_analytics_from_the_database(app):
    from price_pulse.dashboard import queries

    p = add_daraz(app, "412496560", "700")
    s = queries.product_analytics(app, p.id)
    assert s.observations == 1 and s.current.price == Decimal("700.00")


def test_figure_text_and_notes_read_naturally():
    from price_pulse.analytics import figure_text

    figs = {f.key: f for f in product_stats(PRD, LKR, Decimal("200000")).figures()}
    assert figure_text(figs["lowest"]) == "Rs. 215,000.00"
    assert figure_text(figs["change_since_first"]) == "-14.00%"
    assert figs["change_since_first"].note == "down Rs. 35,000.00"
    assert figure_text(figs["largest_drop"]) == "-8.51%" and figs["largest_drop"].note == "down Rs. 20,000.00"
    assert figure_text(figs["days_to_target"]) == "1.3 days"
    assert figure_text(figs["trend"]) == "falling"
    assert figure_text(product_stats([], LKR, Decimal("1")).figures()[0]) == "-"


def test_cli_stats_group_compare(tmp_path):
    import io

    from price_pulse.cli import run
    from price_pulse.config import load_settings
    from tests.conftest import DARAZ_URL, FIXTURES

    def cli(*argv):
        out, err = io.StringIO(), io.StringIO()
        code = run(["--db", str(tmp_path / "pp.db"), *argv], settings=load_settings({}), out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    for item, price in (("412496560", "700"), ("412496561", "650")):
        page = (FIXTURES / "daraz_in_stock.html").read_text(encoding="utf-8")
        page = page.replace('"pdt_price": "Rs. 700"', f'"pdt_price": "Rs. {price}"').replace("412496560", item)
        html = tmp_path / f"{item}.html"
        html.write_text(page, encoding="utf-8")
        assert cli("add", DARAZ_URL.replace("412496560", item), "--target", "600", "--html", str(html))[0] == 0

    code, out, _ = cli("stats", "1")
    assert code == 0 and "[observed  ] Current price:" in out and "[estimate  ] Trend:" in out
    assert "Nothing to compare" in cli("compare")[1]
    assert "compare group 'Hangers'" in cli("group", "1", "Hangers")[1]
    cli("group", "2", "hangers")
    code, out, _ = cli("compare")
    assert "Rs. 650.00  <- cheapest" in out and "Saving vs the dearest LKR offer: Rs. 50.00" in out
    assert "in no compare group" in cli("group", "2", "--clear")[1]
    assert cli("group", "2")[0] == 1  # neither a name nor --clear


def test_trend_slope_and_days_to_target_wording():
    from price_pulse.analytics import figure_text

    figs = {f.key: f for f in product_stats(PRD, LKR, Decimal("220000")).figures()}
    assert figure_text(figs["trend_slope"]) == "-Rs. 11,500.00 per day"
    assert figs["days_to_target"].value is None and figs["days_to_target"].note == "already at or below the target"
    rising = {f.key: f for f in product_stats([rec(0, "100"), rec(1, "110"), rec(2, "120")], LKR, Decimal("90")).figures()}
    assert rising["days_to_target"].value is None
    assert rising["days_to_target"].note == "the trend is rising, not falling"
    falling = {f.key: f for f in product_stats(PRD, LKR, Decimal("200000")).figures()}
    assert falling["days_to_target"].note == "if the trend simply continued: not a prediction"

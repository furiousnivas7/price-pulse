"""Dashboard data, independent of any UI framework.

Everything here takes an App and returns plain dataclasses of str/int/Decimal/
datetime/bool. Streamlit renders them today; a Flask JSON API for a React UI can
serve the same functions later (D-049). No Streamlit or pandas imports here.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from price_pulse.analytics import Comparison, ProductStats, compare, group_key, make_offer, product_stats
from price_pulse.app import App
from price_pulse.config import Settings
from price_pulse.core.history import NotificationStatus
from price_pulse.core.money import format_money
from price_pulse.core.price_engine import ObservationStatus, PriceAnalysis, PriceDirection
from price_pulse.core.products import ProductStatus, TrackedProduct

SECRET_SETTINGS = {"ntfy_topic", "ntfy_token", "aliexpress_app_key", "aliexpress_app_secret", "aliexpress_tracking_id"}


# ------------------------------------------------------------------ overview


@dataclass(frozen=True)
class PriceChange:
    product_id: int
    name: str
    previous: str
    current: str
    change_percent: Decimal
    direction: str  # "dropped" or "rose"
    checked_at: datetime


@dataclass(frozen=True)
class Overview:
    total_products: int
    active: int
    paused: int
    at_target: int
    checks_ok: int
    checks_failed: int
    checks_ok_24h: int
    checks_failed_24h: int
    alerts_total: int
    alerts_sent: int
    alerts_undelivered: int
    latest_changes: list[PriceChange]


def overview(app: App, now: datetime | None = None, changes_limit: int = 5) -> Overview:
    now = now or datetime.now(UTC)
    products = app.products.list_products()
    analyses = {p.id: app.products.analyze(p.id) for p in products}  # type: ignore[arg-type]

    changes: list[PriceChange] = []
    for p in products:
        a = analyses[p.id]
        if a.direction in (PriceDirection.DROPPED, PriceDirection.ROSE):
            last = app.products.price_history(p.id, limit=1)  # type: ignore[arg-type]
            changes.append(
                PriceChange(
                    product_id=p.id,  # type: ignore[arg-type]
                    name=p.name,
                    previous=format_money(a.previous_price, a.currency),
                    current=format_money(a.current_price, a.currency),
                    change_percent=a.change_percent,  # type: ignore[arg-type]
                    direction=a.direction.value,
                    checked_at=last[-1].checked_at,
                )
            )
    changes.sort(key=lambda c: c.checked_at, reverse=True)

    all_checks = app.schedule.stats()
    day_checks = app.schedule.stats(since=now - timedelta(hours=24))
    alerts = app.notifications.list_recent(limit=100_000)
    return Overview(
        total_products=len(products),
        active=sum(p.status is ProductStatus.ACTIVE for p in products),
        paused=sum(p.status is ProductStatus.PAUSED for p in products),
        at_target=sum(a.target_reached for a in analyses.values()),
        checks_ok=all_checks.ok,
        checks_failed=all_checks.failed,
        checks_ok_24h=day_checks.ok,
        checks_failed_24h=day_checks.failed,
        alerts_total=len(alerts),
        alerts_sent=sum(n.status is NotificationStatus.SENT for n in alerts),
        alerts_undelivered=sum(n.status is not NotificationStatus.SENT for n in alerts),
        latest_changes=changes[:changes_limit],
    )


# ------------------------------------------------------------------ products


@dataclass(frozen=True)
class ProductRow:
    id: int
    name: str
    store: str
    url: str
    status: str
    current_price: str
    target_price: str
    target_reached: bool
    state: str  # human summary: "Rs. 50.00 above target", "out of stock", ...
    interval_hours: int
    last_check: str  # "ok", "failed (2x)", "never"
    last_error: str | None
    last_checked_at: datetime | None
    next_check_at: datetime | None
    automatic: bool  # False: needs a saved page (Daraz)


def _state(a: PriceAnalysis) -> str:
    if a.status is ObservationStatus.NO_DATA:
        return "no price yet"
    if a.status is ObservationStatus.OUT_OF_STOCK:
        return "out of stock"
    if a.target_reached:
        return "target reached"
    if a.gap_to_target is not None:
        return f"{format_money(a.gap_to_target, a.currency)} above target"
    return "no price shown"


def product_row(app: App, p: TrackedProduct) -> ProductRow:
    a = app.products.analyze(p.id)  # type: ignore[arg-type]
    s = app.schedule.get(p.id)  # type: ignore[arg-type]
    adapter, _ = app.manager.resolve(p.url)
    if s is None:
        last = "never"
    elif s.last_status is not None and s.last_status.value == "failed":
        last = f"failed ({s.consecutive_failures}x)"
    else:
        last = "ok"
    return ProductRow(
        id=p.id,  # type: ignore[arg-type]
        name=p.name,
        store=p.store,
        url=p.url,
        status=p.status.value,
        current_price=format_money(a.current_price, a.currency) if a.current_price is not None else "n/a",
        target_price=format_money(p.target_price, p.currency),
        target_reached=a.target_reached,
        state=_state(a),
        interval_hours=p.check_interval_hours,
        last_check=last,
        last_error=s.last_error if s else None,
        last_checked_at=s.last_checked_at if s else None,
        next_check_at=s.next_check_at if s else None,
        automatic=adapter.can_fetch_live,
    )


def product_rows(app: App, status: ProductStatus | None = None) -> list[ProductRow]:
    return [product_row(app, p) for p in app.products.list_products(status)]


# ------------------------------------------------------------------ price history


@dataclass(frozen=True)
class PricePoint:
    checked_at: datetime
    price: Decimal | None  # None: out of stock with no price (never 0)
    available: bool | None
    source: str


@dataclass(frozen=True)
class PriceHistory:
    product_id: int
    name: str
    currency: str
    target_price: Decimal
    points: list[PricePoint]
    lowest: Decimal | None
    highest: Decimal | None
    average: Decimal | None  # mean of the priced observations, rounded to cents

    @property
    def priced_points(self) -> list[PricePoint]:
        return [pt for pt in self.points if pt.price is not None]


def price_history(app: App, product_id: int) -> PriceHistory:
    p = app.products.get_product(product_id)
    records = app.products.price_history(product_id)
    points = [
        PricePoint(checked_at=r.checked_at, price=r.price, available=r.available, source=r.source.value)
        for r in records
    ]
    stats = product_stats(records, p.currency, p.target_price)
    return PriceHistory(
        product_id=product_id,
        name=p.name,
        currency=p.currency,
        target_price=p.target_price,
        points=points,
        lowest=stats.lowest.price if stats.lowest else None,
        highest=stats.highest.price if stats.highest else None,
        average=stats.mean,
    )


# ------------------------------------------------------------------ analytics


def product_analytics(app: App, product_id: int) -> ProductStats:
    p = app.products.get_product(product_id)
    return product_stats(app.products.price_history(product_id), p.currency, p.target_price)


def comparisons(app: App, now: datetime | None = None) -> list[Comparison]:
    """One comparison per compare group with at least two products."""
    now = now or datetime.now(UTC)
    groups: dict[str, list[TrackedProduct]] = {}
    for p in app.products.list_products():
        if p.compare_group:
            groups.setdefault(group_key(p.compare_group), []).append(p)
    result = []
    for members in groups.values():
        if len(members) < 2:
            continue
        offers = []
        for p in members:
            latest = app.products.price_history(p.id, limit=1)  # type: ignore[arg-type]
            offers.append(make_offer(p, latest[-1] if latest else None, now))
        result.append(compare(members[0].compare_group, offers))  # type: ignore[arg-type]
    return sorted(result, key=lambda c: group_key(c.group))


def compare_groups(app: App) -> list[str]:
    """Existing group names (as first written), for picking one in the UI."""
    seen: dict[str, str] = {}
    for p in app.products.list_products():
        if p.compare_group:
            seen.setdefault(group_key(p.compare_group), p.compare_group)
    return sorted(seen.values(), key=group_key)


# ------------------------------------------------------------------ alerts


@dataclass(frozen=True)
class AlertRow:
    id: int
    product_id: int
    product_name: str
    created_at: datetime
    status: str
    attempts: int
    title: str  # first line of the message
    last_error: str | None
    sent_at: datetime | None


def alert_rows(app: App, product_id: int | None = None, limit: int = 100) -> list[AlertRow]:
    names = {p.id: p.name for p in app.products.list_products()}
    if product_id is not None:
        app.products.get_product(product_id)  # unknown id -> error
        records = app.notifications.list_for_product(product_id)[-limit:]
    else:
        records = app.notifications.list_recent(limit=limit)
    return [
        AlertRow(
            id=n.id,
            product_id=n.product_id,
            product_name=names.get(n.product_id, f"#{n.product_id}"),
            created_at=n.created_at,
            status=n.status.value,
            attempts=n.attempts,
            title=n.message.splitlines()[0] if n.message else "",
            last_error=n.last_error,
            sent_at=n.sent_at,
        )
        for n in reversed(records)  # newest first
    ]


# ------------------------------------------------------------------ settings


@dataclass(frozen=True)
class SettingRow:
    name: str  # env var name
    value: str


def settings_rows(settings: Settings) -> list[SettingRow]:
    """All settings as env var name + value. Secrets show only whether they are set."""
    rows = []
    for f in fields(settings):
        value = getattr(settings, f.name)
        if f.name in SECRET_SETTINGS:
            shown = "set (hidden)" if value else "not set"
        elif isinstance(value, tuple):
            shown = ", ".join(value)
        elif value is None:
            shown = "default"
        else:
            shown = str(value)
        rows.append(SettingRow(name=f.name.upper(), value=shown))
    return rows

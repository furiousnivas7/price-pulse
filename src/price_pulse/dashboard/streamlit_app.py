"""Price Pulse dashboard (Streamlit). Start with: price-pulse dashboard

A thin UI: data comes from dashboard/queries.py and actions go through the same
ProductService / Monitor / NotificationService the CLI uses, so the rules
(validation, no fake prices, alert idempotency) are identical.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import streamlit as st

from price_pulse.app import App, build_app
from price_pulse.config import ConfigError, Settings, load_settings
from price_pulse.core.exceptions import PricePulseError
from price_pulse.core.money import format_money
from price_pulse.core.products import ProductStatus
from price_pulse.dashboard import queries
from price_pulse.database import SchemaVersionError

PAGES = ["Overview", "Add product", "My products", "Price history", "Analytics", "Alerts", "Settings"]
KIND_BADGE = {"observed": "Observed", "calculated": "Calculated", "estimate": "Estimate"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
SAVE_PAGE_HELP = "In your browser open the product page, then File > Save Page As > 'Web Page, HTML Only'."


_MD_SPECIAL = set("\\`*_{}[]()#+-.!|<>~$:")


def md(text: object) -> str:
    """Escape text from stores, users or errors before it goes into a widget that renders Markdown.

    Product names come from store pages: unescaped, a title like ![x](https://tracker/p.png)
    would make the browser load an outside image (D-062).
    """
    return "".join("\\" + ch if ch in _MD_SPECIAL else ch for ch in str(text))


def when(value: datetime | None) -> str:
    return value.astimezone().strftime("%Y-%m-%d %H:%M") if value else "-"


FLASH_KEY = "_flash"


def attempt(action: Callable[[], object], success: str) -> bool:
    """Run an action. On success redraw the page so it shows the new state, with the message on top.

    Without the rerun, the page would still show what it drew before the click
    (e.g. a "Pause" button for a product that is now paused).
    """
    try:
        action()
    except PricePulseError as exc:
        st.error(f"{type(exc).__name__}: {md(exc)}")
        return False
    st.session_state[FLASH_KEY] = success
    st.rerun()
    return True  # not reached: st.rerun() stops this run


def show_flash() -> None:
    message = st.session_state.pop(FLASH_KEY, None)
    if message:
        st.success(message)


def read_upload(upload) -> str | None:  # type: ignore[no-untyped-def]
    if upload is None:
        return None
    data = upload.getvalue()
    if len(data) > MAX_UPLOAD_BYTES:
        raise PricePulseError("the saved page is larger than 5 MB")
    return data.decode("utf-8", errors="replace")


def product_picker(app: App, label: str, key: str) -> int | None:
    products = app.products.list_products()
    if not products:
        st.info("No tracked products yet. Add one on the 'Add product' page.")
        return None
    labels = {p.id: f"[{p.id}] {p.name[:70]} ({p.store})" for p in products}
    return st.selectbox(label, list(labels), format_func=labels.get, key=key)


# ------------------------------------------------------------------ pages


def page_overview(app: App, settings: Settings) -> None:
    o = queries.overview(app)
    st.header("Overview")
    c = st.columns(4)
    c[0].metric("Tracked products", o.total_products, help=f"{o.active} active, {o.paused} paused")
    c[1].metric("At target price", o.at_target)
    c[2].metric("Checks (24 h)", f"{o.checks_ok_24h} ok / {o.checks_failed_24h} failed")
    c[3].metric("Alerts sent", o.alerts_sent, help=f"{o.alerts_undelivered} not delivered yet")
    st.caption(f"All time: {o.checks_ok} successful and {o.checks_failed} failed checks, {o.alerts_total} alerts.")

    st.subheader("Latest price changes")
    if not o.latest_changes:
        st.write("No price changes recorded yet.")
    else:
        st.dataframe(
            [
                {
                    "Product": c.name,
                    "Was": c.previous,
                    "Now": c.current,
                    "Change": f"{'+' if c.change_percent > 0 else ''}{c.change_percent}%",
                    "When": when(c.checked_at),
                }
                for c in o.latest_changes
            ],
            hide_index=True,
        )
    if not app.manager.live_stores:
        st.info("No store is checked automatically yet: AliExpress needs API keys. Daraz uses saved pages.")


def page_add(app: App, settings: Settings) -> None:
    st.header("Add a product")
    with st.form("add_product", clear_on_submit=False):
        url = st.text_input("Product URL", placeholder="https://www.daraz.lk/products/...-i123-s456.html")
        target = st.text_input("Target price", placeholder="220000", help="In the store's currency (Daraz: LKR, AliExpress: USD).")
        interval = st.number_input("Check every (hours)", min_value=1, max_value=168, value=6, step=1)
        name = st.text_input("Name (optional)", help="Defaults to the title on the product page.")
        upload = st.file_uploader("Saved product page (needed for Daraz)", type=["html", "htm"], help=SAVE_PAGE_HELP)
        submitted = st.form_submit_button("Add product")
    if not submitted:
        return
    try:
        result = app.products.add_product(
            url.strip(),
            target.strip(),
            check_interval_hours=int(interval),
            name=name.strip() or None,
            saved_html=read_upload(upload),
        )
        app.monitor.record_added(result.product.id)  # type: ignore[arg-type]
    except PricePulseError as exc:
        st.error(f"{type(exc).__name__}: {md(exc)}")
        return
    p, obs = result.product, result.observation
    st.success(f"Tracking product {p.id}: {md(p.name)}")
    st.write(f"Current price: **{format_money(obs.price, obs.currency)}** · Target: **{format_money(p.target_price, p.currency)}**")
    if result.target_already_met:
        st.info("The current price already meets your target.")


def page_products(app: App, settings: Settings) -> None:
    st.header("My products")
    status = st.radio("Show", ["all", "active", "paused"], horizontal=True)
    rows = queries.product_rows(app, None if status == "all" else ProductStatus(status))
    if not rows:
        st.info("No products to show.")
        return
    st.dataframe(
        [
            {
                "ID": r.id,
                "Name": r.name[:40],
                "Store": r.store,
                "Status": r.status,
                "Price": r.current_price,
                "Target": r.target_price,
                "State": r.state,
                "Every": f"{r.interval_hours}h",
                "Last check": r.last_check,
                "Next check": when(r.next_check_at) + ("" if r.automatic else " (manual)"),
            }
            for r in rows
        ],
        hide_index=True,
    )
    for r in rows:
        if r.last_error:
            st.warning(f"\\[{r.id}\\] {md(r.name[:40])}: last check failed at {md(when(r.last_checked_at))}: "
                       f"{md(r.last_error)}")

    st.subheader("Manage a product")
    pid = product_picker(app, "Product", key="manage_pick")
    if pid is None:
        return
    product = app.products.get_product(pid)
    row = queries.product_row(app, product)
    st.link_button("Open the product page", row.url)

    with st.form("update_product"):
        target = st.text_input("Target price", value=str(product.target_price))
        interval = st.number_input("Check every (hours)", min_value=1, max_value=168, value=row.interval_hours, step=1)
        name = st.text_input("Name", value=row.name)
        group = st.text_input(
            "Compare group", value=product.compare_group or "",
            help="Give the same group name to this item at other stores to compare them on 'Analytics'. "
                 f"Existing groups: {', '.join(queries.compare_groups(app)) or 'none yet'}. Leave blank for none.",
        )
        if st.form_submit_button("Save changes"):
            def save() -> None:
                with app.db.transaction():
                    app.products.update_target_price(pid, target.strip())
                    app.products.update_interval(pid, int(interval))
                    app.products.rename(pid, name.strip())
                    app.products.set_compare_group(pid, group)

            attempt(save, "Saved.")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Check now**")
        if row.automatic:
            if st.button("Check price now"):
                attempt(lambda: app.monitor.check(pid), "Checked. See 'Price history'.")
        else:
            upload = st.file_uploader("Today's saved page", type=["html", "htm"], key="check_upload", help=SAVE_PAGE_HELP)
            if st.button("Record price from saved page", disabled=upload is None):
                attempt(lambda: app.monitor.check(pid, saved_html=read_upload(upload)), "Price recorded.")
    with c2:
        st.markdown("**Tracking**")
        if row.status == ProductStatus.ACTIVE.value:
            if st.button("Pause tracking"):
                attempt(lambda: app.products.pause(pid), "Paused.")
        elif st.button("Resume tracking"):
            attempt(lambda: app.products.resume(pid), "Resumed.")
        sure = st.checkbox("Yes, delete this product and its whole price history")
        if st.button("Remove product", disabled=not sure, type="primary"):
            attempt(lambda: app.products.remove(pid), "Removed.")


def page_history(app: App, settings: Settings) -> None:
    st.header("Price history")
    pid = product_picker(app, "Product", key="history_pick")
    if pid is None:
        return
    h = queries.price_history(app, pid)
    money = lambda v: format_money(v, h.currency) if v is not None else "-"  # noqa: E731
    c = st.columns(4)
    c[0].metric("Lowest", money(h.lowest))
    c[1].metric("Highest", money(h.highest))
    c[2].metric("Average", money(h.average))
    c[3].metric("Target", money(h.target_price))

    priced = h.priced_points
    if len(priced) >= 2:
        st.vega_lite_chart(spec=price_chart_spec(h), width="stretch")
    else:
        st.caption("The chart appears after two priced observations.")

    st.dataframe(
        [
            {
                "When": when(pt.checked_at),
                "Price": money(pt.price) if pt.price is not None else "no price",
                "Available": {True: "yes", False: "no", None: "unknown"}[pt.available],
                "Source": pt.source,
            }
            for pt in reversed(h.points)
        ],
        hide_index=True,
    )
    st.caption("Every row is a real observation. Failed checks are never shown as prices.")


def page_analytics(app: App, settings: Settings) -> None:
    from price_pulse.analytics import FigureKind, figure_text

    st.header("Analytics")
    st.caption(
        "Observed: a price that was actually seen. Calculated: exact maths on those prices. "
        "Estimate: a line fitted to the prices, not a fact or a prediction."
    )
    pid = product_picker(app, "Product", key="analytics_pick")
    if pid is not None:
        s = queries.product_analytics(app, pid)
        if not s.observations:
            st.info("No prices recorded yet.")
        else:
            st.write(f"{s.observations} priced observation(s) from {when(s.first_at)} to {when(s.last_at)}"
                     + (f", plus {s.unpriced} without a price." if s.unpriced else "."))
            figures = s.figures()
            for kind in FigureKind:
                group = [f for f in figures if f.kind is kind]
                st.subheader(KIND_BADGE[kind.value])
                cols = st.columns(4)
                for i, f in enumerate(group):
                    seen = f"Seen {when(f.at)}. " if f.at and kind is FigureKind.OBSERVED else ""
                    cols[i % 4].metric(f.label, figure_text(f), help=(seen + f.note) or None)
            h = queries.price_history(app, pid)
            if len(h.priced_points) >= 2:
                st.vega_lite_chart(spec=price_chart_spec(h, s.trend), width="stretch")
                if s.trend:
                    st.caption("The dotted orange line is the fitted trend (an estimate).")

    st.subheader("Compare stores")
    results = queries.comparisons(app)
    if not results:
        st.info("Nothing to compare yet. On 'My products', give the same 'Compare group' to the same item at "
                "two or more stores.")
    for c in results:
        st.markdown(f"**{md(c.group)}**")
        st.table([
            {
                "Store": o.store,
                "Product": md(o.name[:50]),
                "Price": format_money(o.price, o.currency) if o.price is not None else "n/a",
                "Checked": when(o.observed_at),
                "": "cheapest" if c.cheapest.get(o.currency) is o else md(o.reason),
            }
            for o in c.offers
        ])
        for currency, saving in c.savings.items():
            st.write(f"Cheapest saves **{format_money(saving, currency)}** against the dearest {currency} offer.")
        for note in c.notes:
            st.caption(note)


def price_chart_spec(h: queries.PriceHistory, trend=None) -> dict:  # type: ignore[no-untyped-def]
    """Price line with the target as a dashed rule. The y axis fits the prices instead of starting at 0.

    With a trend (analytics), its fitted line is drawn dotted and labelled as an estimate."""
    # Floats are for drawing the chart only; stored and compared prices stay Decimal (D-050).
    values = [{"time": pt.checked_at.isoformat(), "price": float(pt.price)} for pt in h.priced_points]  # type: ignore[arg-type]
    target = float(h.target_price)
    y = {"field": "price", "type": "quantitative", "title": f"Price ({h.currency})", "scale": {"zero": False}}
    spec = {
        "height": 320,
        "layer": [
            {
                "data": {"values": values},
                "mark": {"type": "line", "point": True, "tooltip": True},
                "encoding": {"x": {"field": "time", "type": "temporal", "title": None}, "y": y},
            },
            {
                "data": {"values": [{"target": target, "label": f"target {format_money(h.target_price, h.currency)}"}]},
                "layer": [
                    {"mark": {"type": "rule", "strokeDash": [6, 4], "color": "#d33"},
                     "encoding": {"y": {"field": "target", "type": "quantitative"}}},
                    {"mark": {"type": "text", "align": "left", "dx": 4, "dy": -6, "color": "#d33"},
                     "encoding": {"y": {"field": "target", "type": "quantitative"}, "x": {"value": 0},
                                  "text": {"field": "label"}}},
                ],
            },
        ],
    }
    if trend is not None:
        spec["layer"].append({
            "data": {"values": [
                {"time": trend.start_at.isoformat(), "price": float(trend.fitted_start)},
                {"time": trend.end_at.isoformat(), "price": float(trend.fitted_end)},
            ]},
            "mark": {"type": "line", "strokeDash": [2, 3], "color": "#e8890c", "strokeWidth": 2},
            "encoding": {"x": {"field": "time", "type": "temporal"}, "y": {"field": "price", "type": "quantitative"}},
        })
    return spec


def page_alerts(app: App, settings: Settings) -> None:
    st.header("Alerts")
    if not app.notifier.configured:
        st.warning("Notifications are off: set NTFY_SERVER and NTFY_TOPIC, then restart the dashboard.")
    rows = queries.alert_rows(app)
    if not rows:
        st.write("No alerts yet.")
    else:
        st.dataframe(
            [
                {
                    "When": when(r.created_at),
                    "Product": r.product_name,
                    "Alert": r.title,
                    "Status": r.status,
                    "Attempts": r.attempts,
                    "Error": r.last_error or "",
                }
                for r in rows
            ],
            hide_index=True,
        )
    c1, c2 = st.columns(2)
    if c1.button("Retry undelivered alerts", disabled=not app.notifier.configured):
        attempt(lambda: app.notifier.retry_undelivered(), "Retried undelivered alerts.")
    if c2.button("Send a test notification", disabled=not app.notifier.configured):
        attempt(lambda: app.notifier.send_test(), "Test notification sent.")


def page_settings(app: App, settings: Settings) -> None:
    st.header("Settings")
    st.write(
        "Settings come from environment variables (see docs/ENV.template.md). "
        "Change them, then restart the dashboard and `price-pulse run`. "
        "Per-product target and interval are on 'My products'."
    )
    c = st.columns(3)
    c[0].metric("Notifications", "on" if settings.notifications_configured else "off")
    c[1].metric("AliExpress API", "configured" if settings.aliexpress_configured else "no keys")
    c[2].metric("Scheduler tick", f"{settings.scheduler_tick_minutes} min")
    st.table([{"Variable": md(r.name), "Value": md(r.value)} for r in queries.settings_rows(settings)])


RENDERERS = {
    "Overview": page_overview,
    "Add product": page_add,
    "My products": page_products,
    "Price history": page_history,
    "Analytics": page_analytics,
    "Alerts": page_alerts,
    "Settings": page_settings,
}


def main() -> None:
    st.set_page_config(page_title="Price Pulse", layout="wide")
    st.sidebar.title("Price Pulse")
    linked = st.query_params.get("page")  # deep link, e.g. ?page=Alerts
    start = PAGES.index(linked) if linked in PAGES else 0
    page = st.sidebar.radio("Go to", PAGES, index=start, key="page")
    try:
        settings = load_settings()
        app = build_app(settings)
    except (ConfigError, SchemaVersionError, PricePulseError) as exc:
        st.error(f"Configuration error: {md(exc)}")
        return
    try:
        show_flash()
        RENDERERS[page](app, settings)
    finally:
        app.close()  # one connection per rerun: Streamlit runs each session in its own thread


if __name__ == "__main__":  # streamlit runs the script as __main__; importing it (tests, tools) doesn't
    main()

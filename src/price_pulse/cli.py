"""Command-line interface: manage tracked products and record price checks.

    price-pulse                      show status
    price-pulse add URL --target 220000 [--interval 6] [--name NAME] [--html saved.html]
    price-pulse list [--status active|paused]
    price-pulse show ID [--history 10]
    price-pulse update ID [--target X] [--interval H] [--name NAME]
    price-pulse pause ID | resume ID
    price-pulse remove ID [--yes]
    price-pulse check ID [--html saved.html]
    price-pulse alerts [ID]          alert history
    price-pulse notify-test          send a test notification
    price-pulse retry-alerts         re-send alerts that failed to deliver
    price-pulse due                  what is due for a check (and what needs a saved page)
    price-pulse run [--once]         check due products on a schedule (Ctrl+C to stop)
    price-pulse dashboard            open the web dashboard on http://localhost:8501
    price-pulse stats ID             statistics and trend for one product
    price-pulse group ID NAME        mark products as the same item (--clear to remove)
    price-pulse compare              compare the same item across stores
    price-pulse backup [--list]      snapshot the database (verified) and keep the newest N
    price-pulse restore FILE         put a backup back (the current database is saved first)
    price-pulse health [--scheduler] exit 0 if healthy (used by Docker)
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from price_pulse.app import App, build_app
from price_pulse.config import ConfigError, Settings, load_settings
from price_pulse.core.exceptions import PricePulseError
from price_pulse.core.history import NotificationRecord, NotificationStatus, PriceRecord
from price_pulse.core.money import format_money
from price_pulse.core.price_engine import ObservationStatus, PriceAnalysis, PriceDirection
from price_pulse.core.products import ProductStatus, TrackedProduct
from price_pulse.core.schedule import CheckStatus, ScheduleState
from price_pulse.database import SchemaVersionError

MAX_HTML_BYTES = 10 * 1024 * 1024


def _read_html(path: str | None) -> str | None:
    if path is None:
        return None
    file = Path(path).expanduser()
    if not file.is_file():
        raise PricePulseError(f"saved page not found: {file}")
    if file.stat().st_size > MAX_HTML_BYTES:
        raise PricePulseError("saved page is larger than 10 MB; save it as 'Webpage, HTML Only'")
    return file.read_text(encoding="utf-8", errors="replace")


def _availability(value: bool | None) -> str:
    return {True: "in stock", False: "out of stock", None: "unknown"}[value]


def _product_line(p: TrackedProduct) -> str:
    return (
        f"[{p.id}] {p.name[:60]}\n"
        f"     {p.store} · target {format_money(p.target_price, p.currency)} · every {p.check_interval_hours}h"
        f" · {p.status.value}"
    )


def _analysis_lines(a: PriceAnalysis) -> list[str]:
    money = lambda v: format_money(v, a.currency)  # noqa: E731
    if a.status is ObservationStatus.NO_DATA:
        return ["  No price recorded yet."]

    lines = [f"  Current price:  {money(a.current_price)}"]
    if a.status is ObservationStatus.OUT_OF_STOCK:
        lines[0] += "  (out of stock)"
    elif a.status is ObservationStatus.NO_PRICE:
        lines[0] += "  (no price shown)"

    if a.direction is PriceDirection.DROPPED:
        lines.append(f"  Previous price: {money(a.previous_price)}  (down {money(-a.change)}, {a.change_percent}%)")  # type: ignore[operator]
    elif a.direction is PriceDirection.ROSE:
        lines.append(f"  Previous price: {money(a.previous_price)}  (up {money(a.change)}, +{a.change_percent}%)")
    elif a.direction is PriceDirection.UNCHANGED:
        lines.append(f"  Previous price: {money(a.previous_price)}  (no change)")
    elif a.direction is PriceDirection.FIRST:
        lines.append("  Previous price: none yet (first observation)")
    elif a.previous_price is not None:
        lines.append(f"  Last known:     {money(a.previous_price)}")

    if a.observations:
        low = money(a.lowest_price) + ("  (new low!)" if a.is_new_low else "")
        lines.append(f"  Lowest seen:    {low}")
        lines.append(f"  Highest seen:   {money(a.highest_price)}  over {a.observations} observations")

    lines.append(f"  Target price:   {money(a.target_price)}")
    if a.target_reached:
        lines.append("  Target reached: YES")
    elif a.status is ObservationStatus.OUT_OF_STOCK:
        lines.append("  Target reached: no (item is out of stock)")
    elif a.gap_to_target is not None:
        lines.append(f"  Target reached: no ({money(a.gap_to_target)} above target)")
    else:
        lines.append("  Target reached: no (no current price)")
    return lines


def _alert_line(n: NotificationRecord) -> str:
    when = n.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
    detail = f"  last error: {n.last_error}" if n.status is not NotificationStatus.SENT and n.last_error else ""
    return f"  #{n.id}  {when}  product {n.product_id}  {n.status.value} (attempts: {n.attempts}){detail}"


def _when(value) -> str:  # type: ignore[no-untyped-def]
    return value.astimezone().strftime("%Y-%m-%d %H:%M")


def _schedule_line(state: ScheduleState | None, live: bool) -> str:
    if state is None:
        return "  Checks:         never checked" + ("" if live else " (manual: save the page, then 'check --html')")
    last = f"last {state.last_status.value if state.last_status else '?'} at {_when(state.last_checked_at)}"
    if state.last_status is CheckStatus.FAILED:
        last += f" ({state.consecutive_failures} failure(s) in a row: {state.last_error})"
    due = f"next due {_when(state.next_check_at)}" + ("" if live else " (manual)")
    return f"  Checks:         {last}; {due}"


def _record_line(r: PriceRecord) -> str:
    when = r.checked_at.astimezone().strftime("%Y-%m-%d %H:%M")  # stored in UTC, shown in local time
    return f"  {when}  {format_money(r.price, r.currency):>20}  {_availability(r.available)}  ({r.source.value})"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="price-pulse", description="Multi-store price tracker")
    parser.add_argument("--db", help="database file (default: DATABASE_PATH or data/price_pulse.db)")
    sub = parser.add_subparsers(dest="command")

    add = sub.add_parser("add", help="start tracking a product")
    add.add_argument("url")
    add.add_argument("--target", required=True, help="target price, e.g. 220000 or 12.99")
    add.add_argument("--interval", default="6", help="check every N hours (1-168, default 6)")
    add.add_argument("--name", help="display name (default: product title)")
    add.add_argument("--html", help="saved product page (required for Daraz)")

    lst = sub.add_parser("list", help="list tracked products")
    lst.add_argument("--status", choices=[s.value for s in ProductStatus])

    show = sub.add_parser("show", help="show one product and its recent prices")
    show.add_argument("id", type=int)
    show.add_argument("--history", type=int, default=10, help="how many recent prices to show")

    stats = sub.add_parser("stats", help="statistics and trend for one product")
    stats.add_argument("id", type=int)

    grp = sub.add_parser("group", help="put a product in a compare group (the same item at other stores)")
    grp.add_argument("id", type=int)
    grp.add_argument("name", nargs="?", help="group name, e.g. 'Lenovo LOQ 15 16GB'")
    grp.add_argument("--clear", action="store_true", help="take the product out of its group")

    sub.add_parser("compare", help="compare the same item across stores")

    upd = sub.add_parser("update", help="change target, interval or name")
    upd.add_argument("id", type=int)
    upd.add_argument("--target")
    upd.add_argument("--interval")
    upd.add_argument("--name")

    for name, help_text in (("pause", "stop checking a product"), ("resume", "start checking again")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("id", type=int)

    rm = sub.add_parser("remove", help="stop tracking and delete a product's history")
    rm.add_argument("id", type=int)
    rm.add_argument("--yes", action="store_true", help="don't ask for confirmation")

    chk = sub.add_parser("check", help="record the current price now (and alert if the target is reached)")
    chk.add_argument("id", type=int)
    chk.add_argument("--html", help="freshly saved product page (required for Daraz)")

    alerts = sub.add_parser("alerts", help="show alert history")
    alerts.add_argument("id", type=int, nargs="?", help="only this product")
    alerts.add_argument("--limit", type=int, default=20)

    sub.add_parser("notify-test", help="send a test notification to your ntfy topic")
    sub.add_parser("retry-alerts", help="re-send alerts that failed to deliver")
    sub.add_parser("due", help="list products due for a check")

    run_p = sub.add_parser("run", help="check due products on a schedule until stopped")
    run_p.add_argument("--once", action="store_true", help="run one round of checks and exit (for cron or testing)")

    dash = sub.add_parser("dashboard", help="open the web dashboard (needs: pip install -e '.[dashboard]')")
    dash.add_argument("--port", type=int, default=8501)
    dash.add_argument(
        "--address", default="127.0.0.1",
        help="interface to listen on (default 127.0.0.1; Docker uses 0.0.0.0 and publishes to localhost only)",
    )

    bk = sub.add_parser("backup", help="snapshot the database into the backup folder")
    bk.add_argument("--dir", help="backup folder (default: BACKUP_DIR or <database folder>/backups)")
    bk.add_argument("--keep", type=int, help="how many backups to keep (default: BACKUP_KEEP or 7)")
    bk.add_argument("--list", action="store_true", help="list backups instead of making one")

    rs = sub.add_parser("restore", help="replace the database with a backup (stop the scheduler first)")
    rs.add_argument("file")
    rs.add_argument("--yes", action="store_true", help="don't ask for confirmation")

    hl = sub.add_parser("health", help="check the database (and with --scheduler, the heartbeat); exit 1 if unhealthy")
    hl.add_argument("--scheduler", action="store_true", help="also require a recent scheduler heartbeat")
    return parser


def _maintenance_command(
    args: argparse.Namespace, settings: Settings, out: TextIO, err: TextIO, confirm: Callable[[str], str]
) -> int:
    """backup / restore / health: these work on the file and must not create or migrate it first."""
    from price_pulse.database import backup as backups

    db_path = Path(args.db) if args.db else settings.database_path
    if args.command == "health":
        from price_pulse.scheduler.health import check_health

        problems = check_health(db_path, tick_minutes=settings.scheduler_tick_minutes, scheduler=args.scheduler)
        for problem in problems:
            print(f"unhealthy: {problem}", file=err)
        if not problems:
            print("healthy", file=out)
        return 1 if problems else 0

    folder = Path(args.dir) if getattr(args, "dir", None) else settings.backup_dir or backups.default_backup_dir(db_path)
    try:
        if args.command == "backup" and args.list:
            found = backups.list_backups(folder)
            for path in found:
                print(f"{path}  ({path.stat().st_size:,} bytes)", file=out)
            print(f"{len(found)} backup(s) in {folder}", file=out)
            return 0
        if args.command == "backup":
            keep = args.keep if args.keep is not None else (settings.backup_keep or 7)
            info = backups.backup(db_path, folder, keep=keep)
            print(f"Backup saved: {info.path} ({info.products} product(s), {info.prices} price(s), verified)", file=out)
            if info.pruned:
                print(f"Removed {len(info.pruned)} old backup(s); keeping the newest {keep}.", file=out)
            return 0

        from price_pulse.database import connect, migrate
        from price_pulse.scheduler import AlreadyRunningError, single_instance_lock

        products, prices = backups.verify(args.file)
        print(f"Backup {args.file}: {products} product(s), {prices} price(s), intact.", file=out)
        if not args.yes and confirm(f"Replace {db_path} with it? [y/N] ").strip().lower() not in {"y", "yes"}:
            print("Cancelled.", file=out)
            return 1
        try:
            with single_instance_lock(db_path):  # no scheduler may write during a restore
                safety = backups.restore(args.file, db_path)
                db = connect(db_path)
                try:
                    version = migrate(db)  # an older backup is brought up to the current schema
                finally:
                    db.close()
        except AlreadyRunningError:
            print("Error: the scheduler is running. Stop it first (docker compose stop app).", file=err)
            return 1
        print(f"Restored (schema v{version}). The previous database was saved as {safety}.", file=out)
        return 0
    except PricePulseError as exc:
        print(f"Error: {exc}", file=err)
        return 1


def _cmd_add(app: App, args: argparse.Namespace, out: TextIO) -> int:
    result = app.products.add_product(
        args.url, args.target, check_interval_hours=args.interval, name=args.name, saved_html=_read_html(args.html)
    )
    p, obs = result.product, result.observation
    app.monitor.record_added(p.id)
    print(f"Tracking product {p.id}: {p.name}", file=out)
    print(f"  Current price: {format_money(obs.price, obs.currency)} ({_availability(obs.available)})", file=out)
    print(f"  Target price:  {format_money(p.target_price, p.currency)}", file=out)
    if result.target_already_met:
        print("  The current price already meets your target.", file=out)
    return 0


def _cmd_list(app: App, args: argparse.Namespace, out: TextIO) -> int:
    products = app.products.list_products(ProductStatus(args.status) if args.status else None)
    if not products:
        print("No tracked products. Add one with: price-pulse add URL --target PRICE", file=out)
    for p in products:
        print(_product_line(p), file=out)
    return 0


def _cmd_show(app: App, args: argparse.Namespace, out: TextIO) -> int:
    p = app.products.get_product(args.id)
    print(_product_line(p), file=out)
    print(f"     {p.url}", file=out)
    for line in _analysis_lines(app.products.analyze(p.id)):
        print(line, file=out)
    adapter, _ = app.manager.resolve(p.url)
    print(_schedule_line(app.schedule.get(p.id), adapter.can_fetch_live), file=out)
    history = app.products.price_history(p.id, limit=max(1, args.history))
    print("Price history:" if history else "No price history yet.", file=out)
    for r in history:
        print(_record_line(r), file=out)
    return 0


def _cmd_update(app: App, args: argparse.Namespace, out: TextIO) -> int:
    if args.target is None and args.interval is None and args.name is None:
        raise PricePulseError("nothing to update: give --target, --interval or --name")
    p = app.products.get_product(args.id)
    with app.db.transaction():  # all requested changes or none
        if args.target is not None:
            p = app.products.update_target_price(args.id, args.target)
        if args.interval is not None:
            p = app.products.update_interval(args.id, args.interval)
        if args.name is not None:
            p = app.products.rename(args.id, args.name)
    print("Updated:", file=out)
    print(_product_line(p), file=out)
    return 0


def _cmd_pause(app: App, args: argparse.Namespace, out: TextIO) -> int:
    print(f"Paused product {app.products.pause(args.id).id}.", file=out)
    return 0


def _cmd_resume(app: App, args: argparse.Namespace, out: TextIO) -> int:
    print(f"Resumed product {app.products.resume(args.id).id}.", file=out)
    return 0


def _cmd_remove(app: App, args: argparse.Namespace, out: TextIO, confirm: Callable[[str], str]) -> int:
    p = app.products.get_product(args.id)
    if not args.yes:
        answer = confirm(f"Remove '{p.name}' and all its price history? [y/N] ")
        if answer.strip().lower() not in {"y", "yes"}:
            print("Cancelled.", file=out)
            return 0
    app.products.remove(p.id)
    print(f"Removed product {p.id}.", file=out)
    return 0


def _cmd_check(app: App, args: argparse.Namespace, out: TextIO) -> int:
    result = app.monitor.check(args.id, saved_html=_read_html(args.html))
    record, analysis, notify = result.record, result.analysis, result.notify
    print(f"Recorded price for product {args.id}: {format_money(record.price, record.currency)}", file=out)
    for line in _analysis_lines(analysis):
        print(line, file=out)
    if analysis.newly_reached_target:
        print("  >>> Your target price has just been reached!", file=out)
    if notify.delivered:
        print("  Alert sent to your phone.", file=out)
    elif notify.notification is not None:
        print(f"  Alert could not be delivered: {notify.notification.last_error}", file=out)
        print("  Run 'price-pulse retry-alerts' later.", file=out)
    elif analysis.target_reached and notify.skipped:
        print(f"  No alert: {notify.skipped}.", file=out)
    return 0


def _cmd_alerts(app: App, args: argparse.Namespace, out: TextIO) -> int:
    if args.id is not None:
        app.products.get_product(args.id)
        alerts = app.notifications.list_for_product(args.id)[-max(1, args.limit) :]
    else:
        alerts = app.notifications.list_recent(max(1, args.limit))
    if not alerts:
        print("No alerts yet.", file=out)
    for n in alerts:
        print(_alert_line(n), file=out)
    return 0


def _cmd_notify_test(app: App, args: argparse.Namespace, out: TextIO) -> int:
    app.notifier.send_test()
    print("Test notification sent. Check the ntfy app on your phone.", file=out)
    return 0


def _cmd_due(app: App, args: argparse.Namespace, out: TextIO) -> int:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    live = set(app.manager.live_stores)
    automatic, manual, later = [], [], []
    for p in app.products.list_products(ProductStatus.ACTIVE):
        state = app.schedule.get(p.id)
        is_due = state is None or state.next_check_at <= now
        if p.store not in live:
            (manual if is_due else later).append((p, state))
        else:
            (automatic if is_due else later).append((p, state))

    print(f"Due now (checked automatically by 'price-pulse run'): {len(automatic)}", file=out)
    for p, _ in automatic:
        print(f"  [{p.id}] {p.name[:60]} ({p.store})", file=out)
    print(f"Due now, needs you (save the page, then 'price-pulse check ID --html FILE'): {len(manual)}", file=out)
    for p, _ in manual:
        print(f"  [{p.id}] {p.name[:60]} ({p.store})", file=out)
    print(f"Not due yet: {len(later)}", file=out)
    for p, state in sorted(later, key=lambda item: item[1].next_check_at):  # type: ignore[union-attr]
        print(f"  [{p.id}] {p.name[:60]} ({p.store}) next {_when(state.next_check_at)}", file=out)  # type: ignore[union-attr]
    if not live:
        print("Note: no store can be checked automatically yet (AliExpress needs API keys).", file=out)
    return 0


def _cmd_run(app: App, args: argparse.Namespace, out: TextIO, settings: Settings) -> int:
    from price_pulse.logging_setup import configure_logging
    from price_pulse.scheduler import run_forever, single_instance_lock
    from price_pulse.scheduler.runner import retry_alerts

    configure_logging(settings.log_level)
    if args.once:
        with single_instance_lock(app.database_path):
            report = app.worker.run_due()
            retry_alerts(app.notifier)
        print(
            f"Checked {report.checked} product(s): {report.ok} ok, {report.failed} failed, "
            f"{report.alerts_sent} alert(s) sent.",
            file=out,
        )
        for error in report.errors:
            print(f"  {error}", file=out)
        return 0 if report.failed == 0 else 2
    print(f"Price Pulse is running: checking due products every {settings.scheduler_tick_minutes} min. Ctrl+C to stop.", file=out)
    out.flush()
    backup_job = None
    if settings.backup_keep > 0 and app.database_path != ":memory:":
        from price_pulse.database.backup import backup, default_backup_dir

        folder = settings.backup_dir or default_backup_dir(app.database_path)

        def backup_job() -> None:
            import logging

            info = backup(app.database_path, folder, keep=settings.backup_keep)
            logging.getLogger("price_pulse.backup").info(
                "backup saved: %s (%d products, %d prices), removed %d old", info.path.name,
                info.products, info.prices, len(info.pruned),
            )

    run_forever(
        app.worker, app.notifier, database_path=app.database_path,
        tick_minutes=settings.scheduler_tick_minutes, backup=backup_job,
    )
    return 0


def dashboard_command(database_path: str, port: int, address: str = "127.0.0.1") -> tuple[list[str], dict[str, str]]:
    """The streamlit command line and environment. Localhost by default: the dashboard has no login.

    In Docker it listens on 0.0.0.0 inside the container, and compose publishes the port to
    127.0.0.1 on the server only (reach it through an SSH tunnel, docs/deployment.md)."""
    import os
    from pathlib import Path

    script = Path(__file__).parent / "dashboard" / "streamlit_app.py"
    argv = [
        sys.executable, "-m", "streamlit", "run", str(script),
        "--server.address", address,
        "--server.port", str(port),
        "--server.maxUploadSize", "5",
        "--browser.gatherUsageStats", "false",
        "--server.headless", "true",  # no "enter your email" prompt or browser launch (Docker has no terminal)
        "--server.fileWatcherType", "none",
    ]
    return argv, {**os.environ, "DATABASE_PATH": database_path}


def _cmd_dashboard(app: App, args: argparse.Namespace, out: TextIO) -> int:
    import importlib.util
    import os

    if importlib.util.find_spec("streamlit") is None:
        raise PricePulseError("Streamlit is not installed. Run: pip install -e '.[dashboard]'")
    argv, env = dashboard_command(app.database_path, args.port, args.address)
    app.close()
    print(f"Dashboard: http://localhost:{args.port}  (Ctrl+C to stop)", file=out)
    out.flush()
    # Become Streamlit instead of starting a child: Ctrl+C and `docker stop` reach it directly.
    os.execve(argv[0], argv, env)
    return 0  # not reached


def _cmd_stats(app: App, args: argparse.Namespace, out: TextIO) -> int:
    from price_pulse.analytics import figure_text
    from price_pulse.dashboard.queries import product_analytics

    p = app.products.get_product(args.id)
    s = product_analytics(app, p.id)  # type: ignore[arg-type]
    print(_product_line(p), file=out)
    if not s.observations:
        print("  No prices recorded yet.", file=out)
        return 0
    span = f"{_when(s.first_at)} to {_when(s.last_at)}" if s.first_at else ""
    print(f"  {s.observations} priced observation(s), {s.unpriced} without a price, {span}", file=out)
    for f in s.figures():
        when = f" on {_when(f.at)}" if f.at and f.kind.value == "observed" else ""
        note = f"  ({f.note})" if f.note else ""
        print(f"  [{f.kind.value:<10}] {f.label + ':':<30} {figure_text(f)}{when}{note}", file=out)
    print("  observed = a price that was seen; calculated = exact maths on those; estimate = a fitted trend, not a fact.",
          file=out)
    return 0


def _cmd_group(app: App, args: argparse.Namespace, out: TextIO) -> int:
    if args.clear == bool(args.name):
        raise PricePulseError("give a group name, or --clear")
    p = app.products.set_compare_group(args.id, None if args.clear else args.name)
    if p.compare_group:
        print(f"Product {p.id} is in compare group '{p.compare_group}'.", file=out)
    else:
        print(f"Product {p.id} is in no compare group.", file=out)
    return 0


def _cmd_compare(app: App, args: argparse.Namespace, out: TextIO) -> int:
    from price_pulse.dashboard.queries import comparisons

    results = comparisons(app)
    if not results:
        print("Nothing to compare. Put two or more products in the same group: price-pulse group ID 'NAME'", file=out)
        return 0
    for c in results:
        print(f"{c.group}", file=out)
        for o in c.offers:
            price = format_money(o.price, o.currency) if o.price is not None else "n/a"
            best = "  <- cheapest" if c.cheapest.get(o.currency) is o else ""
            why = f"  ({o.reason})" if o.reason else ""
            print(f"  [{o.product_id}] {o.store:<11} {price:>16}{best}{why}", file=out)
        for currency, saving in c.savings.items():
            print(f"  Saving vs the dearest {currency} offer: {format_money(saving, currency)}", file=out)
        for note in c.notes:
            print(f"  Note: {note}", file=out)
    return 0


def _cmd_retry_alerts(app: App, args: argparse.Namespace, out: TextIO) -> int:
    if not app.notifier.configured:
        raise PricePulseError("notifications are not configured (set NTFY_TOPIC)")
    results = app.notifier.retry_undelivered()
    if not results:
        print("Nothing to retry.", file=out)
    for n in results:
        print(_alert_line(n), file=out)
    return 0


def run(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    confirm: Callable[[str], str] = input,
    app_factory: Callable[..., App] = build_app,
) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    args = build_parser().parse_args(argv)

    if args.command is None:
        from price_pulse.main import render_banner

        try:
            print(render_banner(settings or load_settings()), file=out)
        except ConfigError as exc:
            print(f"Configuration error: {exc}", file=err)
            return 1
        print("\nRun 'price-pulse --help' to see commands.", file=out)
        return 0

    if args.command in {"backup", "restore", "health"}:
        try:
            settings = settings or load_settings()
        except ConfigError as exc:
            print(f"Error: {exc}", file=err)
            return 1
        return _maintenance_command(args, settings, out, err, confirm)

    try:
        settings = settings or load_settings()
        app = app_factory(settings, database_path=args.db)
    except (ConfigError, SchemaVersionError) as exc:
        print(f"Error: {exc}", file=err)
        return 1

    handlers: dict[str, Callable[[App, argparse.Namespace, TextIO], int]] = {
        "add": _cmd_add,
        "list": _cmd_list,
        "show": _cmd_show,
        "stats": _cmd_stats,
        "group": _cmd_group,
        "compare": _cmd_compare,
        "update": _cmd_update,
        "pause": _cmd_pause,
        "resume": _cmd_resume,
        "remove": lambda a, ns, o: _cmd_remove(a, ns, o, confirm),
        "check": _cmd_check,
        "alerts": _cmd_alerts,
        "notify-test": _cmd_notify_test,
        "retry-alerts": _cmd_retry_alerts,
        "due": _cmd_due,
        "dashboard": _cmd_dashboard,
        "run": lambda a, ns, o: _cmd_run(a, ns, o, settings),  # type: ignore[arg-type]
    }
    try:
        return handlers[args.command](app, args, out)
    except PricePulseError as exc:
        print(f"Error: {exc}", file=err)
        return 1
    finally:
        app.close()

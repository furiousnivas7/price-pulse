# ARCHITECTURE

Status: Phases 01 to 06 implemented (config, core, adapters, product service, SQLite, CLI, price engine, notifications). Later modules are marked with their phase.

## Layers
```
User / CLI / Dashboard (P08)
        |
Core engine: validation, ProductService (P03), PriceEngine (P05), Monitor worker (P07)
        |
ScraperManager (P02) --> adapters: Daraz | Amazon | AliExpress | Generic   (BaseScraper)
        |
Database (P04): SQLite  products | price_history | notifications
        |
Notifications (P06): ntfy
Scheduler (P07): APScheduler triggers Monitor worker
```

## Planned layout
```
src/price_pulse/
  main.py            entry point
  config.py          env/config loading (P01)
  core/              models (ProductData), exceptions, validation, price engine, services
  adapters/          base.py (BaseScraper), registry.py, <store>.py
  database/          connection, schema.sql, repositories
  notifications/     ntfy client, templates, dedupe/cooldown
  scheduler/         APScheduler setup + monitor job   (P07)
  analytics/         stats and comparisons             (P09)
  dashboard/         Streamlit app                     (P08)
tests/ unit/ integration/ fixtures/
```

## Key interfaces
```python
@dataclass(frozen=True)
class ProductData:
    store: str                 # "daraz" | "aliexpress"
    store_product_id: str
    url: str                   # normalized: https, no query
    title: str
    price: Decimal | None      # None only for an unpriced, out-of-stock product. Never 0.
    currency: str | None       # LKR (Daraz) or USD (AliExpress)
    available: bool | None     # None = source doesn't say

class BaseScraper(ABC):
    store: ClassVar[str]
    hosts: ClassVar[tuple[str, ...]]
    def product_id_from_url(self, url: str) -> str: ...
    def extract_product(self, url: str) -> ProductData: ...

# Adding a store: one module with @register_adapter, imported in adapters/__init__.py
```
`ScraperManager.resolve(url)` validates the URL, then picks the adapter by host. `extract(url)` runs it. Unsupported hosts raise `UnsupportedStoreError`.

## Product management (Phase 03)
```python
class ProductService:                        # core/product_service.py
    add_product(url, target_price, *, check_interval_hours=6, name=None, saved_html=None) -> AddProductResult
    get_product(id) / list_products(status=None)
    update_target_price / update_interval / rename / pause / resume / remove

class ProductRepository(Protocol):          # core/products.py: InMemory now, SQLite in P04
    add / get / get_by_url / get_by_store_id / list / update / delete
```
Order in `add_product`: validate input, then resolve URL and adapter, then duplicate check, then extract (API call or saved page), then save. Nothing is saved if any step fails.

## Price engine (Phase 05)
`core/price_engine.analyze(product, history) -> PriceAnalysis`: pure, with no I/O.
- `current_price`, `previous_price` (last *priced* observation), `change`, `change_percent`, `direction`
- `lowest_price`, `highest_price`, `observations`, `is_new_low`
- `status`: no_data / priced / out_of_stock / no_price
- `target_reached` (≤ target and not out of stock), `newly_reached_target` (drives alerts in P06), `gap_to_target`
- Raises `CurrencyMismatchError` if any record's currency differs from the product's.

## Error model
`InvalidURLError`, `UnsupportedStoreError`, `ValidationError`, `CurrencyMismatchError`, `DuplicateProductError`, `TrackedProductNotFoundError`, and `ScrapeError` with subclasses `FetchError` > `BlockedError` (403/429), `ProductNotFoundError`, `ParseError` > `PriceMissingError`, `LiveAccessDisabledError`, `ApiError`. The monitor catches these, records a failed check, and never alerts on them.

## Database
See [database-design.md](database-design.md). `app.build_app(settings)` opens the database, runs migrations and wires `ProductService` to the SQLite repositories with `db.transaction`. The CLI (`cli.py`) is a thin layer over `App`.

## Notifications (Phase 06)
```
Monitor.check(id) -> ProductService.record_check -> analyze -> NotificationService.maybe_notify
                                                              -> decide() (pure rules, D-036)
                                                              -> notifications row (pending) -> NtfyClient.send
                                                              -> mark_sent / mark_failed (+ backoff retries)
```
State comes entirely from the `notifications` table (last sent alert, undelivered alerts), so it survives restarts. `retry_undelivered()` re-sends failed alerts. Phase 07 runs it on a schedule.

## Scheduling (Phase 07)
```
price-pulse run -> lock <db>.lock -> APScheduler (1 worker thread)
   every SCHEDULER_TICK_MINUTES: MonitorWorker.run_due()
       -> check_schedule: active products in live stores with next_check_at <= now (oldest first, max MAX_CHECKS_PER_TICK)
       -> Monitor.check(id) for each (one failure never stops the others)
       -> check_log row + next_check_at (interval after ok, backoff after failure, D-045)
   every 30 min: retry_undelivered alerts
SIGTERM/Ctrl+C -> finish the current job, stop.
```
The schedule is in SQLite, so restarts lose nothing (D-043).

## Dashboard (Phase 08)
```
price-pulse dashboard -> streamlit run dashboard/streamlit_app.py (127.0.0.1:8501)
   each rerun: build_app() -> page renderer -> app.close()
   reads:   dashboard/queries.py (overview, product_rows, price_history, alert_rows, settings_rows) -> plain dataclasses
   actions: ProductService (add/update/pause/resume/remove), Monitor.check, NotificationService (retry, test)
```
`queries.py` has no UI imports, so a Flask JSON API + React UI can replace Streamlit later (D-049).

## Analytics (Phase 09)
```
analytics/stats.py    product_stats(records, currency, target) -> ProductStats -> figures() (observed / calculated / estimate)
                      trend(): least squares over 30 days, days to target (estimate)
analytics/compare.py  make_offer(product, latest record, now) -> Offer; compare(group, offers) -> Comparison
dashboard/queries.py  product_analytics(app, id), comparisons(app), compare_groups(app)  (glue to the database)
CLI: stats ID, group ID NAME|--clear, compare      Dashboard: "Analytics" page, "Compare group" field
``` `price-pulse run --once` does one round and exits (useful with cron).

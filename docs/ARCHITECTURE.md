# ARCHITECTURE

Status: target design. Nothing is implemented yet, and each module is marked with the phase that builds it.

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
    title: str
    price: Decimal | None      # None = could not extract (never 0)
    currency: str | None
    url: str
    available: bool | None

class BaseScraper(ABC):
    hosts: tuple[str, ...]
    def extract_product(self, url: str) -> ProductData: ...
```
`ScraperManager.get(url)` picks the adapter by host from the registry. Unsupported hosts raise `UnsupportedStoreError`.

## Error model
`InvalidURLError`, `UnsupportedStoreError`, `ScrapeError` (network, blocked, parse), `PriceMissingError`. The monitor catches these, records a failed check, and never alerts on them.

## Database
See PRD section 8. Foreign keys are ON (`PRAGMA foreign_keys=ON`), `url` is UNIQUE, and there is an index on `price_history(product_id, checked_at)`.

## Notification idempotency
Alert only on a transition into the below-target state, or when the cooldown has expired and the price dropped further. State is derived from the `notifications` table.

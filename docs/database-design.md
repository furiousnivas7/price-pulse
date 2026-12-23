# Database design

SQLite, through the standard-library `sqlite3`. The file is `DATABASE_PATH` (default `data/price_pulse.db`, git-ignored).

## Tables

```
products 1 ──< price_history
    1
    ├──< notifications >── 0..1 price_history
    ├──1 check_schedule
    └──< check_log >── 0..1 price_history
```

### products
| Column | Type | Rules |
|---|---|---|
| id | INTEGER PK | |
| store | TEXT | `daraz`, `aliexpress` |
| store_product_id | TEXT | store's own id. UNIQUE with `store` |
| url | TEXT | normalized (https, no query). UNIQUE |
| name | TEXT | 1 to 200 characters |
| target_price_minor | INTEGER | cents, > 0 |
| currency | TEXT | `LKR` or `USD` |
| check_interval_hours | INTEGER | 1 to 168 |
| status | TEXT | `active` or `paused` |
| created_at, updated_at | TEXT | UTC ISO-8601 with microseconds |

### price_history
One row per **successful** observation. A failed read is never stored here.

| Column | Type | Rules |
|---|---|---|
| product_id | INTEGER FK | ON DELETE CASCADE |
| price_minor | INTEGER NULL | > 0, or NULL only for an unpriced, out-of-stock product |
| currency | TEXT NULL | NULL exactly when the price is NULL |
| available | INTEGER NULL | 1, 0, or NULL (source doesn't say) |
| checked_at | TEXT | UTC |
| source | TEXT | `saved_page` (user-saved Daraz page) or `fetched` (API) |

Index: `(product_id, checked_at)`.

### notifications
| Column | Type | Rules |
|---|---|---|
| product_id | INTEGER FK | ON DELETE CASCADE |
| price_history_id | INTEGER FK NULL | the observation that triggered it. ON DELETE SET NULL |
| message | TEXT | not empty |
| status | TEXT | `pending`, `sent`, `failed`. `sent` exactly when `sent_at` is set |
| attempts | INTEGER | ≥ 0, +1 per delivery attempt |
| last_error | TEXT NULL | truncated to 500 characters |

Index: `(product_id, created_at)`.

### check_schedule (v3)
One row per product that has been checked: `next_check_at`, `consecutive_failures`, `last_checked_at`, `last_status` (`ok`/`failed`), `last_error`. ON DELETE CASCADE. A product with no row is due now.

### products.compare_group (v4)
Optional group name (1-80 chars, CHECK) marking listings of the same item for cross-store comparison. Partial index on non-null values.

### check_log (v3)
Every check: `checked_at`, `status`, `error_type`, `error` (truncated), `price_history_id` (ON DELETE SET NULL). CHECK: `error_type` is set exactly when the check failed. Indexes on `(product_id, checked_at)` and `checked_at`.

## Why these choices
- **Money in cents (INTEGER):** `MIN`/`MAX`/`ORDER BY` are correct and no floats are involved. Text would sort `"9" > "10"`. Both LKR and USD have 2 decimals.
- **UTC text timestamps with fixed precision** sort correctly as text and convert back to timezone-aware datetimes.
- **CHECK constraints** repeat the Python validation, so a bug or a manual edit can't store a zero price or an unknown currency.
- **Cascade delete:** removing a product removes its history and alerts. The CLI asks for confirmation first.

## Connection settings
`foreign_keys=ON` (off by default in SQLite), `journal_mode=WAL` (the dashboard can read while the scheduler writes), `busy_timeout=5000ms`, `synchronous=NORMAL`.

## Transactions
The connection is in autocommit mode, and `Database.transaction()` issues `BEGIN IMMEDIATE`/`COMMIT`/`ROLLBACK`. Nested calls join the outer transaction. That's how adding a product and storing its first price succeed or fail together.

## Migrations
`PRAGMA user_version` holds the schema version. `migrate()` runs each pending script from `database/migrations.py` in its own transaction at startup. A database from a newer app version is refused. **Never edit a shipped migration: append a new one.**

## Backups
Copy the file while the app is stopped, or use `sqlite3 data/price_pulse.db ".backup data/backup.db"` while it runs. Automated backups come in Phase 11.

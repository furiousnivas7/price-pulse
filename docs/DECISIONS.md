# DECISIONS — the WHY log (ADR-lite)

Format: ID · date · decision · why · alternatives · status.

## D-001 · 2026-12-23 · Adapter (plugin) architecture for stores
- Why: every site's HTML differs. Isolating that in one adapter per store means a site change breaks one file, and a new store is one new file.
- Alternatives: a single scraper with many `if store ==` branches (rejected, it becomes unmaintainable).

## D-002 · 2026-12-23 · stdlib `sqlite3`, no ORM (initially)
- Why: no extra dependency, and it teaches SQL, schemas and transactions directly.
- Revisit if the schema gets complex. SQLAlchemy is not approved until then.

## D-003 · 2026-12-23 · `src/` layout + `pyproject.toml`
- Why: prevents accidental imports from the repo root and is the packaging standard.

## D-004 · 2026-12-23 · ntfy for notifications
- Why: a plain HTTP POST, no account, and a mobile app exists. Topic name acts as a secret, so keep it in env.

## D-005 · 2026-12-23 · Failed scrape is an error state, never a price
- Why: treating `None` as 0 would trigger false price-drop alerts.

## D-006 · 2026-12-23 · Money as Decimal
- Why: float rounding errors corrupt comparisons and percentages.

## D-007 · 2026-12-23 · Prefer official APIs, and scrape only where permitted
- Why: legal and ToS risk, and reliability. A per-store access review is done before each adapter.

## D-008 · 2026-12-23 · LKR only for v1 (amended by D-016)
- Why: avoids FX conversion and rate sourcing. A non-LKR observation is treated as an error, not converted.

## D-009 · 2026-12-23 · Self-hosted ntfy
- Why: user's choice, so topics aren't exposed on a public server. Needs auth (token or user/password) and HTTPS in production, and `NTFY_TOKEN` is then required.

## D-010 · 2026-12-23 · Cloud server deployment (Docker)
- Why: always-on monitoring. Needs a persistent volume for SQLite, backups, a restart policy, and ntfy running beside the app (docker compose).

## D-011 · 2026-12-23 · First stores: Daraz, then AliExpress
- Why: user's choice. Other stores (Amazon etc.) come after both work.
- Caveat: both sites are heavily JavaScript-rendered and have anti-bot protection, so plain `requests` may not return prices. Task 2.0 must check robots.txt/ToS and any official API first (e.g. AliExpress affiliate/Open Platform API). Without permitted access, an adapter may need an approved alternative, not bypasses. AliExpress prices are often USD, so an LKR-only rule means it is rejected unless the page serves LKR.

## D-012 · 2026-12-23 · Config from environment only (no python-dotenv yet)
- Why: python-dotenv is still pending approval in DEPENDENCIES.md, and stdlib `os.environ` is enough. `load_settings(env)` takes a mapping so tests never touch the real environment.
- Revisit: if loading `.env` by hand gets annoying, approve python-dotenv.

## D-013 · 2026-12-23 · Console script `price-pulse`
- Why: after `pip install -e .`, the app runs as `price-pulse` as well as `python -m price_pulse.main`. Useful later for Docker and systemd.

## D-014 · 2026-12-23 · Feasibility report for Daraz and AliExpress (task 2.0)
Findings (checked 2026-12-23):
- **Daraz.lk robots.txt:** `/products/*.html` is not disallowed. `/catalog/` (search), `/checkout/`, `/cart/` and any URL with `from=` are disallowed.
- **Daraz.lk Terms of Use:** the site license excludes "any collection and use of any product listings, descriptions, or prices ... or any use of data mining, robots, or similar data gathering and extraction tools". **Automated price collection is against the terms.**
- **Daraz technical:** one test fetch of a product page returned 200 with the price in the raw HTML (`Rs. 700`, JSON-LD and `__moduleData__`), plus anti-bot markers. Daraz Open Platform is a seller-only API (your own listings), so it doesn't help a buyer.
- **AliExpress robots.txt:** `/item/<id>.html` is not disallowed. `/product/*`, `/productdetail/*`, `/api/*`, `/i/api/*` and the mobile item API are.
- **AliExpress Terms of Use:** forbids "systematic retrieval of Site Content ... (whether through robots, spiders, automatic devices or manual processes) without written permission".
- **AliExpress official route:** Affiliate API on the AliExpress Open Platform (product detail with sale price). Needs an affiliate account and an app key and secret. `target_currency` defaults to USD, and the third-party docs we found don't list LKR.
Status: decided by the user on 2026-12-23, see D-015 to D-017.

## D-015 · 2026-12-23 · AliExpress via the official Affiliate API
- Why: the only permitted route (terms forbid robots). Uses `aliexpress.affiliate.productdetail.get` on the IOP gateway, signed with HMAC-SHA256.
- Cost: needs an affiliate account and app key and secret. The API doesn't report stock, so availability is `None`.
- Not yet verified against the live API (see BUGS.md).

## D-016 · 2026-12-23 · USD allowed for AliExpress
- Why: the API returns USD, and conversion adds a rate source we don't need yet. `SUPPORTED_CURRENCIES = {LKR, USD}`. Daraz must be LKR and AliExpress must be USD. Each product is only ever compared in its own currency, with no conversion.

## D-017 · 2026-12-23 · Daraz from saved pages only
- Why: the terms forbid automated price collection. `DarazAdapter.extract_product()` raises `LiveAccessDisabledError`. `extract_from_html()` parses pages you save in your browser. Can switch to live if Daraz gives written permission.
- Data source: price from `__moduleData__.tracking.pdt_price`, currency from `tracking.core.currencyCode`, title and availability from JSON-LD. JSON-LD `offers.price` is used first if present.

## D-018 · 2026-12-23 · No HTTP-mocking library
- Why: a tiny `FakeSession` in `tests/conftest.py` covers what we need, so `responses` and `requests-mock` stay unapproved.

## D-019 · 2026-12-23 · Query strings dropped from product URLs
- Why: they carry tracking data, and Daraz's robots.txt disallows `from=` URLs. Product ids live in the path for both stores.

## D-020 · 2026-12-23 · Repository interface, in-memory first, CLI in Phase 04
- Why: `ProductService` depends on a `ProductRepository` protocol, so Phase 04 swaps in SQLite without touching the service. A CLI on an in-memory store would forget everything between runs, so the CLI comes with the database.

## D-021 · 2026-12-23 · Target currency is the store's currency
- Why: each adapter declares `currency` (Daraz LKR, AliExpress USD). The target price is stored in that currency, so a comparison never mixes currencies.

## D-022 · 2026-12-23 · Duplicate = same normalized URL OR same store + product id
- Why: `daraz.lk` vs `www.daraz.lk`, or added tracking params, are the same product. The check runs before any fetch or API call. A different SKU of the same Daraz item is a different product.

## D-023 · 2026-12-23 · Input limits
- Target price: >0, at most 100 million, at most 2 decimals, floats refused. Interval: 1 to 168 whole hours, default 6. Name: 1 to 200 characters, whitespace collapsed. Pause and resume are idempotent.

## D-024 · 2026-12-23 · Money stored as INTEGER cents
- Why: SQL `MIN`/`MAX`/`ORDER BY` work correctly (text would sort "9" > "10"), and there are no floats. `to_minor_units` refuses fractions of a cent rather than rounding.

## D-025 · 2026-12-23 · Migrations via PRAGMA user_version (no library)
- Why: built into SQLite and enough for one app. Each migration runs in its own transaction, and a newer database is refused. Shipped migrations are never edited.

## D-026 · 2026-12-23 · Deleting a product cascades to its history and notifications
- Why: removal is an explicit user action, and orphaned rows have no use. The CLI asks for confirmation. Revisit if you want "archive" instead.

## D-027 · 2026-12-23 · Explicit transactions with join-the-outer nesting
- Why: the connection is in autocommit mode and `Database.transaction()` issues `BEGIN IMMEDIATE`. Repositories wrap their own writes, and a service or CLI can wrap several, so "add product + first price" or a multi-field `update` is all or nothing. The network read happens before the transaction opens, so it never holds a lock.

## D-028 · 2026-12-23 · argparse CLI (`price-pulse`)
- Why: standard library, no new dependency. Commands: add, list, show, update, pause, resume, remove, check. Errors print `Error: ...` and exit 1, never a traceback. History is shown in local time but stored in UTC.

## D-029 · 2026-12-23 · Saved Daraz page must match the URL's item id
- Why: with saved pages it's easy to record product A's page as product B. The adapter compares `primaryKey.itemId` (or `pdt_sku`/`mpn`) with the URL. `record_check` also requires the same SKU.

## D-030 · 2026-12-23 · A failed check stores nothing in price_history
- Why: price_history holds real observations only (PRD). Failed-check counts for the dashboard will come from a check log in Phase 07.

## D-031 · 2026-12-23 · Price engine is pure functions
- Why: `core/price_engine.analyze(product, history)` has no I/O, so every rule is unit-testable with plain lists. The service loads history and calls it.

## D-032 · 2026-12-23 · "Target reached" = price ≤ target AND not out of stock
- Why: you can't buy an out-of-stock item at any price. Unknown stock (AliExpress API) is not "out of stock", so it can reach the target.

## D-033 · 2026-12-23 · "Newly reached" compares with the observation just before
- Why: Phase 06 alerts on `newly_reached_target`. Staying below target doesn't re-alert. Going out of stock and coming back at target does, because that's useful news. The price *change* is still measured against the last priced observation.

## D-034 · 2026-12-23 · Percent change rounded half-up to 2 places
- Why: matches how people read percentages (0.005% shows as 0.01%). The PRD example 235,000 → 215,000 gives -8.51%.

## D-035 · 2026-12-23 · Lowest/highest include out-of-stock observations that had a price
- Why: they're real listed prices. Unpriced observations are ignored (never 0). Revisit in Phase 09 if in-stock-only lows are wanted.

## D-036 · 2026-12-23 · Alert rules (idempotency)
1. Only when the target is reached now (≤ target, not out of stock).
2. Never twice for the same observation.
3. If an alert for the product is still undelivered, retry that instead of making a new one.
4. Nothing within `NOTIFY_COOLDOWN_HOURS` (default 24) of the last sent alert.
5. Alert on a new crossing into the target, on "reached but never alerted" (e.g. ntfy set up later), or when cheaper than the last alert ("dropped again").
- Why: the PRD example of 5 checks below target gives 1 alert (tested). Re-crossing after a rise does alert again, but the cooldown stops flapping prices from spamming.

## D-037 · 2026-12-23 · ntfy JSON publishing
- Why: header-based publishing can't carry non-ASCII product names (e.g. Sinhala) in the Title header. JSON to the server root can. Token sent as `Authorization: Bearer`.

## D-038 · 2026-12-23 · Retries: exponential backoff, capped
- Why: timeouts, network errors, 429 and 5xx are retried (2s, 4s, …) up to `NOTIFY_MAX_ATTEMPTS` per round. 401/403/4xx stop at once (retrying won't fix a bad token). 10 attempts maximum in total. Every attempt increments `attempts` and keeps `last_error`.

## D-039 · 2026-12-23 · Schema v2 adds notifications.price_minor
- Why: the "dropped again" rule needs the price of the last alert. Also the first real migration of an existing schema (tested upgrading a v1 database with data).

## D-040 · 2026-12-23 · No alert when a product is added
- Why: you're at the screen and the CLI already says "already meets your target". If notifications are on, the next check alerts anyway (rule 5: reached but never alerted).

## D-041 · 2026-12-23 · Notifications off unless NTFY_TOPIC is set
- Why: no topic means no alert records at all, so setting it up later doesn't flood you with stale alerts. Rule 5 then sends one current alert. The ntfy topic is treated as a secret (hidden from repr).

## D-042 · 2026-12-23 · Local ntfy bound to 127.0.0.1, no auth (dev only)
- Why: safe on a laptop. Auth, HTTPS and a pinned image come with the cloud deployment (Phase 11). iOS needs `upstream-base-url` for instant pushes from a self-hosted server.

## D-043 · 2026-12-23 · Database-driven ticks, not one APScheduler job per product
- Why: one job runs every `SCHEDULER_TICK_MINUTES` (default 5) and checks the products whose `check_schedule.next_check_at` has passed. The schedule lives in SQLite, so a restart loses nothing: anything that became due while the app was down is checked on the first tick (which runs right away). No APScheduler job store to keep in sync with the products table.

## D-044 · 2026-12-23 · Three layers against overlapping checks
- Why: (1) a lock file `<db>.lock` (flock) so a second `price-pulse run` exits at once; (2) a single worker thread, so the monitor and alert-retry jobs never share the SQLite connection at the same time; (3) `max_instances=1` + `coalesce=True` per job, so a slow tick isn't started twice and missed ticks (laptop asleep) collapse into one.

## D-045 · 2026-12-23 · Failure backoff
- Why: after a failure, retry sooner than the interval (30 min, 1 h, 2 h, … never later than the interval) so a blip doesn't cost a whole interval. After HTTP 403/429, wait longer instead: at least the interval or the site's Retry-After, doubling, up to 48 h. Respectful of the site (CONSTRAINTS).

## D-046 · 2026-12-23 · Schema v3: check_schedule + check_log
- Why: every check (manual or scheduled, ok or failed) is logged, so failed checks are visible without being prices (D-030) and the dashboard can count successful/failed checks. A failed check stores no price and sends no alert. Bugs are logged with their type and a generic message, never a traceback in the database.

## D-047 · 2026-12-23 · Saved-page stores are never fetched by the scheduler
- Why: Daraz is fixtures/saved pages only (D-017). The scheduler only picks stores that can fetch live (`ScraperManager.live_stores`). `price-pulse due` lists Daraz products as "needs you".

## D-048 · 2026-12-23 · Adding a product counts as a check
- Why: the first price is read when you add it, so the next scheduled check waits one interval instead of re-reading straight away.

## D-049 · 2026-12-23 · Streamlit now, Flask + React later (resolves P-002)
- User decision: Streamlit for the first dashboard, then move to Flask + React templates.
- So the dashboard is split: `dashboard/queries.py` returns plain dataclasses (no Streamlit, pandas or Flask imports, enforced by a test), and `streamlit_app.py` only renders. Actions go through the existing ProductService/Monitor/NotificationService. The later Flask app serves `queries.py` as JSON and only the UI is rewritten.
- Streamlit is an optional extra (`pip install -e ".[dashboard]"`) so the scheduler/Docker image needn't carry it.

## D-050 · 2026-12-23 · Floats only for drawing the chart
- Why: the chart library needs numbers. Prices are converted to float at the last moment, inside the chart call only. Stored, compared and displayed prices stay Decimal/strings.

## D-051 · 2026-12-23 · Dashboard bound to 127.0.0.1, no login
- Why: there is no authentication yet. `price-pulse dashboard` and `.streamlit/config.toml` bind to localhost, uploads are capped at 5 MB, Streamlit usage stats are off. Remote access (behind auth/HTTPS) is a Phase 10/11 topic.

## D-052 · 2026-12-23 · One database connection per page load
- Why: Streamlit runs each browser session in its own thread and reruns the script on every click. Opening the app per rerun and closing it at the end avoids sharing a connection across threads. SQLite WAL lets it read while `price-pulse run` writes.

## D-053 · 2026-12-23 · Global settings stay in environment variables
- Why: D-012 (env only). The Settings page shows every setting (secrets only as "set/not set") and explains how to change them. Per-product target and interval are edited on "My products".

## D-054 · 2026-12-23 · Visual check script for the dashboard
- Why: AppTest proves the pages run, but not how they look. `scripts/visual_check.py` seeds a demo database through the real code (Daraz parser on the saved page with changed prices, monitor, alert rules with a stub sender), starts the dashboard on 127.0.0.1, screenshots every page with headless Chrome over the DevTools protocol (waits until Streamlit finishes drawing), runs pytest and writes `build/visual-check/report.html`. No store or ntfy server is contacted. It uses Chrome and `websockets` (already installed by Streamlit): no new package.
- First run found 3 layout bugs the tests couldn't: chart y-axis from 0 (now `vega_lite_chart` with `zero: false` and a dashed target rule), products table too wide (errors moved to a notice), settings table clipped (now `st.table`).
- The dashboard accepts `?page=<name>` links so each page can be opened directly.

## D-055 · 2026-12-23 · Selenium walkthrough you can watch (user request)
- Why: the user wants to see the app being used, not only screenshots. `scripts/selenium_walkthrough.py` opens a visible Chrome window and drives the dashboard step by step (caption bar on top, each field highlighted before use): add with a bad target, add properly, invalid and valid edits, record a lower price from a saved page, chart, alerts, the real alert in the local ntfy web app, pause/resume, settings, remove with confirmation. Every step is a check (18 in total), including database checks. `--headless` runs the same checks with no window.
- Safe by design: throwaway database, random ntfy topic, saved test pages (no store contacted). If the local ntfy isn't running, the delivery step is skipped.

## D-056 · 2026-12-23 · Dashboard redraws after every successful action
- Why: found by the Selenium walkthrough. Streamlit draws the page top to bottom, so after "Pause tracking" the page still offered "Pause" (and an edited target or a removed product stayed in the table) until the next click. Now a successful action stores its message, calls `st.rerun()`, and the message shows at the top of the fresh page. Covered by new AppTest tests.

## D-057 · 2026-12-23 · Every analytics figure says how it was obtained
- Why: PRD FR-12 ("observed values are labelled separately from estimates"). Each figure is `observed` (a price that was seen: current, lowest, highest), `calculated` (exact maths on observations: averages, % changes, volatility, drop counts) or `estimate` (the fitted trend, its slope, days to target). The CLI prints the label in brackets; the dashboard groups figures under those three headings. `analytics/` is pure Decimal code with no UI imports (like `queries.py`, D-049).

## D-058 · 2026-12-23 · Statistic definitions
- Average = mean of priced observations. "Average over time" weights each price by how long it lasted until the next observation, so frequent checks don't skew it. Volatility = population standard deviation as a % of the mean. Lowest/highest keep their first occurrence. Unpriced (out of stock, no price) observations never count as prices (CLAUDE rule 6) but do end the previous price's duration.
- Trend = least-squares line over the last 30 days; needs 3+ prices spanning at least a day. Under 1% change across the window is "flat". "Days to target" only when the trend is falling towards a target above the current price, and never beyond a year. It is labelled "not a prediction".

## D-059 · 2026-12-23 · Cross-store comparison by compare groups (schema v4)
- Why: Price Pulse can't know that two listings are the same item and variant, so you say so: `products.compare_group` (1-80 chars, matched ignoring case and spacing). `price-pulse group ID NAME`, or the field on "My products".
- Only offers in the same currency are ranked (no LKR/USD conversion, D-008/D-016). Out-of-stock, unpriced, never-priced and stale offers (older than 2 x interval, at least 24 h) are listed with the reason but are never "cheapest". Shipping and import costs are not included, and the page says so.

## D-060 · 2026-12-23 · Redirects re-checked, responses capped
- Why: B-003, B-004. The HTTP client never lets `requests` follow redirects. Each hop must be https and on the allowlist again, at most 3 hops; a 303 becomes a GET without the form data. Bodies are streamed and capped at 5 MiB. Error bodies are never read. ntfy never follows redirects (a redirect is a permanent error, not retried).

## D-061 · 2026-12-23 · Database busy and clean shutdown
- A write that can't get the SQLite lock within the busy timeout (5 s) raises `DatabaseBusyError`; the worker logs it as a failed check and the product stays due, so nothing is half-written or lost.
- `run_forever` uses a BackgroundScheduler; the SIGTERM/SIGINT handler only records the signal, and the main loop calls `shutdown(wait=True)` (B-007). The current check finishes before exit.
- A crash after a price is stored but before the schedule moves means the product is checked again: at-least-once, never lost, and the alert rules stop a second alert.

## D-062 · 2026-12-23 · Escape store text in the dashboard
- Why: B-005. Anything that came from a store or a user (names, groups, error text) goes through `md()` before Streamlit renders it as Markdown. The product page is opened with `st.link_button`, not a Markdown link. Plain web addresses can still be auto-linked by Streamlit: accepted, documented in SECURITY.md.

## D-063 · 2026-12-23 · pytest-cov and a 90% floor
- User approved pytest-cov (dev only). `pytest --cov` measures line + branch coverage of `price_pulse` and fails under 90%. Current: 95.5%. The floor is a guard against untested new code, not a target to chase; the failure-scenario and security tests matter more than the number.

## D-064 · 2026-12-23 · DigitalOcean + DuckDNS + Caddy (closes P-003)
- User chose the recommendation: a 1 GB DigitalOcean Droplet (Ubuntu 24.04, Bangalore or Singapore), a free DuckDNS subdomain (no domain to buy), and Caddy for automatic Let's Encrypt HTTPS. A paid domain can replace DuckDNS later by changing `DOMAIN`.
- Four containers from one compose file (`deploy/docker-compose.yml`): app (scheduler), dashboard, ntfy, caddy. Images pinned: `python:3.12-slim-bookworm`, `binwiederhier/ntfy:v2.38.4`, `caddy:2.11.9-alpine`. The app runs as a non-root user.
- Only Caddy is public (80/443). The dashboard has no login, so it is published on the server's 127.0.0.1 and reached through an SSH tunnel. ntfy denies everything by default; the app's user can only write to the topic, the phone's user can only read it.

## D-065 · 2026-12-23 · Token over http only inside the Docker network
- The app publishes to `http://ntfy` on the private Docker network, so the token never leaves the server and doesn't depend on DNS or the certificate. Config now allows a token over http for localhost or a one-word host name (a Docker service); any name with a dot still needs https.

## D-066 · 2026-12-23 · Backups with SQLite's backup API
- `price-pulse backup` and a daily scheduler job (03:00 Sri Lanka time, same single worker thread as checks) snapshot the database with SQLite's online backup API, check the copy with `PRAGMA integrity_check` and a known schema version, then keep the newest `BACKUP_KEEP` (7). `price-pulse restore FILE` verifies first, saves the current database as `*.before-restore-<time>.db`, refuses while the scheduler runs, and upgrades an older backup's schema. Off-server copies are a manual step (deployment.md) until a storage target is chosen.

## D-067 · 2026-12-23 · Health check with a heartbeat
- The scheduler writes `<db>.heartbeat` after every tick, even a failed one. `price-pulse health --scheduler` (Docker's health check) fails if the database can't be read, the schema is wrong, or the heartbeat is older than 3 ticks (at least 15 min). `health`, `backup` and `restore` never create or migrate the database. Docker's `restart: unless-stopped` restarts a crashed container; an unhealthy one is shown in `docker compose ps` (plain Docker doesn't restart on unhealthy).

## D-068 · 2026-12-23 · `price-pulse dashboard` replaces itself with Streamlit
- `os.execve` instead of a child process, so `docker stop` and Ctrl+C reach Streamlit directly. Streamlit runs headless (no e-mail prompt, no browser launch). `--address` lets Docker listen on 0.0.0.0 inside the container.

## Pending
- None.

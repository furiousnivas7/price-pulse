# Price Pulse — Product Requirements Document (PRD)

Status: Draft v0.1 · Owner: Nivash_sharma · Date: 2026-12-23

## 1. Summary
Price Pulse monitors product prices across multiple online stores, stores price history, and sends a push notification (ntfy) when a product reaches the user's target price. It runs unattended on a schedule.

It is a software-engineering project (scraping, data, scheduling, testing, deployment), not an AI project. It is also a portfolio piece.

## 2. Goals / Non-goals
**Goals**
- Track products from multiple stores through one plugin-style adapter interface.
- Persist every successful price observation.
- Alert when price <= target, with no duplicate spam.
- Run automatically, survive restarts, fail safely.
- Be well tested, documented, and deployable.

**Non-goals (v1)**
- No user accounts or multi-tenant SaaS.
- No bypassing anti-bot protection, CAPTCHAs or logins.
- No automatic purchasing.
- LKR only in v1. A non-LKR price is rejected, not converted.

## 3. User and scenario
Single user (the owner). Example: a laptop is Rs. 250,000, the target is Rs. 220,000 and the check interval is 6h. When the price reaches Rs. 215,000 the user gets a phone notification with the product link.

## 4. Core flow
Add product (URL + target + interval) -> validate URL and detect store -> adapter scrapes title, price, currency, availability -> store product and price history -> compare with target -> notify if target reached (idempotent) -> scheduler repeats.

## 5. Functional requirements
| ID | Requirement |
|----|-------------|
| FR-1 | Add, update, pause, resume and delete tracked products (CRUD). |
| FR-2 | Validate URLs: scheme http(s), host on the approved-store allowlist, rejects private and internal IPs (SSRF). |
| FR-3 | Reject duplicate tracking of the same URL. |
| FR-4 | A store adapter returns normalized `ProductData`: title, price (Decimal), currency, url, availability. |
| FR-5 | A failed or missing price is an error state and never becomes 0. |
| FR-6 | Store every successful observation in `price_history`. |
| FR-7 | Compute change vs previous, % change, historical min and max, and whether the target is reached. |
| FR-8 | Send ntfy alerts using a template. Record every attempt in `notifications`. |
| FR-9 | Don't repeat alerts while the price stays below target (cooldown and state). Retry failed deliveries. |
| FR-10 | Per-product check interval. APScheduler with no overlapping jobs, and state survives restarts. |
| FR-11 | Streamlit dashboard: overview, add product, my products, price history chart, alerts, settings. |
| FR-12 | Analytics: min, max, average, volatility, trend, cross-store comparison (same product and variant and currency only). Observed values are labelled separately from estimates. |

## 6. Non-functional requirements
- Python 3.11+, SQLite (stdlib `sqlite3`), a modular `src/` layout.
- Request timeouts on every call. Polite rate limiting. Honour robots.txt and each site's terms. Prefer official APIs.
- Secrets only via environment variables. `.env` is never committed. Secrets are never logged.
- Tests: pytest, HTML fixtures for adapters, no live network in unit tests.
- Graceful handling of 403, 429, timeouts, a locked DB, ntfy outages, and restarts mid-job.

## 7. Architecture
Core engine -> `ScraperManager` (picks an adapter by host) -> `BaseScraper` adapters (one per store, plugin-style) -> SQLite (`products`, `price_history`, `notifications`) -> ntfy. See [ARCHITECTURE.md](ARCHITECTURE.md).

Adding a store means adding one adapter file and registering it. Nothing else changes.

## 8. Data model (initial)
- `products(id, name, url UNIQUE, store, target_price, currency, interval_hours, status, created_at)`
- `price_history(id, product_id FK, price, currency, availability, checked_at)`
- `notifications(id, product_id FK, message, status, attempts, sent_at)`

Prices are stored as integer minor units or Decimal strings, never floats.

## 9. Phases and acceptance criteria
| # | Phase | Done when |
|---|-------|-----------|
| 01 | Foundation | App starts, deps install, structure verified, pushed to GitHub. |
| 02 | Scraping engine | 2+ stores return normalized data, adapter tests pass, bad URLs are rejected, no fake zero prices. |
| 03 | Product management | Create, update, pause and delete work reliably with validation. |
| 04 | Database | Data persists across restarts with correct FKs and constraints. |
| 05 | Comparison engine | Detects drops, rises, target hits and invalid observations. |
| 06 | Notifications | ntfy delivered, attempts logged, no duplicates. |
| 07 | Scheduling | Auto checks, restart-safe, no overlapping jobs. |
| 08 | Dashboard | Manage and inspect everything without a terminal. |
| 09 | Analytics | Stats come from real history, and estimates are labelled. |
| 10 | Reliability and security | Failure scenarios tested, secrets protected. |
| 11 | Deployment | Runs continuously and keeps history across restarts. |
| 12 | Release | Docs complete, tagged GitHub release, deployed. |

A phase is complete only when its tests pass and the user has verified it. See [CHECKLIST.md](CHECKLIST.md) and [ROADMAP.md](ROADMAP.md).

## 10. Risks
| Risk | Mitigation |
|------|-----------|
| Store HTML changes | Fixture tests, clear "scrape failed" state, alert on repeated failures. |
| JS-rendered pages | Detect and report. Use an official API or a permitted integration. Consider a headless browser only if allowed. |
| Blocking (403/429) | Backoff, low frequency, respect site rules. |
| Legal and ToS | Per-store review before writing an adapter (see DECISIONS.md). |
| Local default `python3` is 3.10 | Python 3.12 is installed via brew. Create the venv with `python3.12 -m venv .venv`. |

## 11. Open questions
Resolved on 2026-12-23:
- First stores: **Daraz, then AliExpress**, with others later (D-011). Access method per store is decided in task 2.0.
- Currency: **LKR only** for v1.
- ntfy: **self-hosted**. It must run alongside the app, so Phase 06 and 11 include deploying it.
- Deployment target: **cloud server** (Docker, persistent volume for SQLite, HTTPS reverse proxy for ntfy).

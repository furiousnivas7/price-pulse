# HANDOVER — living context (update at the end of every session)

Last updated: 2026-12-23 · by: Claude Opus 5.5

**Working copy: `~/dev/price-pulse`** (cloned fresh from GitHub to get out of iCloud, B-001). The old `~/Documents/GitHub/price-pulse` folder is stale, so don't work there.

## Current state
- Planning docs are committed (91e809e).
- **Phase 01 done**, pushed (f8edde6).
- **Phase 02 built** (2.0 to 2.7). 127 tests pass. User decisions: AliExpress via API, USD allowed, Daraz saved pages only (D-015 to D-017).
  - `core/`: `exceptions.py`, `models.py` (ProductData, Decimal-only, never 0), `money.py` (parse_price, detect_currency), `url_validation.py` (allowlist, SSRF, query dropped), `http.py` (HttpClient: timeout, UA, per-host delay, 403/429 -> BlockedError).
  - `adapters/`: `base.py`, `registry.py` (@register_adapter, ScraperManager), `daraz.py`, `aliexpress.py`, `build_scraper_manager(settings)`.
  - Fixtures documented in `tests/fixtures/README.md`. AliExpress responses are synthetic.
- **Phase 03 built:** `core/validation.py`, `core/products.py` (TrackedProduct, ProductStatus, ProductRepository protocol, InMemoryProductRepository), `core/product_service.py` (add/get/list/update target/interval/rename/pause/resume/remove). Adapters now declare `currency` and `supports_saved_pages`. 198 tests pass.
- **Phase 04 built:** `database/connection.py` (Database, transactions), `database/migrations.py` (schema v1), `database/repositories.py` (SQLite products, price history, notifications), `core/history.py` (records + interfaces), `app.py` (build_app), `cli.py` (`price-pulse` commands). `ProductService` now stores the first price on add, plus `record_check()` and `price_history()`. 285 tests pass. Design notes in `docs/database-design.md`.
- **Phase 05 built:** `core/price_engine.py` (`analyze`, `PriceAnalysis`, `PriceDirection`, `ObservationStatus`, `meets_target`, `percent_change`), `CurrencyMismatchError`, `ProductService.analyze()`. The CLI `check`/`show` print the analysis and announce a newly reached target. 313 tests pass.
- **Phase 06 built:** `notifications/ntfy.py` (NtfyClient, JSON publish), `templates.py`, `service.py` (decide, NotificationService with retries), `core/monitor.py` (Monitor.check), schema v2, CLI `alerts`/`notify-test`/`retry-alerts`. 363 tests pass. Live-tested against a real ntfy in Docker (delivery, no duplicate, outage then retry).
- **Phase 07 built:** `core/schedule.py` (next_check_time rules, ScheduleRepository), schema v3 (`check_schedule`, `check_log`), `SqliteScheduleRepository`, `Monitor` logs every check (ok/failed) and moves the schedule, `Monitor.record_added`, `scheduler/worker.py` (MonitorWorker.run_due), `scheduler/runner.py` (build_scheduler, lock file, run_forever with SIGTERM), `logging_setup.py`, CLI `run [--once]` and `due`, `show` prints the schedule line. APScheduler 3.11.4 installed. 397 tests pass. Real `price-pulse run` tested: start, second instance refused, SIGTERM clean stop.
- **Phase 08 built:** `dashboard/queries.py` (framework-free: overview, product_rows, price_history, alert_rows, settings_rows), `dashboard/streamlit_app.py` (6 pages), CLI `price-pulse dashboard` (127.0.0.1:8501), `.streamlit/config.toml`, Streamlit 1.69.0 as the `[dashboard]` extra. 419 tests pass (pages tested headless with AppTest). User plans Flask + React later (D-049).
- **Phase 08 follow-up:** `scripts/visual_check.py` (D-054) screenshots every dashboard page on demo data and runs pytest. It found and fixed 3 layout bugs (chart axis, wide table, clipped settings). Dashboard supports `?page=` links. 420 tests pass. `.agents/` and `.claude/skills/` (Streamlit agent skills, not created by Claude) are untracked: user decides whether to keep them.
- **Selenium walkthrough (D-055):** `scripts/selenium_walkthrough.py`, 18/18 checks pass headless; the alert is really delivered to the local ntfy and shown in its web app. It found a stale-page bug (D-056), fixed with flash message + `st.rerun()`. 422 tests pass. Selenium 4.55.0 in `[dev]`.
- **Phase 09 built:** `analytics/stats.py` (product_stats, figures with observed/calculated/estimate kinds, trend, time-weighted mean, figure_text), `analytics/compare.py` (offers, compare), schema v4 `products.compare_group`, `ProductService.set_compare_group`, queries `product_analytics`/`comparisons`/`compare_groups`, CLI `stats`/`group`/`compare`, dashboard "Analytics" page + "Compare group" field. 450 tests pass; visual check shows 7 pages; Selenium walkthrough 18/18.
- **Phase 10 built:** HTTP client follows redirects by hand (allowlist + https per hop, max 3) and caps bodies at 5 MiB; ntfy refuses redirects; `DatabaseBusyError`; dashboard escapes store text (`md()`), product link is a button; `run_forever` shuts down from the main loop (B-007 race fixed). New tests: `tests/integration/test_failure_scenarios.py` (21), `tests/unit/test_security.py` (24), scheduler shutdown tests. pytest-cov 7.1.0 in `[dev]`, floor 90%, current 95.5%. `docs/SECURITY.md` lists every protection with its test. 500 tests pass; visual check 7 pages; Selenium 18/18.
- **Phase 11 built:** `Dockerfile` (non-root, dependency layer cached), `.dockerignore`, `deploy/docker-compose.yml` (app, dashboard on 127.0.0.1, ntfy v2.38.4 deny-all, Caddy 2.11.9 HTTPS), `deploy/caddy/Caddyfile`, `deploy/ntfy/server.prod.yml`, `deploy/env.production.example`. New: `database/backup.py` (backup/verify/prune/restore), `scheduler/health.py` (heartbeat, check_health), CLI `backup`, `restore`, `health`, `dashboard --address`, daily backup job, settings `BACKUP_KEEP`/`BACKUP_DIR`. Whole stack rehearsed locally in Docker (see deployment.md "What was tested"); test stack removed afterwards. 529 tests pass, coverage 95.3%, Selenium 18/18. Image `price-pulse:latest` (834 MB) is still in local Docker.
- Local ntfy: `docker compose -f deploy/ntfy/docker-compose.yml up -d` (it's running now on 127.0.0.1:8080; `down` to stop).
- Open: task 2.8 (real AliExpress keys), 6.7 (phone).
- B-001 (iCloud) is worked around by using `~/dev/price-pulse`.
  - `.venv` on Python 3.12.16, `pip install -e ".[dev]"` works.
  - `src/price_pulse/` with `config.py` (env-only `Settings`, `ConfigError`, LKR enforced, token hidden from repr) and `main.py` (banner, exit code 1 on bad config). Console script `price-pulse`.
  - 11 unit tests pass (`tests/unit/test_smoke.py`, `tests/unit/test_config.py`).
- Config reads env vars only. To use `.env` locally: `set -a; source .env; set +a` (python-dotenv not approved, D-012).
- Python 3.12.16 is installed (`/opt/homebrew/bin/python3.12`). The default `python3` may still be 3.10, so create the venv with `python3.12 -m venv .venv` and check `python --version` inside it.
- Decided: LKR only, self-hosted ntfy, cloud server deployment (D-008 to D-010).

## Next step
1. User commits and pushes Phase 11.
2. Task 11.6 (user): follow docs/deployment.md on a real Droplet with a DuckDNS name; confirm the certificate, `notify-test` on the phone, and the reboot check. Report anything that differs.
3. Phase 12: release (README, CHANGELOG, CONTRIBUTING, docs set, tag v1.0.0, final verification).
First stores are Daraz then AliExpress (D-011). Task 2.0 is a feasibility and policy check, and it needs to come before any adapter code.

## Open questions
None blocking. Deployment target decided (D-064).

## How to resume
1. Read CLAUDE.md, PRD.md, CONSTRAINTS.md, then this file.
2. `git status` and `git log --oneline`.
3. Pick the next unchecked task in ROADMAP.md. Do only that task.
4. Run `pytest -q`, then update this file.

## Session log
- 2026-12-23: Created PRD and documentation scaffold. No code.
- 2026-12-23 (Opus 5.5): Phase 01 built. 11 tests pass. User will run 5 commits and push.
- 2026-12-23 (Opus 5.5): Phase 01 verified (pushed). Task 2.0 feasibility done. Requests made: daraz.lk robots, home, terms, 1 product page; aliexpress.com robots. Stopped for user decision.
- 2026-12-23 (Opus 5.5): Phase 02 built per user decisions. 127 tests pass (run outside iCloud). Found iCloud dataless-file problem (B-001).
- 2026-12-23 (Opus 5.5): Cloned to ~/dev/price-pulse. Phase 02 verified there (127 passed). Phase 03 built, 198 tests pass.
- 2026-12-23 (Opus 5.5): Phase 03 verified (pushed). Phase 04 built: SQLite + CLI, 285 tests pass, end-to-end CLI run OK.
- 2026-12-23 (Opus 5.5): Phase 04 verified (pushed). Phase 05 built: price engine, 313 tests pass.
- 2026-12-23 (Opus 5.5): Phase 05 verified (pushed). Phase 06 built: notifications, 363 tests pass, live ntfy test OK.
- 2026-12-23 (Opus 5.5): Phase 06 verified (pushed). Phase 07 built: scheduler, 397 tests pass, real run/lock/SIGTERM test OK.
- 2026-12-23 (Opus 5.5): Phase 07 verified (pushed). User chose Streamlit now, Flask + React later. Phase 08 built: dashboard, 419 tests pass, served on 127.0.0.1 only.
- 2026-12-23 (Opus 5.5): Phase 08 pushed. Added the visual check script at the user's request; it found 3 layout bugs, fixed. 420 tests pass. Report shown to the user as an artifact page.
- 2026-12-23 (Opus 5.5): User approved Selenium. Added the watchable walkthrough; it found the stale-page bug, fixed. 422 tests pass, walkthrough 18/18.
- 2026-12-23 (Opus 5.5): Selenium work pushed. Phase 09 built: analytics + compare groups (schema v4), 450 tests pass.

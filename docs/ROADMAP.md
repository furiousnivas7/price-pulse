# ROADMAP — atomic tasks (one per prompt)

Master progress: **5/12 phases** (Phase 02 done apart from 2.8; Phase 06 built, awaiting verification). Tick a task only when its tests pass. Mark a phase done only after the user verifies it.

## Phase 01 — Foundation (done, pushed f8edde6)
- [x] 1.0 Python 3.12 installed (brew)
- [x] 1.1 Create the venv with `python3.12 -m venv .venv`
- [x] 1.2 Create the `src/price_pulse/...` directory structure
- [x] 1.3 `pyproject.toml`, `requirements.txt`, `.gitignore`, `.env.example`
- [x] 1.4 `config.py` (env loading) and `main.py` entry point that prints a banner
- [x] 1.5 A smoke test (`import price_pulse`, `main()` runs)
- [x] 1.6 Commits and push (the user runs them)

## Phase 02 — Scraping engine (done, pushed f369223; only 2.8 open)
- [x] 2.0 (D-014, decided in D-015 to D-017) Review access policy and technical feasibility for Daraz and AliExpress (robots.txt, ToS, official APIs, JS rendering, LKR pricing). Record the outcome in DECISIONS.md
- [x] 2.1 `ProductData` model and the exception hierarchy
- [x] 2.2 `validate_url` (scheme, allowlist, SSRF) and tests
- [x] 2.3 `BaseScraper`, the registry and `ScraperManager`
- [x] 2.4 Price and currency parsing utility (many formats) and tests
- [x] 2.5 Daraz adapter with saved fixtures and tests
- [x] 2.6 AliExpress adapter (Affiliate API) with fixtures and tests
- [ ] 2.8 Verify the AliExpress API with real keys and save a real response as a fixture (needs you)
- [x] 2.7 HTTP client wrapper (timeout, UA, rate limit, 403/429 handling)

## Phase 03 — Product management (done, pushed 10dd0d3)
- [x] 3.1 Validation functions (target price, interval, name) · [x] 3.2 ProductService CRUD against an in-memory repo · [x] 3.3 Pause/resume · [x] 3.4 Duplicate prevention
- [x] 3.5 CLI for product management (built in Phase 04, D-028)

## Phase 04 — Database (done, pushed 2d5eeea)
- [x] 4.1 Schema and migrations (user_version) · [x] 4.2 Connection (FK on, WAL, busy timeout) + transactions · [x] 4.3 Products repository · [x] 4.4 Price-history repository · [x] 4.5 Notifications repository · [x] 4.6 Persistence-across-restart test
- [x] 4.7 `price-pulse` CLI: add, list, show, update, pause, resume, remove, check

## Phase 05 — Price engine (done, pushed ea84238)
- [x] 5.1 Compare and target check · [x] 5.2 Change and % change · [x] 5.3 Min/max from history · [x] 5.4 Invalid-observation handling · [x] 5.5 Currency mismatch guard
- [x] 5.6 Analysis in `price-pulse check` and `show`

## Phase 06 — Notifications (built, awaiting user verification)
- [x] 6.0 Local self-hosted ntfy (`deploy/ntfy/docker-compose.yml`)
- [x] 6.1 ntfy client (JSON publish) · [x] 6.2 Message templates · [x] 6.3 Recording attempts (schema v2) · [x] 6.4 Dedupe/cooldown · [x] 6.5 Retry/backoff
- [x] 6.6 Monitor (read → store → analyze → alert) + CLI `alerts`, `notify-test`, `retry-alerts`
- [ ] 6.7 Receive an alert on your phone (needs you: ntfy app)

## Phase 07 — Scheduling
- [x] 7.1 Monitor job · [x] 7.2 APScheduler setup · [x] 7.3 Per-product intervals · [x] 7.4 No overlap, restart recovery · [x] 7.5 Logging
- Note: only stores with live access (AliExpress, once keys are set) are checked automatically. Daraz products show up in `price-pulse due` as manual.

## Phase 08 — Dashboard
- [x] 8.1 Overview · [x] 8.2 Add product · [x] 8.3 My products · [x] 8.4 Price history chart · [x] 8.5 Alerts · [x] 8.6 Settings
- Later (user, D-049): replace the Streamlit UI with Flask (JSON API over `dashboard/queries.py`) + React.

## Phase 09 — Analytics
- [x] 9.1 min/max/avg (+ median, time-weighted average) · [x] 9.2 Volatility and trend · [x] 9.3 Cross-store comparison (compare groups) · [x] 9.4 Observed vs estimate labelling

## Phase 10 — Reliability, security, testing
- [x] 10.1 Failure-scenario tests (403/429, timeouts, DB lock, ntfy down, restart mid-job) · [x] 10.2 Security pass (SSRF, secrets, logging), see docs/SECURITY.md · [x] 10.3 Coverage review (95.5%, floor 90%)

## Phase 11 — Deployment
- [x] 11.0 Choose the cloud provider and domain: DigitalOcean + DuckDNS + Caddy (D-064)
- [x] 11.1 Dockerfile + docker-compose (app + dashboard + ntfy + Caddy/HTTPS) · [x] 11.2 Persistent volume for the DB · [x] 11.3 Process management and restart policy, health checks · [x] 11.4 Backups (daily, verified, restore command) · [x] 11.5 deployment.md
- [ ] 11.6 Real deployment on the Droplet, Let's Encrypt certificate, phone receives notify-test, reboot check (user, docs/deployment.md)

## Phase 12 — Release
- [ ] 12.1 README · [ ] 12.2 CHANGELOG, CONTRIBUTING · [ ] 12.3 docs set · [ ] 12.4 Tag and GitHub release · [ ] 12.5 Final deployment verification

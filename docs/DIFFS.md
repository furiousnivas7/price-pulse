# DIFFS — audit trail of approved changes

Add a row after every reviewed and approved commit.

| Date | Commit | Phase/Task | Summary | Tests | Approved by | Model |
|------|--------|------------|---------|-------|-------------|-------|
| 2026-12-23 | 91e809e | Planning | PRD, CLAUDE.md and the docs/ scaffold | n/a | user | Sonnet 5.5 |
| 2026-12-23 | ca1bcf3..f8edde6 | Phase 01 | gitignore, env example, pyproject, package structure, config + entry point, tests | 11 passed | user | Opus 5.5 |
| 2026-12-23 | 17c6114..f369223 | Phase 02 | feasibility report, core models/parsing/validation/http, adapter registry, Daraz + AliExpress adapters, fixtures | 127 passed | user | Opus 5.5 |
| 2026-12-23 | 2142453..10dd0d3 | Phase 03 | validation, tracked product model + in-memory repo, product service (CRUD, pause/resume, duplicates) | 198 passed | user | Opus 5.5 |
| 2026-12-23 | 53dbb7f..2d5eeea | Phase 04 | SQLite schema + migrations, repositories, transactions, price checks, CLI | 285 passed | user | Opus 5.5 |
| 2026-12-23 | 77e5b4c..ea84238 | Phase 05 | price engine, analysis in service + CLI | 313 passed | user | Opus 5.5 |
| 2026-12-23 | 2481780..b1615af | Phase 06 | ntfy client, alert rules, retries, schema v2, monitor, CLI alerts, local ntfy compose | 363 passed | user | Opus 5.5 |
| 2026-12-23 | 9237cd9..c054510 | Phase 07 | APScheduler runner, worker, schema v3 check log + schedule, failure backoff, lock file, CLI run/due | 397 passed | user | Opus 5.5 |
| 2026-12-23 | 1e055bf..a28ad94 | Phase 08 | dashboard queries layer, Streamlit UI (6 pages), price-pulse dashboard command | 419 passed | user | Opus 5.5 |
| 2026-12-23 | 9856654..27368c8 | Phase 08 follow-up | visual check script, Selenium walkthrough, chart/table layout fixes, redraw after actions, ?page= links | 422 passed, walkthrough 18/18 | user | Opus 5.5 |
| 2026-12-23 | ca05abf..61bce29 | Phase 09 | analytics stats + trend + labels, compare groups (schema v4), CLI stats/group/compare, Analytics page | 450 passed, walkthrough 18/18 | user | Opus 5.5 |
| 2026-12-23 | 404a9e4..369d13e | Phase 10 | redirect/size-cap hardening, ntfy no-redirect, DatabaseBusyError, Markdown escaping, clean SIGTERM shutdown, failure-scenario + security tests, pytest-cov | 500 passed, coverage 95.5%, walkthrough 18/18 | user | Opus 5.5 |
| 2026-12-23 | _pending_ | Phase 11 | Dockerfile, compose (app, dashboard, ntfy, Caddy), backup/restore, health + heartbeat, Docker-network ntfy, deployment.md | 529 passed, coverage 95.3%, walkthrough 18/18, local Docker rehearsal | pending | Opus 5.5 |

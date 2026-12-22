# HANDOVER — living context (update at the end of every session)

Last updated: 2026-12-23 · by: Claude Opus 5.5

## Current state
- Planning docs are committed (91e809e).
- **Phase 01 done**, pushed (f8edde6).
- **Phase 02 built** (2.0 to 2.7). 127 tests pass. User decisions: AliExpress via API, USD allowed, Daraz saved pages only (D-015 to D-017).
  - `core/`: `exceptions.py`, `models.py` (ProductData, Decimal-only, never 0), `money.py` (parse_price, detect_currency), `url_validation.py` (allowlist, SSRF, query dropped), `http.py` (HttpClient: timeout, UA, per-host delay, 403/429 -> BlockedError).
  - `adapters/`: `base.py`, `registry.py` (@register_adapter, ScraperManager), `daraz.py`, `aliexpress.py`, `build_scraper_manager(settings)`.
  - Fixtures documented in `tests/fixtures/README.md`. AliExpress responses are synthetic.
- Open: task 2.8 (real AliExpress keys), plus the iCloud problem below.
- **Environment problem (BUGS B-001):** the repo is in `~/Documents`, which iCloud syncs with "Optimize Mac Storage". Most `.venv` and some `.git` files are `dataless`, so imports hang. Tests were verified from a copy in a scratch folder. Fix before Phase 03.
  - `.venv` on Python 3.12.16, `pip install -e ".[dev]"` works.
  - `src/price_pulse/` with `config.py` (env-only `Settings`, `ConfigError`, LKR enforced, token hidden from repr) and `main.py` (banner, exit code 1 on bad config). Console script `price-pulse`.
  - 11 unit tests pass (`tests/unit/test_smoke.py`, `tests/unit/test_config.py`).
- Config reads env vars only. To use `.env` locally: `set -a; source .env; set +a` (python-dotenv not approved, D-012).
- Python 3.12.16 is installed (`/opt/homebrew/bin/python3.12`). The default `python3` may still be 3.10, so create the venv with `python3.12 -m venv .venv` and check `python --version` inside it.
- Decided: LKR only, self-hosted ntfy, cloud server deployment (D-008 to D-010).

## Next step
1. User fixes the iCloud problem (move the repo out of `~/Documents`, or turn off Optimize Mac Storage).
2. User verifies Phase 02 locally (`pytest -q`).
3. Phase 03 (product management). Task 2.8 can happen whenever you have AliExpress keys.
First stores are Daraz then AliExpress (D-011). Task 2.0 is a feasibility and policy check, and it needs to come before any adapter code.

## Open questions
None blocking. Cloud provider and domain come later (P-003).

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

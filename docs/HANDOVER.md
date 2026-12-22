# HANDOVER — living context (update at the end of every session)

Last updated: 2026-12-23 · by: Claude Opus 5.5

## Current state
- Planning docs are committed (91e809e).
- **Phase 01 done**, pushed (f8edde6).
- **Phase 02 task 2.0 done:** feasibility report in DECISIONS D-014. Waiting on user decisions before writing 2.1+.
  - `.venv` on Python 3.12.16, `pip install -e ".[dev]"` works.
  - `src/price_pulse/` with `config.py` (env-only `Settings`, `ConfigError`, LKR enforced, token hidden from repr) and `main.py` (banner, exit code 1 on bad config). Console script `price-pulse`.
  - 11 unit tests pass (`tests/unit/test_smoke.py`, `tests/unit/test_config.py`).
- Config reads env vars only. To use `.env` locally: `set -a; source .env; set +a` (python-dotenv not approved, D-012).
- Python 3.12.16 is installed (`/opt/homebrew/bin/python3.12`). The default `python3` may still be 3.10, so create the venv with `python3.12 -m venv .venv` and check `python --version` inside it.
- Decided: LKR only, self-hosted ntfy, cloud server deployment (D-008 to D-010).

## Next step
User decides: (1) Daraz access route (terms forbid automated price collection), (2) AliExpress via the official Affiliate API (needs keys), (3) whether AliExpress prices may be USD. Then continue with 2.1 to 2.4 (store-independent) and the adapters.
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

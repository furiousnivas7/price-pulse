# HANDOVER — living context (update at the end of every session)

Last updated: 2026-12-23 · by: Claude Sonnet 5.5

## Current state
- Repo has only `LICENSE` plus the planning docs just added (PRD, CLAUDE.md, and the docs/ set).
- **No application code exists yet.** Phase 01 has not started.
- Python 3.12.16 is installed (`/opt/homebrew/bin/python3.12`). The default `python3` may still be 3.10, so create the venv with `python3.12 -m venv .venv` and check `python --version` inside it.
- Decided: LKR only, self-hosted ntfy, cloud server deployment (D-008 to D-010).

## Next step
Phase 01 foundation, per `docs/ROADMAP.md` task 1.1 to 1.6.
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

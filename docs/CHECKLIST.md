# CHECKLIST — verification before approving any diff

## Every change
- [ ] `pytest -q` passes (paste the real output)
- [ ] New or changed behaviour has tests, including a failure-case test
- [ ] No new dependency outside DEPENDENCIES.md
- [ ] No file in CONSTRAINTS.md touched
- [ ] No secrets, `.env`, or `*.db` in `git status`
- [ ] Diff reviewed by the user, and only the task's scope changed
- [ ] HANDOVER.md updated, and DIFFS.md updated after the commit

## Scraper / adapter changes
- [ ] Fixture-based tests for title, price, currency, availability
- [ ] Missing price -> error or `None`, never 0
- [ ] Invalid and unsupported URLs rejected
- [ ] Timeout set. Access rules reviewed for that store.

## Database changes
- [ ] Constraints and FKs enforced, and a test proves it
- [ ] Data survives a restart (reopen DB test)

## Notification changes
- [ ] Attempt recorded in `notifications`
- [ ] Repeat checks don't re-alert (idempotency test)
- [ ] ntfy failure handled and retried

## Phase gate
- [ ] All acceptance criteria for the phase in PRD section 9 met
- [ ] The user verified locally. Only then update the ROADMAP status.

## Phase 01 manual verification (from the plan)
- [ ] GitHub repo exists · [ ] venv created · [ ] structure created · [ ] requirements and pyproject configured
- [ ] .gitignore configured · [ ] `pip install -e ".[dev]"` works · [ ] `python -m price_pulse.main` runs
- [ ] initial commit · [ ] pushed to GitHub

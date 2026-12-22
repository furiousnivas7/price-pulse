# CLAUDE.md — Price Pulse

Multi-store price tracker: scrape -> store history -> compare to target -> ntfy alert -> scheduled. Python 3.11+, SQLite (`sqlite3`), requests, BeautifulSoup, APScheduler, pytest, Streamlit (Phase 08).

Read first: `docs/PRD.md`, `docs/CONSTRAINTS.md`, `docs/HANDOVER.md`, `docs/ROADMAP.md`.

## Working rules
1. Inspect the existing code before changing anything.
2. One phase and one atomic task at a time (see ROADMAP.md). Don't build ahead.
3. Obey `docs/CONSTRAINTS.md`. If a task needs a forbidden action, stop and ask.
4. Add no dependency that isn't in `docs/DEPENDENCIES.md`. Ask first.
5. Never call a feature done until tests pass. Run `pytest` and report the real output.
6. A failed scrape is not a price. Never turn `None` into 0.
7. No live network in unit tests. Use HTML fixtures in `tests/fixtures/`.
8. Secrets live in env vars only. Never read, print or commit `.env`.
9. Small focused commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`). Commit only when asked. The user runs commits: give simple messages and commands, about 5 commits per phase, and **never add a Co-Authored-By line**.
10. At the end of every session, update `HANDOVER.md`, and update `BUGS.md`, `DECISIONS.md`, `DIFFS.md` and `MODELS.md` when relevant.

## Conventions
- `src/price_pulse/` layout. Type hints everywhere. Custom exceptions in `core/exceptions.py`.
- Money is `Decimal` (or integer minor units), never `float`.
- Each store is one adapter subclassing `BaseScraper`, registered in a registry. No store logic outside adapters.
- Timeouts on all HTTP calls. Identify with an honest User-Agent. Respect robots.txt and rate limits.
- Python style: PEP 8, small functions, docstrings only where non-obvious.

## Commands
```
source .venv/bin/activate
pip install -e ".[dev]"
python -m price_pulse.main      # or: price-pulse --help
pytest -q
```

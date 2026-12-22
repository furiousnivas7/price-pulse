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

## D-008 · 2026-12-23 · LKR only for v1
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

## Pending
- P-002: Streamlit vs alternatives (Phase 08).
- P-003: Cloud provider and domain for the ntfy HTTPS endpoint (Phase 11).

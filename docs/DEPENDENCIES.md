# DEPENDENCIES — approved list

Only these may be installed. To add one, ask the user, record the reason here and in DECISIONS.md, then add it.

## Runtime
| Package | Phase | Why |
|---------|-------|-----|
| requests | 01 | HTTP fetching |
| beautifulsoup4 | 01 | HTML parsing |
| python-dotenv | 01 | Load `.env` in dev (proposed, needs approval) |
| APScheduler | 07 | Scheduled jobs. Installed 3.11.4, pinned `>=3.11,<4` (4.x is a rewrite). Pulls in `tzlocal` (transitive). |
| streamlit | 08 | Dashboard. Installed 1.69.0 as the optional `[dashboard]` extra (also in `[dev]` for tests), pinned `>=1.40,<2`. Brings pandas, numpy, pyarrow, altair, tornado/uvicorn transitively; our code doesn't import them. |
| pandas | 08/09 | Only as a Streamlit dependency. Not used directly (D-049), so it is not approved for our code. |
| Flask (+ React frontend) | later | Planned replacement for the Streamlit UI (user, D-049). Not installed: ask when the migration starts. |

## Dev
| Package | Why |
|---------|-----|
| pytest | Testing |
| selenium | Browser walkthrough `scripts/selenium_walkthrough.py` (user-approved 2026-12-23, D-055). Installed 4.55.0, pinned `>=4.20,<5`. Dev only: the app never imports it. Selenium Manager fetches the matching chromedriver. |
| (websockets) | Used only by `scripts/visual_check.py` to drive headless Chrome. Comes with Streamlit; not a direct dependency. Needs Chrome, Chromium or Brave installed. |
| pytest-cov | Coverage report and a 90% floor (user-approved 2026-12-23, D-063). Installed 7.1.0 (brings `coverage` 7.18.0), pinned `>=5,<8`. Run `pytest --cov`. |
| responses or requests-mock | Mock HTTP in tests (proposed, pick one) |
| ruff | Lint and format (proposed) |

## Deployment images (Phase 11, user-approved 2026-12-23, D-064)
Not Python packages: Docker images used by `Dockerfile` and `deploy/docker-compose.yml`, pinned to exact versions.
| Image | Why |
|---|---|
| `python:3.12-slim-bookworm` | Base image for the app and dashboard |
| `binwiederhier/ntfy:v2.38.4` | Self-hosted notification server (D-009) |
| `caddy:2.11.9-alpine` | HTTPS reverse proxy with automatic Let's Encrypt certificates |

## Not approved (don't install)
Selenium or Playwright **for scraping stores** (Selenium is approved only for driving our own dashboard), Scrapy, SQLAlchemy, proxy and rotation libraries, and CAPTCHA solvers. Playwright needs a decision first if a permitted JS-rendered store requires it.

## Standard library preferred
`sqlite3`, `decimal`, `logging`, `dataclasses`, `urllib.parse`, `ipaddress`, `unittest.mock`.

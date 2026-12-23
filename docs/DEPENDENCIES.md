# DEPENDENCIES — approved list

Only these may be installed. To add one, ask the user, record the reason here and in DECISIONS.md, then add it.

## Runtime
| Package | Phase | Why |
|---------|-------|-----|
| requests | 01 | HTTP fetching |
| beautifulsoup4 | 01 | HTML parsing |
| python-dotenv | 01 | Load `.env` in dev (proposed, needs approval) |
| APScheduler | 07 | Scheduled jobs. Installed 3.11.4, pinned `>=3.11,<4` (4.x is a rewrite). Pulls in `tzlocal` (transitive). |
| streamlit | 08 | Dashboard |
| pandas | 08/09 | Dashboard tables and analytics (proposed, needs approval) |

## Dev
| Package | Why |
|---------|-----|
| pytest | Testing |
| pytest-cov | Coverage (proposed) |
| responses or requests-mock | Mock HTTP in tests (proposed, pick one) |
| ruff | Lint and format (proposed) |

## Not approved (don't install)
Selenium, Playwright, Scrapy, SQLAlchemy, proxy and rotation libraries, and CAPTCHA solvers. Playwright needs a decision first if a permitted JS-rendered store requires it.

## Standard library preferred
`sqlite3`, `decimal`, `logging`, `dataclasses`, `urllib.parse`, `ipaddress`, `unittest.mock`.

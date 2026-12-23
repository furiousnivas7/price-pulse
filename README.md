# Price Pulse

Multi-store product price tracker with automated price-drop alerts (ntfy).

**Status:** Phase 09 (analytics) built. Phase 10 (reliability, security, testing) next.

## Quick start
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # optional; then: set -a; source .env; set +a
python -m price_pulse.main    # or: price-pulse
pytest -q
pytest --cov
```
`pytest --cov` also prints line and branch coverage and fails below 90%.

## Run it on a server
One small cloud server runs everything in Docker: the scheduler, the dashboard (private, via SSH tunnel), your own ntfy server, and Caddy for HTTPS. Step by step: [docs/deployment.md](docs/deployment.md).
```bash
cd deploy
cp env.production.example .env
docker compose up -d --build
```

## Using it
```bash
# Daraz: save the product page in your browser (File > Save Page As > HTML only), then:
price-pulse add "https://www.daraz.lk/products/...-i123-s456.html" --target 220000 --html ~/Downloads/page.html
price-pulse list
price-pulse show 1
price-pulse check 1 --html ~/Downloads/page-today.html   # record today's price
price-pulse update 1 --target 210000 --interval 12
price-pulse pause 1 / resume 1 / remove 1

# AliExpress (needs ALIEXPRESS_APP_KEY/SECRET in the environment):
price-pulse add "https://www.aliexpress.com/item/1005006123456789.html" --target 15
```

Full plan: see [docs/PRD.md](docs/PRD.md) and [docs/ROADMAP.md](docs/ROADMAP.md).

## Notifications (ntfy)
```bash
docker compose -f deploy/ntfy/docker-compose.yml up -d      # local ntfy on http://localhost:8080
export NTFY_SERVER=http://localhost:8080 NTFY_TOPIC=pp-<long-random-string>
price-pulse notify-test                                      # sends a test message
price-pulse check 1 --html page.html                         # alerts once when the target is reached
price-pulse alerts                                           # alert history
price-pulse retry-alerts                                     # re-send failed alerts
```
## Dashboard
```bash
pip install -e ".[dashboard]"   # once (already included in .[dev])
price-pulse dashboard           # opens http://localhost:8501
```
Watch it being used: `python scripts/selenium_walkthrough.py` opens Chrome and clicks through every page (add, edit, record a price, alert, pause, remove) with a caption for each step, then prints a pass/fail summary. With the local ntfy running, you also see the alert arrive. Add `--slow 2` to slow it down, or `--headless` to run it without a window.

Check the pages without opening a browser: `python scripts/visual_check.py` (demo data, headless Chrome screenshots of every page, plus pytest) writes `build/visual-check/report.html`.

Pages: Overview, Add product (upload the saved page for Daraz), My products (edit, pause, check now, remove), Price history (chart), Alerts, Settings. It only listens on localhost: there is no login yet.

## Analytics
```bash
price-pulse stats 1                     # lowest, highest, averages, volatility, trend, each labelled observed/calculated/estimate
price-pulse group 1 "Lenovo LOQ 15 16GB"   # mark listings of the same item...
price-pulse group 2 "Lenovo LOQ 15 16GB"
price-pulse compare                     # ...and see which is cheapest (same currency only, shipping not included)
```
The dashboard has the same on its "Analytics" page, with the fitted trend drawn on the chart.

## Automatic checks
```bash
price-pulse run          # checks due products every 5 min until Ctrl+C (each product at its own interval)
price-pulse run --once   # one round, then exit (for cron)
price-pulse due          # what is due, and which products need a saved page from you
```
Only AliExpress (with API keys) is checked automatically. Daraz products are listed by `due` when it's time to save a fresh page and run `check --html`. Failed checks are retried with backoff and never stored as prices.

Open http://localhost:8080 and subscribe to your topic to see alerts in the browser. For your phone, see `deploy/ntfy/docker-compose.yml`.

## Docs
| File | Purpose |
|------|---------|
| [CLAUDE.md](CLAUDE.md) | Instructions for the AI coding agent |
| [docs/PRD.md](docs/PRD.md) | Product requirements |
| [docs/CONSTRAINTS.md](docs/CONSTRAINTS.md) | What AI must never touch |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [FLOW.md](docs/FLOW.md) · [MENTAL-MODEL.md](docs/MENTAL-MODEL.md) | How it fits together |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Why choices were made |
| [docs/ROADMAP.md](docs/ROADMAP.md) · [CHECKLIST.md](docs/CHECKLIST.md) | Tasks and verification |
| [docs/HANDOVER.md](docs/HANDOVER.md) | Session-to-session context |
| [docs/SECURITY.md](docs/SECURITY.md) | Every security protection and the test that proves it |
| [docs/deployment.md](docs/deployment.md) | Run it on a cloud server: DigitalOcean + DuckDNS + Docker, backups, updates |
| [docs/BUGS.md](docs/BUGS.md) · [DIFFS.md](docs/DIFFS.md) · [ROLLBACK.md](docs/ROLLBACK.md) | Bug ledger, audit trail, recovery |
| [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) · [ENV.template.md](docs/ENV.template.md) · [MODELS.md](docs/MODELS.md) | Packages, secrets, model log |

License: MIT.

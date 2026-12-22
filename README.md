# Price Pulse

Multi-store product price tracker with automated price-drop alerts (ntfy).

**Status:** Phase 04 (database + command-line tool) built. Phase 05 (price comparison) next.

## Quick start
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # optional; then: set -a; source .env; set +a
python -m price_pulse.main    # or: price-pulse
pytest -q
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
| [docs/BUGS.md](docs/BUGS.md) · [DIFFS.md](docs/DIFFS.md) · [ROLLBACK.md](docs/ROLLBACK.md) | Bug ledger, audit trail, recovery |
| [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) · [ENV.template.md](docs/ENV.template.md) · [MODELS.md](docs/MODELS.md) | Packages, secrets, model log |

License: MIT.

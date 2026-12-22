# Price Pulse

Multi-store product price tracker with automated price-drop alerts (ntfy).

**Status:** Phase 02 (scraping engine) built: Daraz (saved pages) and AliExpress (official API). Phase 03 (product management) next.

## Quick start
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # optional; then: set -a; source .env; set +a
python -m price_pulse.main    # or: price-pulse
pytest -q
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

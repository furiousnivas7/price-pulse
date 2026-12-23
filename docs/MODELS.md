# MODELS — which AI built which subsystem

Track this so that when a bug appears you know which model and session wrote the code.

| Date | Model | Phase/Subsystem | Notes |
|------|-------|-----------------|-------|
| 2026-12-23 | Claude Sonnet 5.5 | Planning: PRD and docs scaffold | No code written. |
| 2026-12-23 | Claude Opus 5.5 | Phase 01: foundation, config, entry point | Switched with `/model opus`. |
| 2026-12-23 | Claude Opus 5.5 | Phase 02: scraping engine, Daraz + AliExpress adapters | Daraz parser written against a real page. AliExpress API shape unverified. |
| 2026-12-23 | Claude Opus 5.5 | Phase 03: product management | In-memory repository. SQLite comes in Phase 04. |
| 2026-12-23 | Claude Opus 5.5 | Phase 04: database, CLI | Repository contract tests run on both implementations. |
| 2026-12-23 | Claude Opus 5.5 | Phase 05: price comparison engine | Worth a second-model review (see Plan). |
| 2026-12-23 | Claude Opus 5.5 | Phase 06: notifications | Live-tested against ntfy in Docker. Alert rules worth a second-model review. |
| 2026-12-23 | Claude Opus 5.5 | Phase 09: analytics | Statistics checked against the PRD example by hand (incl. least-squares slope). Trend/days-to-target are labelled estimates. |
| 2026-12-23 | Claude Opus 5.5 | Phase 08: Streamlit dashboard | Pages tested headless with Streamlit AppTest; served page checked. Not viewed in a real browser by the model. |
| 2026-12-23 | Claude Opus 5.5 | Phase 11: deployment | Whole stack rehearsed locally in Docker (HTTPS, ntfy permissions, alert path, persistence, restore, SIGTERM, crash restart). Real server, Let's Encrypt and phone not tested by the model. |
| 2026-12-23 | Claude Opus 5.5 | Phase 10: reliability, security | Failure scenarios run end to end with a fake network and a real SQLite file. The new SIGTERM test exposed a race the Phase 07 manual test missed (B-007). Security fixes worth a second-model review. |
| 2026-12-23 | Claude Opus 5.5 | Phase 07: scheduling | Real `price-pulse run` tested (start, lock, SIGTERM). Scheduled live checks unproven until AliExpress keys exist. |

## Plan
- Sonnet 5.5: planning, docs, scaffolding.
- Opus or Fable: development, starting with Phase 01. Switch models with `/model` in Claude Code. Record each switch here.
- Use the strongest model for architecture and tricky logic (price parsing, idempotency, scheduler recovery). A cheaper model is fine for docs and boilerplate.
- Cross-check: have a different model review the diff for critical modules (price engine, notifications).

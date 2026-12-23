# BUGS — ledger of hallucinations, regressions and fixes

Add an entry whenever the AI invents something, a regression appears, or a bug is fixed. Every fixed bug gets a regression test.

| ID | Date | Type | Description | Root cause | Fix / commit | Regression test |
|----|------|------|-------------|------------|--------------|-----------------|
| B-001 | 2026-12-23 | environment | Imports hang, `price_pulse` not found, `pytest` hangs | Repo is in iCloud-synced `~/Documents` with Optimize Mac Storage. Files become `dataless` (2,476 of 2,536 in `.venv`, 94 in `.git`), and the `.pth` gets the `hidden` flag, which Python 3.12 skips. | Worked around 2026-12-23: fresh clone in `~/dev/price-pulse` with a new `.venv` (no hidden or dataless files there). Delete the old folder when ready. | n/a |
| B-002 | 2026-12-23 | edge-case | `\bLKR\b` would not match `LKR250000` | No word boundary between `R` and a digit | Fixed before commit: pattern `\bLKR` | `test_detect_currency[LKR250000-LKR]` |
| B-006 | 2026-12-23 | logic | After "Pause tracking" the page said "Paused." but still showed a Pause button; edits and removals stayed on screen until the next click | Streamlit drew the page before the action changed the database | Phase 08, 44dc358: flash message + `st.rerun()` after every action (D-056) | `test_dashboard.py` pause/edit tests, Selenium walkthrough |
| B-003 | 2026-12-23 | security | Redirects were followed by `requests` without checking the new host: an allowlisted store could bounce us to `169.254.169.254` or localhost (SSRF) | Allowlist checked only the first URL | Phase 10: redirects followed by hand, each hop https + allowlisted, max 3 (D-060) | `test_security.py::test_redirect_*` |
| B-004 | 2026-12-23 | security | A huge or endless response would be read into memory | No size limit | Phase 10: 5 MiB cap via Content-Length and streaming (D-060) | `test_security.py::test_*oversized*` |
| B-005 | 2026-12-23 | security | A product name like `![x](https://evil/p.png)` rendered as an image on the dashboard (tracking pixel), or as formatting/formulas | Store text passed straight into Streamlit Markdown | Phase 10: `md()` escapes it (D-062) | `test_dashboard_shows_hostile_names_as_plain_text` |
| B-007 | 2026-12-23 | logic | `price-pulse run` sometimes failed on `kill`/Ctrl+C: `SchedulerNotRunningError` if the signal came while starting, or a hang (deadlock) | Shutdown ran inside the signal handler; `Event.set()` in a handler can deadlock on a lock the main thread holds | Phase 10: the handler only records the signal; the main loop shuts down (D-061). The Phase 07 manual test had been lucky. | `test_real_scheduler_process_stops_on_sigterm` (30/30 runs), `test_run_forever_stops_cleanly_on_sigterm` |
| B-009 | 2026-12-23 | logic | `restore` accepted a file with our tables but no known schema version; it replaced the live database, then the schema upgrade crashed | `verify` checked integrity and tables, not `user_version` | Phase 11, before commit: verify requires schema v1 to latest, so a bad file is refused before anything changes | `test_restore_refuses_unknown_schema_before_touching_anything` |
| B-010 | 2026-12-23 | regression | The first Docker image failed: `cannot import name '__version__'` | The dependency layer built a placeholder package; setuptools' leftover `build/` folder leaked it into the real install | Phase 11, before commit: delete `build/` with the placeholder | Image smoke test (`price-pulse --help` in the container), deployment.md rehearsal |
| B-008 | 2026-12-23 | edge-case | "Trend per day" value cut off on the Analytics page ("-Rs. 14.82 pe…") | Metric too long for its column | Phase 10: unit shown as "/day" | `test_analytics.py` figure text |

Types: `hallucination` (invented API, selector, package) · `regression` · `edge-case` · `logic` · `scrape-break` (a site changed).

## Known risks to watch
- Plain web addresses in product names still become links on the dashboard (docs/SECURITY.md, known limits).
- **AliExpress API shape is unverified (task 2.8).** Signing, field names (`target_sale_price`, `target_sale_price_currency`) and response nesting come from docs and SDKs, not a live call. The tests use a synthetic response.
- Daraz out-of-stock and missing-price fixtures are *derived* from one real page. Add real ones when you see them.
- Adapters returning a price of 0 or `None` as a valid price.
- Price strings like `Rs. 250,000.00`, `250.000,00` or `LKR250000` parsed wrongly.
- Selectors invented by the AI that don't exist in the real page, so always verify against a real saved fixture.

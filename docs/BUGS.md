# BUGS — ledger of hallucinations, regressions and fixes

Add an entry whenever the AI invents something, a regression appears, or a bug is fixed. Every fixed bug gets a regression test.

| ID | Date | Type | Description | Root cause | Fix / commit | Regression test |
|----|------|------|-------------|------------|--------------|-----------------|
| B-001 | 2026-12-23 | environment | Imports hang, `price_pulse` not found, `pytest` hangs | Repo is in iCloud-synced `~/Documents` with Optimize Mac Storage. Files become `dataless` (2,476 of 2,536 in `.venv`, 94 in `.git`), and the `.pth` gets the `hidden` flag, which Python 3.12 skips. | Worked around 2026-12-23: fresh clone in `~/dev/price-pulse` with a new `.venv` (no hidden or dataless files there). Delete the old folder when ready. | n/a |
| B-002 | 2026-12-23 | edge-case | `\bLKR\b` would not match `LKR250000` | No word boundary between `R` and a digit | Fixed before commit: pattern `\bLKR` | `test_detect_currency[LKR250000-LKR]` |

Types: `hallucination` (invented API, selector, package) · `regression` · `edge-case` · `logic` · `scrape-break` (a site changed).

## Known risks to watch
- **AliExpress API shape is unverified (task 2.8).** Signing, field names (`target_sale_price`, `target_sale_price_currency`) and response nesting come from docs and SDKs, not a live call. The tests use a synthetic response.
- Daraz out-of-stock and missing-price fixtures are *derived* from one real page. Add real ones when you see them.
- Adapters returning a price of 0 or `None` as a valid price.
- Price strings like `Rs. 250,000.00`, `250.000,00` or `LKR250000` parsed wrongly.
- Selectors invented by the AI that don't exist in the real page, so always verify against a real saved fixture.

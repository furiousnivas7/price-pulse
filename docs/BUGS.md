# BUGS — ledger of hallucinations, regressions and fixes

Add an entry whenever the AI invents something, a regression appears, or a bug is fixed. Every fixed bug gets a regression test.

| ID | Date | Type | Description | Root cause | Fix / commit | Regression test |
|----|------|------|-------------|------------|--------------|-----------------|
| _none yet_ | | | | | | |

Types: `hallucination` (invented API, selector, package) · `regression` · `edge-case` · `logic` · `scrape-break` (a site changed).

## Known risks to watch
- Adapters returning a price of 0 or `None` as a valid price.
- Price strings like `Rs. 250,000.00`, `250.000,00` or `LKR250000` parsed wrongly.
- Selectors invented by the AI that don't exist in the real page, so always verify against a real saved fixture.

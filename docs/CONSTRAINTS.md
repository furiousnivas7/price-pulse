# CONSTRAINTS — what AI must never touch or do

## Files and paths (never modify without explicit user approval)
- `LICENSE`
- `.env`, any `*.env`, any secrets (never read, print or commit them)
- `data/*.db`, `*.sqlite*` (user's real price history). Tests use temp DBs only.
- `tests/fixtures/*.html` once approved (saved real pages). Add new fixtures, don't rewrite old ones to make a test pass.
- `docs/CONSTRAINTS.md`, `docs/DEPENDENCIES.md` (the user edits these).
- Git history: no force-push, no `reset --hard`, no `commit --amend` on pushed commits.

## Logic (never do)
- Convert a missing or failed price to `0`, a default, or the last price.
- Fire an alert from a failed or invalid observation.
- Compare prices across different currencies without explicit conversion.
- Use `float` for money.
- Weaken or delete a test to make it pass.
- Add store-specific logic outside that store's adapter.
- Send a notification without recording it in `notifications`.

## Network and security (never do)
- Request a host not on the approved-store allowlist. Reject private, loopback and link-local IPs (SSRF).
- Make HTTP calls without a timeout.
- Evade bot protection, solve CAPTCHAs, rotate IPs, spoof logins, or ignore robots.txt/ToS.
- Hammer a site. Minimum per-host delay applies, and 403/429 means back off.
- Log secrets, tokens, or full ntfy topic URLs.
- Make live network calls in unit tests.

## Process (never do)
- Install packages not listed in DEPENDENCIES.md.
- Refactor whole files outside the current task's scope.
- Claim a phase is complete without passing tests and user verification.
- Commit or push without being asked.

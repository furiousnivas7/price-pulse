# SECURITY — what Price Pulse protects against, and how it is tested

Phase 10 review, 2026-12-23. Each line names the test that proves it. Run them all with `pytest -q`.

## Requests the app makes (SSRF)
| Protection | Where | Test |
|---|---|---|
| Product URLs must be https and on `ALLOWED_HOSTS`; IPs, localhost, credentials in URLs and odd ports are refused | `core/url_validation.py` | `tests/unit/test_url_validation.py` |
| The HTTP client refuses any host not on the allowlist, even if code asks for it | `core/http.py` `_check_url` | `tests/unit/test_http.py` |
| **Redirects are followed by hand:** every hop must be https and allowlisted again, at most 3 hops; `requests` never follows them itself (B-003) | `core/http.py` `_request` | `test_security.py::test_redirect_*` |
| A 303 redirect turns a POST into a GET and drops the form data, so the signed API request isn't re-sent somewhere else | `core/http.py` | `test_303_turns_a_post_into_a_get_without_the_form_data` |
| ntfy never follows redirects; a redirect is a permanent error naming `NTFY_SERVER` | `notifications/ntfy.py` | `test_ntfy_redirect_is_a_permanent_error_not_followed` |
| Every request has a timeout | `core/http.py`, `notifications/ntfy.py` | `test_http.py`, `test_ntfy_client.py` |

## Untrusted data coming back
| Protection | Where | Test |
|---|---|---|
| Responses are capped at 5 MiB, checked against Content-Length and while streaming (B-004) | `core/http.py` `_read_capped` | `test_security.py::test_*oversized*` |
| Error bodies (403/429/5xx) are never read | `core/http.py` | `test_error_bodies_are_never_read` |
| Saved-page uploads are capped at 5 MB | `.streamlit/config.toml`, `cli.py` | `test_dashboard.py` |
| Product names, groups and error text from stores are escaped before Streamlit renders Markdown, so they can't show images, formatting or formulas (B-005) | `dashboard/streamlit_app.py` `md()` | `test_dashboard_shows_hostile_names_as_plain_text` |
| SQL is always parameterised | `database/repositories.py` | code review |
| A missing or unparseable price is an error, never 0 | adapters, `core/models.py` | `test_failure_scenarios.py`, adapter tests |

## Secrets
| Protection | Where | Test |
|---|---|---|
| Secrets come only from environment variables; `.env` is git-ignored | `config.py`, `.gitignore` | `test_config.py` |
| Settings never print secret values (`repr`/`str`) | `config.py` | `test_settings_repr_hides_secrets` |
| The API key, API secret, ntfy token and ntfy topic never appear in logs (DEBUG level) or in any database table, even when requests fail | logging and error messages log the host only | `test_secrets_never_reach_logs_or_the_database` |
| The dashboard shows secrets as "set (hidden)" | `dashboard/queries.py` | `test_dashboard.py`, Selenium check "the ntfy topic is not shown" |
| The dashboard listens on 127.0.0.1 only (there is no login yet) | `cli.py`, `.streamlit/config.toml` | `test_dashboard.py` |

## Known limits (accepted for now)
- **Plain web addresses still become links on the dashboard.** Streamlit links `www.example.com` even when escaped. A hostile product name could therefore show a clickable link, but not an image or anything that loads by itself. Phase 11/Flask can render names as plain text.
- **No login on the dashboard.** It must not be exposed to the internet as it is. Phase 11 puts it behind the reverse proxy with authentication, or keeps it private (SSH tunnel).
- **Store pages are trusted to be what they claim.** A saved Daraz page is parsed as given; it is your own upload.
- **The AliExpress API is unverified live** (task 2.8).

## Before deploying (Phase 11)
- [ ] `NTFY_SERVER` is https with a token (D-009); the ntfy topic is not guessable.
- [ ] The dashboard is behind authentication or not public.
- [ ] `.env` on the server is readable by the app user only (`chmod 600`).
- [ ] Backups of the SQLite file don't land in a public place.

# ENV.template — every secret and setting, in plain English

Copy `.env.example` to `.env` (git-ignored). Never commit `.env`. Never paste real values into chat or logs.

| Variable | Required | Example | What it is |
|----------|----------|---------|-----------|
| `NTFY_SERVER` | yes (P06) | `https://ntfy.example.com` | URL of your self-hosted ntfy server. Use HTTPS in production. |
| `NTFY_TOPIC` | yes (P06) | `pp-x8k2q9...` | Your private channel name. Make it long and random, and protect it with auth on the server. |
| `NTFY_TOKEN` | yes in production | `tk_...` | Access token for the self-hosted server (auth enabled). |
| `DATABASE_PATH` | no | `data/price_pulse.db` | SQLite file location. |
| `LOG_LEVEL` | no | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. |
| `USER_AGENT` | no | `PricePulse/0.1 (personal project)` | Honest identifier sent with requests. |
| `REQUEST_TIMEOUT_SECONDS` | no | `15` | Per-request timeout. |
| `MIN_REQUEST_DELAY_SECONDS` | no | `5` | Minimum gap between requests to the same host. |
| `ALLOWED_HOSTS` | yes (P02) | `www.daraz.lk,www.aliexpress.com` | Comma-separated store allowlist (SSRF protection). |
| `DEFAULT_CURRENCY` | no | `LKR` | v1 supports LKR only. |

## `.env.example` (to be created in Phase 01 with placeholders only)
```
NTFY_SERVER=http://localhost:8080
NTFY_TOPIC=change-me-to-a-long-random-string
DATABASE_PATH=data/price_pulse.db
LOG_LEVEL=INFO
```

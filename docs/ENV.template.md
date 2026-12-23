# ENV.template — every secret and setting, in plain English

Copy `.env.example` to `.env` (git-ignored). Never commit `.env`. Never paste real values into chat or logs.

| Variable | Required | Example | What it is |
|----------|----------|---------|-----------|
| `NTFY_SERVER` | yes (P06) | `https://ntfy.example.com` | URL of your self-hosted ntfy server. Use HTTPS in production. |
| `NTFY_TOPIC` | yes (P06) | `pp-x8k2q9...` | Your private channel name: letters, digits, `-` and `_`, max 64. Make it long and random. Hidden from logs. Without it, alerts are off. |
| `NTFY_TOKEN` | yes in production | `tk_...` | Access token for the self-hosted server (auth enabled). Refused over plain http, except to localhost or a one-word Docker service name like `http://ntfy` (D-065). |
| `NOTIFY_COOLDOWN_HOURS` | no | `24` | Minimum time between two alerts for the same product (0 = no cooldown). |
| `NOTIFY_MAX_ATTEMPTS` | no | `3` | Delivery attempts per round (2s, 4s, … backoff). Hard cap of 10 in total. |
| `DATABASE_PATH` | no | `data/price_pulse.db` | SQLite file location. |
| `SCHEDULER_TICK_MINUTES` | no | `5` | How often `price-pulse run` looks for due products (1–60). Each product still waits its own interval. |
| `MAX_CHECKS_PER_TICK` | no | `20` | Most products checked in one round (1–500), so a backlog is spread out. |
| `LOG_LEVEL` | no | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. |
| `USER_AGENT` | no | `PricePulse/0.1 (personal project)` | Honest identifier sent with requests. |
| `REQUEST_TIMEOUT_SECONDS` | no | `15` | Per-request timeout. |
| `MIN_REQUEST_DELAY_SECONDS` | no | `5` | Minimum gap between requests to the same host. |
| `ALLOWED_HOSTS` | no | `www.daraz.lk,daraz.lk,www.aliexpress.com,aliexpress.com,m.aliexpress.com` | Comma-separated store allowlist (SSRF protection). The default is the list shown. |
| `ALIEXPRESS_APP_KEY` | for AliExpress | `5xxxxxx` | App key from the AliExpress Open Platform (affiliate app). Secret: never commit or log it. |
| `ALIEXPRESS_APP_SECRET` | for AliExpress | `abc...` | App secret used to sign API requests. Secret. |
| `ALIEXPRESS_TRACKING_ID` | no | `pricepulse` | Your affiliate tracking id, if the API asks for one. |
| `ALIEXPRESS_API_URL` | no | `https://api-sg.aliexpress.com/sync` | API gateway. Must be https. |
| `DEFAULT_CURRENCY` | no | `LKR` | Must be LKR. AliExpress prices come back in USD (D-016). |
| `BACKUP_KEEP` | no | `7` | Daily backups kept while `price-pulse run` runs (03:00 Sri Lanka time). `0` turns the daily backup off. |
| `BACKUP_DIR` | no | `data/backups` | Where backups go. Default: a `backups` folder next to the database. |

### Server only (`deploy/.env`, Phase 11)
| Variable | Required | Example | What it is |
|----------|----------|---------|-----------|
| `DOMAIN` | yes | `yourname.duckdns.org` | Public name for ntfy; Caddy gets its HTTPS certificate. |
| `NTFY_UPSTREAM_BASE_URL` | iPhone only | `https://ntfy.sh` | Lets iOS get instant notifications from a self-hosted server. Empty for Android. |
| `HTTP_PORT` / `HTTPS_PORT` | no | `80` / `443` | Only change for local testing. |
| `DASHBOARD_PORT` | no | `8501` | Port on the server's 127.0.0.1 for the SSH tunnel. |

`NTFY_SERVER` and `DATABASE_PATH` are set by `deploy/docker-compose.yml`; don't put them in `deploy/.env`.

## `.env.example` (to be created in Phase 01 with placeholders only)
```
NTFY_SERVER=http://localhost:8080
NTFY_TOPIC=change-me-to-a-long-random-string
DATABASE_PATH=data/price_pulse.db
LOG_LEVEL=INFO
```

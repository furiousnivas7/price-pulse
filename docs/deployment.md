# Deployment: DigitalOcean + DuckDNS + Docker

Price Pulse runs on one small cloud server as four Docker containers:

```
Phone (ntfy app) --https--> Caddy (443) --> ntfy          (login required)
                                               ^
                                               | private Docker network, token
app (scheduler: checks, alerts, daily backup) -+
dashboard (Streamlit) <-- SSH tunnel from your Mac only
        app + dashboard share the "app-data" volume: price_pulse.db, backups
```

- **app** runs `price-pulse run`: checks due products, sends alerts, and backs up the database every day at 03:00 Sri Lanka time.
- **dashboard** is published on the server's `127.0.0.1` only. It has no login, so you reach it through an SSH tunnel.
- **ntfy** is your notification server. Nobody can read or post without logging in.
- **caddy** gives ntfy HTTPS with a free Let's Encrypt certificate and renews it by itself.

Everything below was rehearsed on a Mac with the same files (see "What was tested" at the end). Steps 1-3 need your accounts; the rest are commands to copy.

Commands to run **on your Mac** and **on the server** are labelled. Replace `SERVER_IP` and `yourname` with your values.

---

## 1. Before you start (on your Mac)
- A DigitalOcean account. Students: check the GitHub Student Developer Pack for credit first.
- The **ntfy** app on your phone (Android or iPhone).
- An SSH key. Check for one:
  ```bash
  ls ~/.ssh/id_ed25519.pub
  ```
  If it says "No such file", create one (press Enter for the default location, and choose a passphrase):
  ```bash
  ssh-keygen -t ed25519
  ```
  Show it, to paste into DigitalOcean in step 2:
  ```bash
  cat ~/.ssh/id_ed25519.pub
  ```

## 2. Create the server (DigitalOcean website)
1. **Create → Droplets.**
2. Region: **Bangalore (BLR1)** or **Singapore (SGP1)**, the closest to Sri Lanka.
3. Image: **Ubuntu 24.04 (LTS) x64**.
4. Size: **Basic → Regular → 1 GB / 1 CPU** (about US$6/month).
5. Authentication: **SSH Key → New SSH Key**, paste the key from step 1.
6. Hostname: `price-pulse`. Create, then copy the **IPv4 address**: that is your `SERVER_IP`.
7. **Networking → Firewalls → Create Firewall**, inbound rules:
   - SSH, TCP 22
   - HTTP, TCP 80 (Let's Encrypt needs it to issue the certificate)
   - HTTPS, TCP 443
   - Custom, UDP 443 (HTTP/3, optional)

   Apply it to the `price-pulse` droplet. Do **not** open 8501: the dashboard goes through SSH.

## 3. Get a free name (duckdns.org)
1. Sign in at https://www.duckdns.org (GitHub or Google login).
2. Add a subdomain, e.g. `yourname` → `yourname.duckdns.org`.
3. Put `SERVER_IP` in its **current ip** box and click **update ip**.

The droplet's IP doesn't change, so this is a one-time step. Check it from your Mac (it should print `SERVER_IP`; it can take a few minutes):
```bash
dig +short yourname.duckdns.org
```

## 4. Prepare the server
On your Mac, log in:
```bash
ssh root@SERVER_IP
```
On the server, update it, install Docker (Docker's official install script) and add 1 GB of swap (the 1 GB droplet needs it to build the image):
```bash
apt update && apt -y upgrade
curl -fsSL https://get.docker.com | sh
fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```
Create a normal user for day-to-day work, allowed to use Docker and sudo, with your SSH key:
```bash
adduser --gecos "" deploy
usermod -aG sudo,docker deploy
rsync --archive --chown=deploy:deploy ~/.ssh /home/deploy
```
In a **new Mac terminal**, check that the new user works before going on:
```bash
ssh deploy@SERVER_IP
```
Only once that works, turn off root and password logins (on the server, as `deploy`):
```bash
sudo sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin no/; s/^#\?PasswordAuthentication .*/PasswordAuthentication no/' /etc/ssh/sshd_config
sudo systemctl restart ssh
```
Ubuntu installs security updates by itself (unattended-upgrades is on by default).

## 5. Get Price Pulse and configure it (server, as `deploy`)
```bash
git clone https://github.com/furiousnivas7/price-pulse.git
cd price-pulse/deploy
cp env.production.example .env
chmod 600 .env
openssl rand -hex 16
```
The last command prints a random string: use it for the topic, e.g. `NTFY_TOPIC=pp-<that string>`. Edit the file:
```bash
nano .env
```
Set at least:
- `DOMAIN=yourname.duckdns.org`
- `NTFY_TOPIC=pp-...` (the random one)
- `NTFY_UPSTREAM_BASE_URL=https://ntfy.sh` **only if you use an iPhone** (Apple push needs it); leave it empty for Android.

Leave `NTFY_TOKEN` empty for now. Save with Ctrl+O, Enter, Ctrl+X.

## 6. Start ntfy with HTTPS and create the logins
```bash
docker compose up -d ntfy caddy
curl https://yourname.duckdns.org/v1/health
```
It should print `{"healthy":true,...}`. If not, see Troubleshooting.

Create two ntfy users. Each asks for a password: choose strong ones. `pricepulse` is for the app (can only send); `phone` is for your phone (can only read). Use your real topic in place of `pp-...`:
```bash
docker compose exec ntfy ntfy user add pricepulse
docker compose exec ntfy ntfy user add phone
docker compose exec ntfy ntfy access pricepulse pp-... write-only
docker compose exec ntfy ntfy access phone pp-... read-only
docker compose exec ntfy ntfy token add --label=price-pulse-app pricepulse
```
The last command prints a token starting with `tk_`. Put it in `.env` as `NTFY_TOKEN=tk_...`:
```bash
nano .env
```

## 7. Start everything
```bash
docker compose up -d --build
docker compose ps
```
The first build takes a few minutes. After about a minute, `docker compose ps` shows all four services as `running`, with `app` and `dashboard` `(healthy)`.

## 8. Connect your phone
In the ntfy app:
1. Settings → **Manage users** (iPhone: Settings → Users) → add server `https://yourname.duckdns.org`, user `phone` and its password.
2. **Subscribe to topic** → your topic, and choose "Use another server": `https://yourname.duckdns.org`.

Send a test from the server:
```bash
docker compose exec app price-pulse notify-test
```
The notification should arrive within seconds.

## 9. Use the dashboard (SSH tunnel)
On your Mac, keep this running in a terminal:
```bash
ssh -N -L 8501:127.0.0.1:8501 deploy@SERVER_IP
```
Then open http://localhost:8501. Close the tunnel with Ctrl+C. Add Daraz products from here: upload the saved page on "Add product".

The CLI works too, on the server:
```bash
docker compose exec app price-pulse list
docker compose exec app price-pulse due
```

## 10. Everyday operations (server, in `~/price-pulse/deploy`)
| What | Command |
|---|---|
| Status and health | `docker compose ps` |
| Live logs | `docker compose logs -f app` |
| Health check by hand | `docker compose exec app price-pulse health --scheduler` |
| Restart one service | `docker compose restart app` |
| Stop everything (data kept) | `docker compose down` |
| Start again | `docker compose up -d` |

**Never run `docker compose down -v`**: `-v` deletes the volumes, which hold your database and backups.

The containers restart by themselves if they crash, and Docker starts them again after a server reboot. Logs are capped at 3 x 10 MB per service.

## 11. Backups
- Automatic: every day at 03:00 Sri Lanka time, into `/data/backups` in the `app-data` volume. Each one is checked with SQLite's integrity check. The newest 7 are kept (`BACKUP_KEEP`).
- By hand:
  ```bash
  docker compose exec app price-pulse backup
  docker compose exec app price-pulse backup --list
  ```
- **A copy off the server** (a backup on the same server doesn't survive losing the server). On your Mac, this saves the newest backup into your home folder:
  ```bash
  ssh deploy@SERVER_IP "cd price-pulse/deploy && docker compose exec -T app sh -c 'cat \$(ls -1 /data/backups/*.db | tail -1)'" > ~/price-pulse-backup-$(date +%F).db
  ```
  Do it every week or so, and before updates.

## 12. Restore a backup
On the server:
```bash
docker compose stop app
docker compose run --rm --no-deps app price-pulse backup --list
docker compose run --rm --no-deps app price-pulse restore /data/backups/price_pulse-YYYYMMDD-HHMMSS.db
docker compose start app
```
`restore` checks the backup first, saves the current database as `price_pulse.before-restore-<time>.db`, then replaces it. It refuses while the scheduler runs. An older backup is upgraded to the current schema automatically.

To restore a copy from your Mac, send it up first (on your Mac):
```bash
scp ~/price-pulse-backup-2026-12-30.db deploy@SERVER_IP:
```
Then on the server, while the app is still running, copy it into the volume; then restore it with the commands above:
```bash
docker compose cp ~/price-pulse-backup-2026-12-30.db app:/data/backups/price_pulse-20261230-000000.db
```

## 13. Update to a new version
```bash
docker compose exec app price-pulse backup
git pull
docker compose up -d --build
docker compose ps
```
To go back: `git checkout <previous commit>` and `docker compose up -d --build`. If the new version had upgraded the database schema, the old one refuses to open it: restore the backup you took before updating (step 12).

## 14. Check that it survives a reboot (once)
```bash
sudo reboot
```
Wait a minute, log in again, and run `docker compose ps` in `~/price-pulse/deploy`: all four services should be up, with the same products.

## Troubleshooting
| Symptom | Likely cause |
|---|---|
| `curl https://yourname.duckdns.org/...` fails, Caddy logs mention ACME or a challenge | DuckDNS doesn't point at `SERVER_IP` yet, or port 80/443 isn't open in the firewall. Check `dig +short yourname.duckdns.org`, then `docker compose restart caddy`. |
| `app` is `unhealthy` | `docker compose logs app`. "no scheduler heartbeat" or "heartbeat ... old" means the scheduler is stuck or stopped: `docker compose restart app`. |
| `app` keeps restarting | A setting in `.env` is wrong; the log line says which (`docker compose logs app`). |
| `notify-test` fails with 403 | The token or topic in `.env` doesn't match step 6, or `pricepulse` lacks write access to that topic. |
| The phone gets nothing | Check the server address and the `phone` login in the app; iPhone needs `NTFY_UPSTREAM_BASE_URL=https://ntfy.sh` (then `docker compose up -d ntfy`). |
| Build stops with "Killed" | Out of memory: add the swap file (step 4). |

## What was tested (on a Mac, Docker 29, Compose v5, 2026-12-23)
With `DOMAIN=localhost` (Caddy's local certificate) and the same compose file:
- All four services reached running/healthy; the dashboard answered only on 127.0.0.1, and ntfy had no public port.
- HTTPS through Caddy; http redirected to https; security headers set.
- ntfy: anonymous read and post refused (403), `phone` could read but not post, and no other topic.
- Alert path: a product added in the container reached its target; the alert went app → ntfy over the private network with the token, and the `phone` login received it over HTTPS.
- `docker compose down` then `up`: products, prices and alerts were still there.
- `docker compose stop app`: "received SIGTERM ... scheduler stopped", exit code 0.
- Backup made and verified; a deleted product came back with `restore`; restore refused while the scheduler ran.
- A crashing app (bad setting) was restarted automatically; after fixing the setting it came back healthy.

Not tested yet: Let's Encrypt with your real DuckDNS name, the reboot check, and the phone app. Those are the steps above on the real server.

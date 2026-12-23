"""Application configuration loaded from environment variables.

Values come from the process environment only. To use a local .env file in
development, export it first:  set -a; source .env; set +a
(python-dotenv is still pending approval in docs/DEPENDENCIES.md.)
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


class ConfigError(ValueError):
    """Raised when a configuration value is missing or invalid."""


def _get_int(env: dict[str, str], name: str, default: int, minimum: int = 1, maximum: int | None = None) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{name} must be <= {maximum}, got {value}")
    return value


def _get_hosts(env: dict[str, str], name: str) -> tuple[str, ...]:
    raw = env.get(name, "")
    return tuple(h.strip().lower() for h in raw.split(",") if h.strip())


_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = (
    "www.daraz.lk",
    "daraz.lk",
    "www.aliexpress.com",
    "aliexpress.com",
    "m.aliexpress.com",
)
DEFAULT_ALIEXPRESS_API_URL = "https://api-sg.aliexpress.com/sync"
_NTFY_TOPIC = re.compile(r"^[-_A-Za-z0-9]{1,64}$")
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _private_ntfy_host(host: str) -> bool:
    """localhost, or a one-word name like `ntfy`: a container on the private Docker network.

    The token then never leaves the server (D-065). Anything with a dot must use https.
    """
    return host in _LOCAL_HOSTS or "." not in host


@dataclass(frozen=True)
class Settings:
    ntfy_server: str = "http://localhost:8080"
    ntfy_topic: str = field(default="", repr=False)  # acts like a password: never shown in repr/logs
    ntfy_token: str = field(default="", repr=False)  # secret: never shown in repr/logs
    notify_cooldown_hours: int = 24
    notify_max_attempts: int = 3
    scheduler_tick_minutes: int = 5
    max_checks_per_tick: int = 20
    database_path: Path = Path("data/price_pulse.db")
    log_level: str = "INFO"
    user_agent: str = "PricePulse/0.1 (personal project)"
    request_timeout_seconds: int = 15
    min_request_delay_seconds: int = 5
    allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS
    default_currency: str = "LKR"
    aliexpress_api_url: str = DEFAULT_ALIEXPRESS_API_URL
    aliexpress_app_key: str = field(default="", repr=False)
    aliexpress_app_secret: str = field(default="", repr=False)
    aliexpress_tracking_id: str = field(default="", repr=False)
    backup_dir: Path | None = None  # None: <database folder>/backups
    backup_keep: int = 7  # daily backups to keep; 0 turns the scheduler's backup job off

    @property
    def aliexpress_configured(self) -> bool:
        return bool(self.aliexpress_app_key and self.aliexpress_app_secret)

    @property
    def notifications_configured(self) -> bool:
        return bool(self.ntfy_server and self.ntfy_topic)


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """Build Settings from an environment mapping (defaults to os.environ)."""
    env = dict(os.environ) if env is None else env
    defaults = Settings()

    log_level = env.get("LOG_LEVEL", defaults.log_level).strip().upper()
    if log_level not in _LOG_LEVELS:
        raise ConfigError(f"LOG_LEVEL must be one of {sorted(_LOG_LEVELS)}, got {log_level!r}")

    currency = env.get("DEFAULT_CURRENCY", defaults.default_currency).strip().upper()
    if currency != "LKR":
        raise ConfigError("DEFAULT_CURRENCY must be LKR (see docs/DECISIONS.md D-008)")

    api_url = env.get("ALIEXPRESS_API_URL", "").strip() or defaults.aliexpress_api_url
    if urlsplit(api_url).scheme != "https":
        raise ConfigError("ALIEXPRESS_API_URL must use https")

    hosts = _get_hosts(env, "ALLOWED_HOSTS") or defaults.allowed_hosts

    ntfy_server = env.get("NTFY_SERVER", defaults.ntfy_server).strip().rstrip("/")
    ntfy_topic = env.get("NTFY_TOPIC", "").strip()
    ntfy_token = env.get("NTFY_TOKEN", "").strip()
    server = urlsplit(ntfy_server)
    if server.scheme not in {"http", "https"} or not server.hostname:
        raise ConfigError("NTFY_SERVER must be an http(s) URL, e.g. https://ntfy.example.com")
    if server.scheme == "http" and ntfy_token and not _private_ntfy_host(server.hostname):
        raise ConfigError("NTFY_SERVER must use https when NTFY_TOKEN is set (the token would travel in clear text)")
    if ntfy_topic and not _NTFY_TOPIC.match(ntfy_topic):
        raise ConfigError("NTFY_TOPIC may only contain letters, digits, '-' and '_' (max 64)")

    return Settings(
        ntfy_server=ntfy_server,
        ntfy_topic=ntfy_topic,
        ntfy_token=ntfy_token,
        notify_cooldown_hours=_get_int(env, "NOTIFY_COOLDOWN_HOURS", defaults.notify_cooldown_hours, minimum=0),
        notify_max_attempts=_get_int(env, "NOTIFY_MAX_ATTEMPTS", defaults.notify_max_attempts),
        scheduler_tick_minutes=_get_int(env, "SCHEDULER_TICK_MINUTES", defaults.scheduler_tick_minutes, maximum=60),
        max_checks_per_tick=_get_int(env, "MAX_CHECKS_PER_TICK", defaults.max_checks_per_tick, maximum=500),
        database_path=Path(env.get("DATABASE_PATH", "").strip() or defaults.database_path),
        log_level=log_level,
        user_agent=env.get("USER_AGENT", "").strip() or defaults.user_agent,
        request_timeout_seconds=_get_int(env, "REQUEST_TIMEOUT_SECONDS", defaults.request_timeout_seconds),
        min_request_delay_seconds=_get_int(
            env, "MIN_REQUEST_DELAY_SECONDS", defaults.min_request_delay_seconds, minimum=0
        ),
        allowed_hosts=hosts,
        default_currency=currency,
        aliexpress_api_url=api_url,
        aliexpress_app_key=env.get("ALIEXPRESS_APP_KEY", "").strip(),
        aliexpress_app_secret=env.get("ALIEXPRESS_APP_SECRET", "").strip(),
        aliexpress_tracking_id=env.get("ALIEXPRESS_TRACKING_ID", "").strip(),
        backup_dir=Path(env["BACKUP_DIR"].strip()) if env.get("BACKUP_DIR", "").strip() else None,
        backup_keep=_get_int(env, "BACKUP_KEEP", defaults.backup_keep, minimum=0, maximum=365),
    )

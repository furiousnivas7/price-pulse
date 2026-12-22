"""Application configuration loaded from environment variables.

Values come from the process environment only. To use a local .env file in
development, export it first:  set -a; source .env; set +a
(python-dotenv is still pending approval in docs/DEPENDENCIES.md.)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


class ConfigError(ValueError):
    """Raised when a configuration value is missing or invalid."""


def _get_int(env: dict[str, str], name: str, default: int, minimum: int = 1) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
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


@dataclass(frozen=True)
class Settings:
    ntfy_server: str = "http://localhost:8080"
    ntfy_topic: str = ""
    ntfy_token: str = field(default="", repr=False)  # secret: never shown in repr/logs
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

    @property
    def aliexpress_configured(self) -> bool:
        return bool(self.aliexpress_app_key and self.aliexpress_app_secret)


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

    return Settings(
        ntfy_server=env.get("NTFY_SERVER", defaults.ntfy_server).strip().rstrip("/"),
        ntfy_topic=env.get("NTFY_TOPIC", "").strip(),
        ntfy_token=env.get("NTFY_TOKEN", "").strip(),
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
    )

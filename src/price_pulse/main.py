"""Price Pulse application entry point."""

from __future__ import annotations

import sys

from price_pulse import __version__
from price_pulse.config import ConfigError, Settings, load_settings


def render_banner(settings: Settings) -> str:
    line = "=" * 40
    return "\n".join(
        [
            line,
            "          PRICE PULSE",
            "  Multi-Store Price Monitoring System",
            line,
            f"Version: {__version__}",
            "Application initialized successfully.",
            f"Allowed stores: {', '.join(settings.allowed_hosts)}",
            f"Currency: {settings.default_currency}",
            "Website adapters:",
            "  - daraz: saved pages only (live fetching disabled)",
            "  - aliexpress: official API "
            + ("(keys configured)" if settings.aliexpress_configured else "(keys missing)"),
            "Database: Not initialized yet.",
            "Notifications: Not configured yet.",
        ]
    )


def main() -> int:
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    print(render_banner(settings))
    return 0


if __name__ == "__main__":
    sys.exit(main())

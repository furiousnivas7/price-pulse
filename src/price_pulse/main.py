"""Price Pulse application entry point."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from price_pulse import __version__
from price_pulse.config import Settings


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
            f"Database: {settings.database_path}",
            f"Scheduler: every {settings.scheduler_tick_minutes} min ('price-pulse run')",
            "Notifications: "
            + (f"ntfy at {settings.ntfy_server}" if settings.notifications_configured else "not configured (set NTFY_TOPIC)"),
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    from price_pulse.cli import run

    return run(argv)


if __name__ == "__main__":
    sys.exit(main())

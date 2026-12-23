"""Logging configuration: timestamps, levels, and no secrets.

Logs go to stderr so Docker/systemd capture them (Phase 11). Modules log
product ids and hosts, never URLs with query strings, tokens or topics.
"""

from __future__ import annotations

import logging

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(level=level, format=FORMAT, force=True)
    # APScheduler logs every job start/finish at INFO; keep that for DEBUG only.
    logging.getLogger("apscheduler").setLevel(logging.DEBUG if level == "DEBUG" else logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

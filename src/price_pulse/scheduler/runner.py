"""Run the monitor on a schedule with APScheduler.

Overlap protection, three layers:
1. A lock file next to the database: a second `price-pulse run` exits at once.
2. A single worker thread: the monitor job and the alert-retry job never run
   at the same time, so they never share the SQLite connection concurrently.
3. max_instances=1 + coalesce=True: a slow tick is never started twice, and
   missed ticks (laptop asleep) collapse into one run.
"""

from __future__ import annotations

import fcntl
import logging
import os
import signal
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.schedulers.base import BaseScheduler
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from price_pulse.core.exceptions import PricePulseError
from price_pulse.notifications.service import NotificationService
from price_pulse.scheduler.health import write_heartbeat
from price_pulse.scheduler.worker import MonitorWorker

logger = logging.getLogger(__name__)

MONITOR_JOB = "monitor"
RETRY_ALERTS_JOB = "retry-alerts"
BACKUP_JOB = "backup"
RETRY_ALERTS_MINUTES = 30


class AlreadyRunningError(PricePulseError):
    """Another Price Pulse scheduler is already running on this database."""


@contextmanager
def single_instance_lock(database_path: str | Path) -> Iterator[None]:
    """Hold an exclusive lock on <database>.lock while running."""
    if str(database_path) == ":memory:":
        yield
        return
    lock_path = Path(f"{database_path}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle: IO[str] = open(lock_path, "a+")  # noqa: SIM115 - held for the whole run
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AlreadyRunningError(
                f"another Price Pulse scheduler is already running (lock: {lock_path})"
            ) from None
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        yield
    finally:
        handle.close()  # releases the lock


STOP_POLL_SECONDS = 0.2


def _safe(job: Callable[[], object], name: str) -> Callable[[], None]:
    def run() -> None:
        try:
            job()
        except Exception:
            logger.exception("job %s failed", name)

    return run


def retry_alerts(notifier: NotificationService) -> None:
    if not notifier.configured:
        return
    results = notifier.retry_undelivered()
    if results:
        sent = sum(1 for n in results if n.sent_at is not None)
        logger.info("retried %d alert(s), %d delivered", len(results), sent)


def build_scheduler(
    worker: MonitorWorker,
    notifier: NotificationService,
    *,
    tick_minutes: int,
    scheduler_cls: type[BaseScheduler] = BlockingScheduler,
    database_path: str | Path | None = None,
    backup: Callable[[], object] | None = None,
) -> BaseScheduler:
    """database_path: write a heartbeat after every tick (for `price-pulse health`).
    backup: run once a day at 03:00 Sri Lanka time (21:30 UTC), on the same single
    worker thread, so it never overlaps a check."""
    no_overlap = {"max_instances": 1, "coalesce": True, "misfire_grace_time": tick_minutes * 60}
    scheduler = scheduler_cls(
        executors={"default": ThreadPoolExecutor(max_workers=1)},
        job_defaults=no_overlap,
        timezone=UTC,
    )
    def tick() -> None:
        try:
            worker.run_due()
        finally:
            if database_path is not None:
                write_heartbeat(database_path)  # even after a failed tick: the scheduler is alive

    scheduler.add_job(
        _safe(tick, MONITOR_JOB),
        IntervalTrigger(minutes=tick_minutes, timezone=UTC),
        id=MONITOR_JOB,
        name="check due products",
        next_run_time=datetime.now(UTC),  # first tick right away: catches up after a restart
        **no_overlap,
    )
    scheduler.add_job(
        _safe(lambda: retry_alerts(notifier), RETRY_ALERTS_JOB),
        IntervalTrigger(minutes=RETRY_ALERTS_MINUTES, timezone=UTC),
        id=RETRY_ALERTS_JOB,
        name="retry undelivered alerts",
        **no_overlap,
    )
    if backup is not None:
        scheduler.add_job(
            _safe(backup, BACKUP_JOB),
            CronTrigger(hour=21, minute=30, timezone=UTC),
            id=BACKUP_JOB,
            name="daily database backup",
            **{**no_overlap, "misfire_grace_time": 6 * 3600},
        )
    return scheduler


def run_forever(
    worker: MonitorWorker,
    notifier: NotificationService,
    *,
    database_path: str | Path,
    tick_minutes: int,
    backup: Callable[[], object] | None = None,
) -> None:
    """Block until Ctrl+C or SIGTERM. Finishes the current job before exiting.

    The signal handler only records the signal; the main loop does the shutdown and
    the logging (B-007). A signal can arrive at any moment: while the scheduler is
    still starting (shutting down from the handler then raised SchedulerNotRunningError),
    or while the main thread holds a lock (a handler that takes a lock, like
    threading.Event.set, can then deadlock). A plain list append takes no lock.
    """
    with single_instance_lock(database_path):
        scheduler = build_scheduler(
            worker, notifier, tick_minutes=tick_minutes, scheduler_cls=BackgroundScheduler,
            database_path=database_path, backup=backup,
        )
        received: list[int] = []

        def stop(signum: int, _frame: object) -> None:
            received.append(signum)

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        write_heartbeat(database_path)
        scheduler.start()  # jobs run on the scheduler's single worker thread
        logger.info("scheduler started: checking due products every %d min", tick_minutes)
        while not received:
            time.sleep(STOP_POLL_SECONDS)
        logger.info("received %s, finishing the current job and stopping", signal.Signals(received[0]).name)
        scheduler.shutdown(wait=True)  # let the product being checked finish
        logger.info("scheduler stopped")

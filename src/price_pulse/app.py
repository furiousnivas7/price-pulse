"""Build the application objects from settings (composition root)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from price_pulse.adapters import ScraperManager, build_scraper_manager
from price_pulse.config import Settings
from price_pulse.core.monitor import Monitor
from price_pulse.core.product_service import ProductService
from price_pulse.database import (
    Database,
    SqliteNotificationRepository,
    SqlitePriceHistoryRepository,
    SqliteProductRepository,
    SqliteScheduleRepository,
    connect,
    migrate,
)
from price_pulse.notifications import NotificationService, NtfyClient
from price_pulse.scheduler.worker import MonitorWorker


@dataclass
class App:
    db: Database
    manager: ScraperManager
    products: ProductService
    notifications: SqliteNotificationRepository
    notifier: NotificationService
    monitor: Monitor
    schedule: SqliteScheduleRepository
    worker: MonitorWorker
    database_path: str

    def close(self) -> None:
        self.db.close()


def build_ntfy_client(settings: Settings) -> NtfyClient | None:
    if not settings.notifications_configured:
        return None
    return NtfyClient(
        server=settings.ntfy_server,
        topic=settings.ntfy_topic,
        token=settings.ntfy_token,
        timeout_seconds=settings.request_timeout_seconds,
        user_agent=settings.user_agent,
    )


def build_app(
    settings: Settings,
    *,
    database_path: str | Path | None = None,
    manager: ScraperManager | None = None,
    ntfy: NtfyClient | None = None,
) -> App:
    path = database_path if database_path is not None else settings.database_path
    db = connect(path)
    migrate(db)
    manager = manager or build_scraper_manager(settings)
    service = ProductService(
        manager,
        SqliteProductRepository(db),
        history=SqlitePriceHistoryRepository(db),
        transaction=db.transaction,
    )
    notifications = SqliteNotificationRepository(db)
    notifier = NotificationService(
        notifications,
        ntfy if ntfy is not None else build_ntfy_client(settings),
        cooldown_hours=settings.notify_cooldown_hours,
        max_attempts=settings.notify_max_attempts,
    )
    schedule = SqliteScheduleRepository(db)
    monitor = Monitor(service, notifier, schedule)
    return App(
        db=db,
        manager=manager,
        products=service,
        notifications=notifications,
        notifier=notifier,
        monitor=monitor,
        schedule=schedule,
        worker=MonitorWorker(monitor, schedule, manager, max_checks_per_tick=settings.max_checks_per_tick),
        database_path=str(path),
    )

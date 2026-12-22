"""Build the application objects from settings (composition root)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from price_pulse.adapters import ScraperManager, build_scraper_manager
from price_pulse.config import Settings
from price_pulse.core.product_service import ProductService
from price_pulse.database import (
    Database,
    SqliteNotificationRepository,
    SqlitePriceHistoryRepository,
    SqliteProductRepository,
    connect,
    migrate,
)


@dataclass
class App:
    db: Database
    manager: ScraperManager
    products: ProductService
    notifications: SqliteNotificationRepository

    def close(self) -> None:
        self.db.close()


def build_app(settings: Settings, *, database_path: str | Path | None = None, manager: ScraperManager | None = None) -> App:
    db = connect(database_path if database_path is not None else settings.database_path)
    migrate(db)
    manager = manager or build_scraper_manager(settings)
    service = ProductService(
        manager,
        SqliteProductRepository(db),
        history=SqlitePriceHistoryRepository(db),
        transaction=db.transaction,
    )
    return App(db=db, manager=manager, products=service, notifications=SqliteNotificationRepository(db))

"""SQLite implementations of the repository interfaces in core/."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from decimal import Decimal

from price_pulse.core.exceptions import DuplicateProductError, TrackedProductNotFoundError
from price_pulse.core.history import (
    NotificationRecord,
    NotificationStatus,
    ObservationSource,
    PriceRecord,
)
from price_pulse.core.models import ProductData
from price_pulse.core.money import from_minor_units, to_minor_units
from price_pulse.core.products import ProductStatus, TrackedProduct
from price_pulse.core.schedule import CheckLogEntry, CheckStats, CheckStatus, ScheduleState
from price_pulse.database.connection import Database

MAX_ERROR_LENGTH = 500


def _ts(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


# ---------------------------------------------------------------- products
class SqliteProductRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row(row: sqlite3.Row | None) -> TrackedProduct | None:
        if row is None:
            return None
        return TrackedProduct(
            id=row["id"],
            store=row["store"],
            store_product_id=row["store_product_id"],
            url=row["url"],
            name=row["name"],
            target_price=from_minor_units(row["target_price_minor"]),
            currency=row["currency"],
            check_interval_hours=row["check_interval_hours"],
            status=ProductStatus(row["status"]),
            created_at=_dt(row["created_at"]),
            updated_at=_dt(row["updated_at"]),
            compare_group=row["compare_group"],
        )

    def _find_conflict(self, product: TrackedProduct) -> TrackedProduct | None:
        row = self._db.conn.execute(
            "SELECT * FROM products WHERE (url = ? OR (store = ? AND store_product_id = ?)) AND id IS NOT ?",
            (product.url, product.store, product.store_product_id, product.id),
        ).fetchone()
        return self._row(row)

    def add(self, product: TrackedProduct) -> TrackedProduct:
        if product.id is not None:
            raise ValueError("new products must not have an id")
        try:
            with self._db.transaction() as conn:
                cur = conn.execute(
                    """INSERT INTO products (store, store_product_id, url, name, target_price_minor, currency,
                                             check_interval_hours, status, created_at, updated_at, compare_group)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        product.store,
                        product.store_product_id,
                        product.url,
                        product.name,
                        to_minor_units(product.target_price),
                        product.currency,
                        product.check_interval_hours,
                        product.status.value,
                        _ts(product.created_at),
                        _ts(product.updated_at),
                        product.compare_group,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            existing = self._find_conflict(product)
            if existing:
                raise DuplicateProductError("this product is already tracked", existing_id=existing.id) from exc
            raise
        return self.get(cur.lastrowid)  # type: ignore[return-value]

    def get(self, product_id: int) -> TrackedProduct | None:
        return self._row(self._db.conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone())

    def get_by_url(self, url: str) -> TrackedProduct | None:
        return self._row(self._db.conn.execute("SELECT * FROM products WHERE url = ?", (url,)).fetchone())

    def get_by_store_id(self, store: str, store_product_id: str) -> TrackedProduct | None:
        row = self._db.conn.execute(
            "SELECT * FROM products WHERE store = ? AND store_product_id = ?", (store, store_product_id)
        ).fetchone()
        return self._row(row)

    def list(self, status: ProductStatus | None = None) -> list[TrackedProduct]:
        if status is None:
            rows = self._db.conn.execute("SELECT * FROM products ORDER BY id").fetchall()
        else:
            rows = self._db.conn.execute(
                "SELECT * FROM products WHERE status = ? ORDER BY id", (status.value,)
            ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def update(self, product: TrackedProduct) -> TrackedProduct:
        try:
            with self._db.transaction() as conn:
                cur = conn.execute(
                    """UPDATE products SET store = ?, store_product_id = ?, url = ?, name = ?,
                              target_price_minor = ?, currency = ?, check_interval_hours = ?, status = ?,
                              updated_at = ?, compare_group = ?
                       WHERE id = ?""",
                    (
                        product.store,
                        product.store_product_id,
                        product.url,
                        product.name,
                        to_minor_units(product.target_price),
                        product.currency,
                        product.check_interval_hours,
                        product.status.value,
                        _ts(product.updated_at),
                        product.compare_group,
                        product.id,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            existing = self._find_conflict(product)
            if existing:
                raise DuplicateProductError(
                    "another tracked product has the same URL", existing_id=existing.id
                ) from exc
            raise
        if cur.rowcount == 0:
            raise TrackedProductNotFoundError(f"no tracked product with id {product.id}")
        return self.get(product.id)  # type: ignore[arg-type,return-value]

    def delete(self, product_id: int) -> bool:
        with self._db.transaction() as conn:
            cur = conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        return cur.rowcount > 0


# ----------------------------------------------------------- price history
class SqlitePriceHistoryRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row(row: sqlite3.Row) -> PriceRecord:
        available = row["available"]
        return PriceRecord(
            id=row["id"],
            product_id=row["product_id"],
            price=from_minor_units(row["price_minor"]) if row["price_minor"] is not None else None,
            currency=row["currency"],
            available=None if available is None else bool(available),
            checked_at=_dt(row["checked_at"]),  # type: ignore[arg-type]
            source=ObservationSource(row["source"]),
        )

    def add(
        self, product_id: int, observation: ProductData, checked_at: datetime, source: ObservationSource
    ) -> PriceRecord:
        price_minor = to_minor_units(observation.price) if observation.price is not None else None
        available = None if observation.available is None else int(observation.available)
        with self._db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO price_history (product_id, price_minor, currency, available, checked_at, source)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (product_id, price_minor, observation.currency, available, _ts(checked_at), source.value),
            )
        row = self._db.conn.execute("SELECT * FROM price_history WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._row(row)

    def list_for_product(self, product_id: int, limit: int | None = None) -> list[PriceRecord]:
        if limit is None:
            rows = self._db.conn.execute(
                "SELECT * FROM price_history WHERE product_id = ? ORDER BY checked_at, id", (product_id,)
            ).fetchall()
        else:
            rows = self._db.conn.execute(
                """SELECT * FROM (SELECT * FROM price_history WHERE product_id = ?
                                  ORDER BY checked_at DESC, id DESC LIMIT ?)
                   ORDER BY checked_at, id""",
                (product_id, limit),
            ).fetchall()
        return [self._row(r) for r in rows]

    def latest(self, product_id: int) -> PriceRecord | None:
        rows = self.list_for_product(product_id, limit=1)
        return rows[0] if rows else None


# ----------------------------------------------------------- notifications
class SqliteNotificationRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row(row: sqlite3.Row | None) -> NotificationRecord | None:
        if row is None:
            return None
        return NotificationRecord(
            id=row["id"],
            product_id=row["product_id"],
            price_record_id=row["price_history_id"],
            price=from_minor_units(row["price_minor"]) if row["price_minor"] is not None else None,
            message=row["message"],
            status=NotificationStatus(row["status"]),
            attempts=row["attempts"],
            last_error=row["last_error"],
            created_at=_dt(row["created_at"]),  # type: ignore[arg-type]
            sent_at=_dt(row["sent_at"]),
        )

    def add(
        self,
        product_id: int,
        message: str,
        created_at: datetime,
        price_record_id: int | None = None,
        price: Decimal | None = None,
    ) -> NotificationRecord:
        price_minor = to_minor_units(price) if price is not None else None
        with self._db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO notifications
                       (product_id, price_history_id, price_minor, message, status, attempts, created_at)
                   VALUES (?, ?, ?, ?, 'pending', 0, ?)""",
                (product_id, price_record_id, price_minor, message, _ts(created_at)),
            )
        return self.get(cur.lastrowid)  # type: ignore[arg-type,return-value]

    def get(self, notification_id: int) -> NotificationRecord | None:
        return self._row(
            self._db.conn.execute("SELECT * FROM notifications WHERE id = ?", (notification_id,)).fetchone()
        )

    def _update(self, notification_id: int, sql: str, params: tuple) -> NotificationRecord:
        with self._db.transaction() as conn:
            cur = conn.execute(sql, (*params, notification_id))
        if cur.rowcount == 0:
            raise LookupError(f"no notification with id {notification_id}")
        return self.get(notification_id)  # type: ignore[return-value]

    def mark_sent(self, notification_id: int, sent_at: datetime) -> NotificationRecord:
        return self._update(
            notification_id,
            "UPDATE notifications SET status = 'sent', attempts = attempts + 1, last_error = NULL, sent_at = ? "
            "WHERE id = ?",
            (_ts(sent_at),),
        )

    def mark_failed(self, notification_id: int, error: str) -> NotificationRecord:
        return self._update(
            notification_id,
            "UPDATE notifications SET status = 'failed', attempts = attempts + 1, last_error = ?, sent_at = NULL "
            "WHERE id = ?",
            (error[:MAX_ERROR_LENGTH],),
        )

    def list_for_product(self, product_id: int) -> list[NotificationRecord]:
        rows = self._db.conn.execute(
            "SELECT * FROM notifications WHERE product_id = ? ORDER BY created_at, id", (product_id,)
        ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def list_recent(self, limit: int = 20) -> list[NotificationRecord]:
        rows = self._db.conn.execute(
            "SELECT * FROM (SELECT * FROM notifications ORDER BY created_at DESC, id DESC LIMIT ?) "
            "ORDER BY created_at, id",
            (limit,),
        ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def list_undelivered(self) -> list[NotificationRecord]:
        rows = self._db.conn.execute(
            "SELECT * FROM notifications WHERE status IN ('pending', 'failed') ORDER BY created_at, id"
        ).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def last_sent(self, product_id: int) -> NotificationRecord | None:
        row = self._db.conn.execute(
            "SELECT * FROM notifications WHERE product_id = ? AND status = 'sent' "
            "ORDER BY sent_at DESC, id DESC LIMIT 1",
            (product_id,),
        ).fetchone()
        return self._row(row)

    def exists_for_price_record(self, price_record_id: int) -> bool:
        row = self._db.conn.execute(
            "SELECT 1 FROM notifications WHERE price_history_id = ? LIMIT 1", (price_record_id,)
        ).fetchone()
        return row is not None


# ---------------------------------------------------------------- check schedule
class SqliteScheduleRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _state(row: sqlite3.Row | None) -> ScheduleState | None:
        if row is None:
            return None
        return ScheduleState(
            product_id=row["product_id"],
            next_check_at=_dt(row["next_check_at"]),  # type: ignore[arg-type]
            consecutive_failures=row["consecutive_failures"],
            last_checked_at=_dt(row["last_checked_at"]),
            last_status=CheckStatus(row["last_status"]) if row["last_status"] else None,
            last_error=row["last_error"],
        )

    def get(self, product_id: int) -> ScheduleState | None:
        return self._state(
            self._db.conn.execute("SELECT * FROM check_schedule WHERE product_id = ?", (product_id,)).fetchone()
        )

    def due_product_ids(self, now: datetime, stores: list[str], limit: int) -> list[int]:
        """Active products in the given stores that were never checked or whose time has come, oldest first."""
        if not stores:
            return []
        marks = ", ".join("?" * len(stores))
        rows = self._db.conn.execute(
            f"""SELECT p.id FROM products p
                LEFT JOIN check_schedule s ON s.product_id = p.id
                WHERE p.status = 'active' AND p.store IN ({marks})
                  AND (s.next_check_at IS NULL OR s.next_check_at <= ?)
                ORDER BY COALESCE(s.next_check_at, ''), p.id
                LIMIT ?""",
            (*stores, _ts(now), limit),
        ).fetchall()
        return [r["id"] for r in rows]

    def record(
        self,
        product_id: int,
        checked_at: datetime,
        status: CheckStatus,
        next_check_at: datetime,
        *,
        error_type: str | None = None,
        error: str | None = None,
        price_record_id: int | None = None,
    ) -> ScheduleState:
        """Log the check and move the schedule, in one transaction."""
        error = error[:MAX_ERROR_LENGTH] if error else None
        if status is CheckStatus.FAILED and not error_type:
            error_type = "Error"
        with self._db.transaction() as conn:
            conn.execute(
                """INSERT INTO check_log (product_id, checked_at, status, error_type, error, price_history_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    product_id,
                    _ts(checked_at),
                    status.value,
                    error_type if status is CheckStatus.FAILED else None,
                    error if status is CheckStatus.FAILED else None,
                    price_record_id,
                ),
            )
            conn.execute(
                """INSERT INTO check_schedule
                       (product_id, next_check_at, consecutive_failures, last_checked_at, last_status, last_error)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (product_id) DO UPDATE SET
                       next_check_at = excluded.next_check_at,
                       consecutive_failures = CASE WHEN excluded.last_status = 'ok' THEN 0
                                                   ELSE check_schedule.consecutive_failures + 1 END,
                       last_checked_at = excluded.last_checked_at,
                       last_status = excluded.last_status,
                       last_error = excluded.last_error""",
                (
                    product_id,
                    _ts(next_check_at),
                    0 if status is CheckStatus.OK else 1,
                    _ts(checked_at),
                    status.value,
                    error if status is CheckStatus.FAILED else None,
                ),
            )
        return self.get(product_id)  # type: ignore[return-value]

    def recent_log(self, product_id: int, limit: int = 10) -> list[CheckLogEntry]:
        rows = self._db.conn.execute(
            """SELECT * FROM (SELECT * FROM check_log WHERE product_id = ? ORDER BY checked_at DESC, id DESC LIMIT ?)
               ORDER BY checked_at, id""",
            (product_id, limit),
        ).fetchall()
        return [
            CheckLogEntry(
                id=r["id"],
                product_id=r["product_id"],
                checked_at=_dt(r["checked_at"]),  # type: ignore[arg-type]
                status=CheckStatus(r["status"]),
                error_type=r["error_type"],
                error=r["error"],
                price_record_id=r["price_history_id"],
            )
            for r in rows
        ]

    def stats(self, since: datetime | None = None) -> CheckStats:
        row = self._db.conn.execute(
            """SELECT COALESCE(SUM(status = 'ok'), 0) AS ok, COALESCE(SUM(status = 'failed'), 0) AS failed
               FROM check_log WHERE ? IS NULL OR checked_at >= ?""",
            (_ts(since) if since else None, _ts(since) if since else None),
        ).fetchone()
        return CheckStats(ok=row["ok"], failed=row["failed"])

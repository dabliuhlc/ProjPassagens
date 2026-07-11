"""Persistent leg-price cache.

Wraps any :class:`FlightProvider` and stores each ``(origin, destination, date)``
fare in a small SQLite database. This is essential for real providers: it keeps
repeat searches instant and keeps API usage well under free-tier quotas. Cached
entries (including "no flight found", stored as a NULL price) expire after a
configurable TTL.

The cache is safe to share across threads: SQLite connections are per-thread and
writes use short transactions.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import date

from .base import FlightProvider

_SENTINEL_NO_FLIGHT = float("nan")


class CachingProvider(FlightProvider):
    def __init__(self, inner: FlightProvider, db_path: str, ttl_hours: int = 12):
        self._inner = inner
        self.name = inner.name
        self.is_network = inner.is_network
        self._db_path = db_path
        self._ttl_seconds = ttl_hours * 3600
        self._local = threading.local()
        self._init_lock = threading.Lock()
        self._ensure_schema()

    # -- connection management ---------------------------------------------
    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._db_path, timeout=30)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            self._local.conn = conn
        return conn

    def _ensure_schema(self) -> None:
        with self._init_lock:
            conn = self._conn()
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS leg_prices (
                    provider TEXT NOT NULL,
                    origin   TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    day      TEXT NOT NULL,
                    price    REAL,            -- NULL means "no flight found"
                    fetched_at REAL NOT NULL,
                    PRIMARY KEY (provider, origin, destination, day)
                )
                """
            )
            conn.commit()

    # -- provider interface -------------------------------------------------
    def price(self, origin: str, destination: str, day: date) -> float | None:
        conn = self._conn()
        row = conn.execute(
            "SELECT price, fetched_at FROM leg_prices "
            "WHERE provider=? AND origin=? AND destination=? AND day=?",
            (self._inner.name, origin, destination, day.isoformat()),
        ).fetchone()

        now = time.time()
        if row is not None and (now - row[1]) < self._ttl_seconds:
            return row[0]  # may be None (cached "no flight")

        price = self._inner.price(origin, destination, day)
        conn.execute(
            "INSERT OR REPLACE INTO leg_prices "
            "(provider, origin, destination, day, price, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (self._inner.name, origin, destination, day.isoformat(), price, now),
        )
        conn.commit()
        return price

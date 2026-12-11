"""SQLite TTL cache for JSON HTTP responses."""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class CacheEntry:
    """Represents a stored response retrieved from SQLite."""

    url: str
    payload: Any
    fetched_at: float
    age_seconds: float


class SQLiteCache:
    """Persistent key-value response cache backed by SQLite."""

    def __init__(
        self,
        db_path: Path,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db_path = db_path
        self._clock = clock
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    url TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    fetched_at REAL NOT NULL
                )
                """
            )

    def get(self, url: str, ttl_seconds: int) -> CacheEntry | None:
        """Return a fresh CacheEntry if present and younger than ttl_seconds."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT url, payload_json, fetched_at FROM api_cache WHERE url = ?",
                (url,),
            ).fetchone()

        if row is None:
            return None

        age = self._clock() - float(row["fetched_at"])
        if age > ttl_seconds:
            return None

        return CacheEntry(
            url=str(row["url"]),
            payload=json.loads(str(row["payload_json"])),
            fetched_at=float(row["fetched_at"]),
            age_seconds=max(0.0, age),
        )

    def set(self, url: str, payload: Any) -> None:
        """Insert or update a cached JSON payload with the current timestamp."""
        now = self._clock()
        serialised = json.dumps(payload, separators=(",", ":"))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO api_cache (url, payload_json, fetched_at)
                VALUES (?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at
                """,
                (url, serialised, now),
            )

    def purge_expired(self, ttl_seconds: int) -> int:
        """Delete entries older than ttl_seconds and return number of deleted rows."""
        cutoff = self._clock() - ttl_seconds
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM api_cache WHERE fetched_at < ?", (cutoff,))
            return cursor.rowcount
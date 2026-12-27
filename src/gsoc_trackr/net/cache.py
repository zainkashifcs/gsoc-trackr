"""On-disk response cache with validators, so an unchanged page costs no quota."""

from __future__ import annotations

import json
import sqlite3
import zlib
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CachedResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    fetched_at: str


class ResponseCache:
    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=60)
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = NORMAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS response (key TEXT PRIMARY KEY, status INTEGER NOT NULL,"
            " headers TEXT NOT NULL, body BLOB NOT NULL, fetched_at TEXT NOT NULL)"
        )

    def get(self, key: str) -> CachedResponse | None:
        row = self._db.execute(
            "SELECT status, headers, body, fetched_at FROM response WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        return CachedResponse(row[0], json.loads(row[1]), zlib.decompress(row[2]), row[3])

    def put(self, key: str, response: CachedResponse) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO response VALUES (?, ?, ?, ?, ?)",
            (
                key,
                response.status,
                json.dumps(response.headers),
                zlib.compress(response.body, 6),
                response.fetched_at,
            ),
        )

    def confirm(self, key: str, known: CachedResponse, at: str) -> CachedResponse:
        """Note that an answer still held ``at`` that time, unless a newer one has replaced it meanwhile."""
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            held = self.get(key) or known
            if held.body == known.body:
                held = replace(held, fetched_at=at)
                self.put(key, held)
        return held

    def close(self) -> None:
        self._db.close()

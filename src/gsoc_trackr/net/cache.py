"""On-disk response cache with validators, so an unchanged page costs no quota."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
import zlib
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import wraps
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CachedResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    fetched_at: str
    body_sha256: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "body_sha256", hashlib.sha256(self.body).hexdigest())


def is_corrupt(error: sqlite3.DatabaseError) -> bool:
    """Never move a healthy file because a writer holds a lock or the disk is full."""
    code = getattr(error, "sqlite_errorcode", 0) & 0xFF
    return code in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}


def quarantine(path: Path) -> Path:
    """Keep the original and its sidecars together, away from the replacement database."""
    destination = path.with_name(f"{path.name}.corrupt.{time.time_ns()}.{os.getpid()}.{secrets.token_hex(3)}")
    path.rename(destination)
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(str(path) + suffix)
        with suppress(FileNotFoundError):
            sidecar.rename(Path(str(destination) + suffix))
    return destination


def _recover(operation):
    """Retry a whole cache operation once, outside any failed transaction."""

    @wraps(operation)
    def guarded(self, *args, **kwargs):
        with self._lock:
            try:
                return operation(self, *args, **kwargs)
            except sqlite3.DatabaseError as error:
                if self._path is None or self._read_only or not is_corrupt(error):
                    raise
                with suppress(sqlite3.Error):
                    self._db.close()
                try:
                    quarantine(self._path)
                    self._open()
                except OSError:
                    # If another process holds the corrupt file on Windows, degrade cleanly to in-memory cache.
                    self._path = None
                    self._open()
                return operation(self, *args, **kwargs)

    return guarded


class ResponseCache:
    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        self._path = None if str(path) == ":memory:" else Path(path)
        self._read_only = read_only and self._path is not None
        self._lock = threading.Lock()
        if self._path and not self._read_only:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._open()
        except sqlite3.DatabaseError as error:
            if self._path is None or self._read_only or not is_corrupt(error):
                raise
            quarantine(self._path)
            self._open()

    def _open(self) -> None:
        if self._read_only and self._path is not None:
            uri = self._path.resolve().as_uri() + "?mode=ro"
            db = sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False, timeout=5)
            db.execute("PRAGMA query_only = ON")
            self._db = db
            return
        db = sqlite3.connect(
            self._path or ":memory:", isolation_level=None, check_same_thread=False, timeout=60
        )
        try:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA synchronous = NORMAL")
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS response (key TEXT PRIMARY KEY, status INTEGER NOT NULL,"
                    " headers TEXT NOT NULL, body BLOB NOT NULL, fetched_at TEXT NOT NULL, body_sha256 TEXT)"
                )
                if "body_sha256" not in {r[1] for r in db.execute("PRAGMA table_info(response)")}:
                    db.execute("ALTER TABLE response ADD COLUMN body_sha256 TEXT")
        except BaseException:
            db.close()
            raise
        self._db = db

    @_recover
    def get(self, key: str) -> CachedResponse | None:
        return self._get(key)

    def _get(self, key: str) -> CachedResponse | None:
        row = self._db.execute(
            "SELECT status, headers, body, fetched_at, body_sha256 FROM response WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        try:
            cached = CachedResponse(row[0], json.loads(row[1]), zlib.decompress(row[2]), row[3])
        except (ValueError, zlib.error):
            return None
        if row[4] is not None and row[4] != cached.body_sha256:
            return None
        return cached

    @_recover
    def put(self, key: str, response: CachedResponse) -> None:
        self._put(key, response)

    def _put(self, key: str, response: CachedResponse) -> None:
        headers = {k: v for k, v in response.headers.items() if k.lower() != "authorization"}
        self._db.execute(
            "INSERT OR REPLACE INTO response (key, status, headers, body, fetched_at, body_sha256)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                key,
                response.status,
                json.dumps(headers),
                zlib.compress(response.body, 6),
                response.fetched_at,
                response.body_sha256,
            ),
        )

    @_recover
    def confirm(
        self, key: str, known: CachedResponse, at: str, *, headers: dict[str, str] | None = None
    ) -> CachedResponse:
        """Note that an answer still held ``at`` that time, unless a newer one has replaced it meanwhile."""
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            held = self._get(key) or known
            if held == known:
                held = replace(held, fetched_at=at, headers={**held.headers, **(headers or {})})
                self._put(key, held)
        return held

    @_recover
    def prune(self, max_entries: int = 10000, max_bytes: int = 200 * 1024 * 1024) -> int:
        """Keep the newest entries within both limits, measured in compressed body bytes."""
        if min(max_entries, max_bytes) < 0:
            raise ValueError("cache limits must be non-negative")
        removed = self._db.execute(
            "DELETE FROM response WHERE rowid IN ("
            " SELECT id FROM (SELECT rowid AS id, row_number() OVER newest AS n,"
            " sum(length(body)) OVER newest AS bytes FROM response"
            " WINDOW newest AS (ORDER BY fetched_at DESC, rowid DESC))"
            " WHERE n > ? OR bytes > ?)",
            (max_entries, max_bytes),
        ).rowcount
        if removed and self._path:
            self._db.execute("VACUUM")
        return removed

    def close(self) -> None:
        with self._lock:
            self._db.close()

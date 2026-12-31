"""Where Trackr keeps its data and how it reaches the network."""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
from collections.abc import Callable, Mapping
from contextlib import closing
from functools import cached_property
from pathlib import Path

from gsoc_trackr.net import Client
from gsoc_trackr.net.cache import ResponseCache, is_corrupt, quarantine
from gsoc_trackr.net.client import urllib_transport
from gsoc_trackr.store import AsOfView, EvidenceStore
from gsoc_trackr.store.asof import VISIBLE_SQL
from gsoc_trackr.strategy.notes import Notes
from gsoc_trackr.timeutil import to_utc, utc_now

TOKEN_VARIABLES = ("GSOC_TRACKR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN")


class TrackrError(Exception):
    """A problem the user can act on. The message says what to do."""


class NeedsTokenError(TrackrError):
    pass


def default_home(environ: Mapping[str, str] = os.environ) -> Path:
    if chosen := environ.get("GSOC_TRACKR_HOME"):
        return Path(chosen)
    if sys.platform == "win32" and environ.get("LOCALAPPDATA"):
        return Path(environ["LOCALAPPDATA"]) / "gsoc-trackr"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "gsoc-trackr"
    return Path(environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "gsoc-trackr"


class Trackr:
    """Opens the store and the client only when something needs them."""

    def __init__(
        self,
        home: Path | None = None,
        *,
        token: str | None = None,
        client: Client | None = None,
        now: str | None = None,
        auto_update: bool | None = None,
    ) -> None:
        self.home = home or default_home()
        # By default archive commands bootstrap, but optional lookups such as repository
        # attribution and direct cards_of() calls stay local. An explicit flag overrides both.
        self.auto_update = auto_update
        self._token = token or next((v for n in TOKEN_VARIABLES if (v := os.environ.get(n))), None)
        self._given_client = self._client = client
        self._opening = threading.Lock()
        self._now = to_utc(now) if now else None
        # Told about the steps of a command that takes minutes. The command line prints them.
        self.say: Callable[[str], None] = lambda text: None

    def __repr__(self) -> str:
        return f"Trackr(home={str(self.home)!r}, authenticated={self.has_token})"

    @property
    def has_token(self) -> bool:
        if self._token is not None:
            return True
        if self._given_client is None:
            return False
        # A real tokenless Client() is not authenticated; mock transports in tests still work.
        return self._given_client.authenticated or self._given_client._transport is not urllib_transport

    @property
    def now(self) -> str:
        return self._now or utc_now()

    @cached_property
    def store(self) -> EvidenceStore:
        self.home.mkdir(parents=True, exist_ok=True)
        path = self.home / "trackr.sqlite"
        try:
            # Close the probe before moving an unreadable database, including on Windows.
            if path.exists():
                try:
                    with closing(sqlite3.connect(path, timeout=60)) as probe:
                        probe.execute("SELECT name FROM sqlite_master").fetchall()
                except sqlite3.DatabaseError as error:
                    if not is_corrupt(error):
                        raise
                    saved = quarantine(path)
                    self.say(f"Saved the damaged database at {saved}. Starting a new evidence store.")
            # EvidenceStore.open enables WAL and sets a 60-second busy timeout.
            try:
                return EvidenceStore.open(path)
            except sqlite3.DatabaseError as error:
                if not is_corrupt(error):
                    raise
                saved = quarantine(path)
                self.say(f"Saved the damaged database at {saved}. Starting a new evidence store.")
                return EvidenceStore.open(path)
        except (sqlite3.DatabaseError, OSError) as error:
            raise TrackrError(
                f"Cannot open {path} ({error}). Close other Trackr writers and retry."
            ) from error

    @property
    def has_archive(self) -> bool:
        try:
            return (
                self.store.connection.execute(
                    "SELECT 1 FROM evidence e WHERE e.predicate = 'participated' AND e.status = 'verified'"
                    f" AND {VISIBLE_SQL} LIMIT 1",
                    {"as_of": self.now},
                ).fetchone()
                is not None
            )
        except sqlite3.DatabaseError as error:
            raise TrackrError(
                f"Cannot read the local archive ({error}). Retry after other writers finish."
            ) from error

    @property
    def client(self) -> Client:
        """One for all threads, whichever asks first. It keeps count of the requests that run at a time."""
        with self._opening:
            if self._client is None:
                self.home.mkdir(parents=True, exist_ok=True)
                self._client = Client(ResponseCache(str(self.home / "http-cache.sqlite")), token=self._token)
            return self._client

    @property
    def view(self) -> AsOfView:
        return self.store.as_of(self.now)

    def need_token(self, purpose: str) -> None:
        if not self.has_token:
            raise NeedsTokenError(
                f"{purpose} uses GitHub's GraphQL API, which needs a token. Create one without any scopes at"
                " https://github.com/settings/personal-access-tokens/new and set GSOC_TRACKR_GITHUB_TOKEN."
            )

    def twin(self, until: float | None = None) -> Trackr:
        """The same data for another thread. A database connection belongs to the thread that opened it.

        After ``until``, a moment of ``time.monotonic``, the twin and its own twins ask the network nothing more.
        """
        client = self.client if until is None else self.client.until(until)
        return Trackr(
            self.home, token=self._token, client=client, now=self._now, auto_update=self.auto_update
        )

    def close(self) -> None:
        if "store" in self.__dict__:
            self.store.connection.close()
        if self._client is not None and self._given_client is None:
            self._client._cache.close()


def notes_of(trackr: Trackr) -> Notes:
    """Personal notes. They live in their own file, away from the evidence people may share."""
    trackr.home.mkdir(parents=True, exist_ok=True)
    return Notes(trackr.home / "notes.sqlite")

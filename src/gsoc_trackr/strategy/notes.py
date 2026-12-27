"""The contributor's own notes: targets, hours, watches and alerts.

They live in a separate file, so the evidence database can be copied to someone else without them.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS target (
  name TEXT PRIMARY KEY, repo TEXT, preference REAL NOT NULL CHECK (preference > 0 AND preference <= 1),
  since TEXT NOT NULL, known_then TEXT NOT NULL) STRICT;
CREATE TABLE IF NOT EXISTS hours (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, target TEXT NOT NULL, hours REAL NOT NULL CHECK (hours > 0), note TEXT) STRICT;
CREATE TABLE IF NOT EXISTS watch (
  kind TEXT NOT NULL, subject TEXT NOT NULL, options TEXT NOT NULL, since TEXT NOT NULL, state TEXT,
  PRIMARY KEY (kind, subject)) STRICT;
CREATE TABLE IF NOT EXISTS alert (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, subject TEXT NOT NULL, text TEXT NOT NULL,
  evidence TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0, UNIQUE (kind, subject, text)) STRICT;
"""


@dataclass(frozen=True, slots=True)
class ChosenTarget:
    name: str
    repo: str | None
    preference: float
    since: str
    known_then: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class Watch:
    kind: str
    subject: str
    options: Mapping[str, Any]
    state: Any


class Notes:
    def __init__(self, path: Path | str) -> None:
        self.connection = sqlite3.connect(str(path), isolation_level=None)
        self.connection.executescript(_SCHEMA)

    def close(self) -> None:
        self.connection.close()

    # Targets

    def choose(self, target: ChosenTarget) -> None:
        self.connection.execute(
            "INSERT INTO target VALUES (?,?,?,?,?) ON CONFLICT (name) DO UPDATE SET"
            " repo = excluded.repo, preference = excluded.preference",
            (target.name, target.repo, target.preference, target.since, json.dumps(target.known_then)),
        )

    def drop(self, name: str) -> bool:
        return self.connection.execute("DELETE FROM target WHERE name = ?", (name,)).rowcount > 0

    def targets(self) -> list[ChosenTarget]:
        rows = self.connection.execute(
            "SELECT name, repo, preference, since, known_then FROM target ORDER BY preference DESC, since, name"
        )
        return [ChosenTarget(n, r, p, s, json.loads(k)) for n, r, p, s, k in rows]

    # Hours

    def log(self, at: str, target: str, hours: float, note: str | None) -> None:
        self.connection.execute(
            "INSERT INTO hours (at, target, hours, note) VALUES (?,?,?,?)", (at, target, hours, note)
        )

    def hours(self) -> dict[str, float]:
        return dict(self.connection.execute("SELECT target, sum(hours) FROM hours GROUP BY target"))

    # Watches and alerts

    def watch(self, kind: str, subject: str, options: Mapping[str, Any], at: str) -> None:
        self.connection.execute(
            "INSERT INTO watch VALUES (?,?,?,?,NULL) ON CONFLICT (kind, subject) DO UPDATE SET options = excluded.options",
            (kind, subject, json.dumps(options), at),
        )

    def unwatch(self, kind: str, subject: str) -> bool:
        found = self.connection.execute("DELETE FROM watch WHERE kind = ? AND subject = ?", (kind, subject))
        return found.rowcount > 0

    def watches(self) -> list[Watch]:
        rows = self.connection.execute(
            "SELECT kind, subject, options, state FROM watch ORDER BY kind, subject"
        )
        return [Watch(k, s, json.loads(o), json.loads(st) if st else None) for k, s, o, st in rows]

    def remember(self, watch: Watch, state: Any) -> None:
        self.connection.execute(
            "UPDATE watch SET state = ? WHERE kind = ? AND subject = ?",
            (json.dumps(state), watch.kind, watch.subject),
        )

    def alert(self, at: str, kind: str, subject: str, text: str, evidence: list[int]) -> bool:
        """Returns False if the same alert is already on file."""
        done = self.connection.execute(
            "INSERT INTO alert (at, kind, subject, text, evidence) VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
            (at, kind, subject, text, json.dumps(evidence)),
        )
        return done.rowcount > 0

    def alerts(self, *, unseen_only: bool = True) -> list[dict[str, Any]]:
        where = "WHERE seen = 0" if unseen_only else ""
        rows = self.connection.execute(
            f"SELECT id, at, kind, subject, text, evidence FROM alert {where} ORDER BY at DESC, id DESC"
        ).fetchall()
        return [
            {"id": i, "at": at, "kind": k, "subject": s, "text": t, "evidence": json.loads(e)}
            for i, at, k, s, t, e in rows
        ]

    def mark_seen(self) -> None:
        self.connection.execute("UPDATE alert SET seen = 1")

"""SQLite evidence store: sources, evidence rows, derivations and evidence-backed scores."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from gsoc_trackr.store.asof import AsOfView
from gsoc_trackr.timeutil import to_utc, utc_now

SCHEMA_VERSION = "1"
_EVIDENCE_COLUMNS = (
    "e.id, e.subject, e.predicate, e.value, e.valid_at, e.observed_at, e.dated_by, e.source_id,"
    " e.method, e.confidence, e.status, e.quote"
)


class UnsupportedValueError(ValueError):
    """Raised when a value would be stored or shown without evidence behind it."""


@dataclass(frozen=True, slots=True)
class Source:
    id: int
    url: str
    kind: str
    observed_at: str
    sha256: str
    http_status: int | None
    note: str | None


@dataclass(frozen=True, slots=True)
class Evidence:
    id: int
    subject: str
    predicate: str
    value: Any
    valid_at: str
    observed_at: str
    dated_by: str
    source_id: int
    method: str
    confidence: float
    status: str
    quote: str | None


@dataclass(frozen=True, slots=True)
class ScoreComponent:
    weight: float
    value: float
    evidence_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Score:
    id: int
    subject: str
    name: str
    as_of: str
    computed_at: str
    config_sha256: str
    value: float
    components: dict[str, ScoreComponent]


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def _evidence_from_row(row: Sequence[Any]) -> Evidence:
    return Evidence(*row[:3], json.loads(row[3]), *row[4:])


class EvidenceStore:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self._archive_reads: dict[tuple, list[Evidence]] | None = None

    @classmethod
    def open(cls, path: str | Path) -> EvidenceStore:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Other threads and other Trackr commands write to the same file, so wait for them.
        connection = sqlite3.connect(path, isolation_level=None, timeout=60)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        # Connection-local read settings. SQLite caps mmap at its platform limit.
        connection.execute("PRAGMA cache_size = -32768")
        connection.execute("PRAGMA temp_store = MEMORY")
        if str(path) != ":memory:":
            connection.execute("PRAGMA mmap_size = 67108864")
        connection.executescript(resources.files(__package__).joinpath("schema.sql").read_text("utf-8"))
        connection.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        [found] = connection.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if found != SCHEMA_VERSION:
            connection.close()
            raise RuntimeError(f"database has schema {found}, this version needs {SCHEMA_VERSION}")
        return cls(connection)

    def __enter__(self) -> EvidenceStore:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.connection.close()

    @contextmanager
    def transaction(self):
        """Group writes. Nested use joins the outer transaction."""
        if self.connection.in_transaction:
            yield
            return
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.connection.execute("ROLLBACK")
            raise
        self.connection.execute("COMMIT")

    # Writing

    def add_source(
        self,
        *,
        url: str,
        kind: str,
        observed_at: str,
        body: bytes,
        http_status: int | None = None,
        note: str | None = None,
    ) -> int:
        key = (url, sha256_hex(body), to_utc(observed_at))
        self.connection.execute(
            "INSERT OR IGNORE INTO source (url, sha256, observed_at, kind, http_status, note)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (*key, kind, http_status, note),
        )
        [source_id] = self.connection.execute(
            "SELECT id FROM source WHERE url = ? AND sha256 = ? AND observed_at = ?", key
        ).fetchone()
        return source_id

    def add_evidence(
        self,
        *,
        subject: str,
        predicate: str,
        value: Any,
        valid_at: str,
        observed_at: str,
        source: int,
        dated_by: str,
        method: str,
        confidence: float,
        status: str = "verified",
        quote: str | None = None,
    ) -> int:
        row = (
            subject,
            predicate,
            canonical_json(value),
            to_utc(valid_at),
            to_utc(observed_at),
            dated_by,
            source,
            method,
            confidence,
            status,
            quote,
        )
        digest = sha256_hex(canonical_json(row))
        inserted = self.connection.execute(
            "INSERT INTO evidence (subject, predicate, value, valid_at, observed_at, dated_by, source_id,"
            " method, confidence, status, quote, digest) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT (digest) DO NOTHING RETURNING id",
            (*row, digest),
        ).fetchone()
        if inserted is not None:
            return inserted[0]
        return self.connection.execute("SELECT id FROM evidence WHERE digest = ?", (digest,)).fetchone()[0]

    def add_derived(
        self,
        *,
        subject: str,
        predicate: str,
        value: Any,
        inputs: Iterable[int],
        method: str,
        confidence: float | None = None,
    ) -> int:
        """Store a computed value. It becomes knowable when its latest input did."""
        input_ids = tuple(sorted(set(inputs)))
        if not input_ids:
            raise UnsupportedValueError(f"{predicate} for {subject} has no input evidence")
        rows = [self.evidence(i) for i in input_ids]
        with self.transaction():
            latest = max(rows, key=lambda r: r.valid_at)
            evidence_id = self.add_evidence(
                subject=subject,
                predicate=predicate,
                value=value,
                valid_at=latest.valid_at,
                observed_at=max(r.observed_at for r in rows),
                source=latest.source_id,
                dated_by="derived",
                method=method,
                confidence=min(r.confidence for r in rows) if confidence is None else confidence,
                status="unverified" if any(r.status == "unverified" for r in rows) else "verified",
            )
            self.connection.executemany(
                "INSERT OR IGNORE INTO derivation VALUES (?, ?)", [(evidence_id, i) for i in input_ids]
            )
        return evidence_id

    def retract(self, evidence_id: int, *, reason: str, at: str | None = None) -> None:
        self.connection.execute(
            "INSERT OR IGNORE INTO retraction VALUES (?, ?, ?)",
            (evidence_id, to_utc(at) if at else utc_now(), reason),
        )

    def add_score(
        self,
        *,
        subject: str,
        name: str,
        as_of: str,
        config: Any,
        components: Iterable[tuple[str, float, float, Iterable[int]]],
    ) -> int:
        """Save a weighted score. Each component is ``(name, weight, value, evidence_ids)``."""
        cutoff = to_utc(as_of)
        parts = [(c, float(w), float(v), tuple(sorted(set(ids)))) for c, w, v, ids in components]
        if not parts:
            raise UnsupportedValueError(f"score {name} for {subject} has no components")
        for component, _, _, ids in parts:
            if not ids:
                raise UnsupportedValueError(f"{name}.{component} for {subject} has no evidence")
            late = [i for i in ids if self.evidence(i).valid_at > cutoff]
            if late:
                raise UnsupportedValueError(f"{name}.{component} uses evidence after as_of {cutoff}: {late}")
        with self.transaction():
            [score_id] = self.connection.execute(
                "INSERT INTO score (subject, name, as_of, computed_at, config_sha256, value)"
                " VALUES (?,?,?,?,?,?) RETURNING id",
                (
                    subject,
                    name,
                    cutoff,
                    utc_now(),
                    sha256_hex(canonical_json(config)),
                    sum(w * v for _, w, v, _ in parts),
                ),
            ).fetchone()
            for component, weight, value, ids in parts:
                self.connection.execute(
                    "INSERT INTO score_component VALUES (?,?,?,?)", (score_id, component, weight, value)
                )
                self.connection.executemany(
                    "INSERT INTO score_input VALUES (?,?,?)", [(score_id, component, i) for i in ids]
                )
        return score_id

    # Reading

    def as_of(self, moment: str) -> AsOfView:
        return AsOfView(to_utc(moment), self._select_evidence)

    @contextmanager
    def reuse_archive_reads(self):
        """Share decoded rows only while building read-only cards and histories for one command."""
        if self._archive_reads is not None:
            yield
            return
        previous = self._archive_reads
        self._archive_reads = {}
        try:
            yield
        finally:
            self._archive_reads = previous

    def _select_evidence(self, where: str, params: dict) -> list[Evidence]:
        cache = self._archive_reads
        key = None
        if (
            cache is not None
            and params.get("predicate") in ("participated", "project_count")
            and not self.connection.in_transaction
        ):
            # Detect external commits as well as local changes. Never retain uncommitted rows.
            version = self.connection.execute("PRAGMA data_version").fetchone()[0]
            key = (where, tuple(params.items()), version, self.connection.total_changes)
            if key in cache:
                return cache[key].copy()
        cursor = self.connection.execute(
            f"SELECT {_EVIDENCE_COLUMNS} FROM evidence e WHERE {where} ORDER BY e.subject, e.valid_at, e.id",
            params,
        )
        rows = [_evidence_from_row(row) for row in cursor]
        if key is not None and cache is not None:
            cache[key] = rows.copy()
        return rows

    def evidence(self, evidence_id: int) -> Evidence:
        rows = self._select_evidence("e.id = :id", {"id": evidence_id})
        if not rows:
            raise KeyError(f"no evidence row {evidence_id}")
        return rows[0]

    def source(self, source_id: int) -> Source:
        row = self.connection.execute(
            "SELECT id, url, kind, observed_at, sha256, http_status, note FROM source WHERE id = ?",
            (source_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"no source row {source_id}")
        return Source(*row)

    def inputs_of(self, evidence_id: int) -> tuple[int, ...]:
        cursor = self.connection.execute(
            "SELECT input_id FROM derivation WHERE evidence_id = ? ORDER BY input_id", (evidence_id,)
        )
        return tuple(row[0] for row in cursor)

    def scores(self, name: str) -> list[Score]:
        rows = self.connection.execute(
            "SELECT id, subject, name, as_of, computed_at, config_sha256, value FROM supported_score"
            " WHERE name = ? ORDER BY value DESC, subject",
            (name,),
        ).fetchall()
        return [Score(*row, components=self._components(row[0])) for row in rows]

    def _components(self, score_id: int) -> dict[str, ScoreComponent]:
        inputs: dict[str, tuple[int, ...]] = {}
        for component, evidence_id in self.connection.execute(
            "SELECT component, evidence_id FROM score_input WHERE score_id = ? ORDER BY evidence_id",
            (score_id,),
        ):
            inputs = {**inputs, component: (*inputs.get(component, ()), evidence_id)}
        return {
            component: ScoreComponent(weight, value, inputs[component])
            for component, weight, value in self.connection.execute(
                "SELECT component, weight, value FROM score_component WHERE score_id = ? ORDER BY component",
                (score_id,),
            )
        }

    def count(self, table: str) -> int:
        if table not in {"source", "evidence", "derivation", "retraction", "score"}:
            raise ValueError(f"unknown table {table}")
        return self.connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

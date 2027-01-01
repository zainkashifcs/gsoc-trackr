-- Every fact is an evidence row with a source. Rows are never edited or deleted: a wrong row is
-- retracted by adding a retraction, so an old report can always be explained.

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS source (
    id          INTEGER PRIMARY KEY,
    url         TEXT NOT NULL CHECK (length(url) > 0),
    kind        TEXT NOT NULL,
    observed_at TEXT NOT NULL CHECK (observed_at GLOB '????-??-??T??:??:??Z'),
    sha256      TEXT NOT NULL CHECK (length(sha256) = 64),
    http_status INTEGER,
    note        TEXT,
    UNIQUE (url, sha256, observed_at)
);

CREATE TABLE IF NOT EXISTS evidence (
    id          INTEGER PRIMARY KEY,
    subject     TEXT NOT NULL CHECK (instr(subject, ':') > 1),
    predicate   TEXT NOT NULL CHECK (length(predicate) > 0),
    value       TEXT NOT NULL CHECK (json_valid(value)),
    -- valid_at: when the fact became publicly knowable.
    -- observed_at: when it was read. A row read later may still be used for an earlier date only if
    -- dated_by says who vouches for valid_at.
    valid_at    TEXT NOT NULL CHECK (valid_at GLOB '????-??-??T??:??:??Z'),
    observed_at TEXT NOT NULL CHECK (observed_at GLOB '????-??-??T??:??:??Z'),
    dated_by    TEXT NOT NULL CHECK (dated_by IN
                    ('observation', 'official_archive', 'git', 'wayback', 'server_timestamp', 'derived')),
    source_id   INTEGER NOT NULL REFERENCES source (id),
    method      TEXT NOT NULL CHECK (length(method) > 0),
    confidence  REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    status      TEXT NOT NULL CHECK (status IN ('verified', 'unverified')),
    quote       TEXT,
    digest      TEXT NOT NULL UNIQUE,
    CHECK (dated_by <> 'observation' OR valid_at = observed_at)
);
CREATE INDEX IF NOT EXISTS evidence_lookup ON evidence (predicate, subject, valid_at);
CREATE INDEX IF NOT EXISTS evidence_subject ON evidence (subject, predicate);
CREATE INDEX IF NOT EXISTS evidence_asof ON evidence (predicate, valid_at, observed_at, id);

CREATE TABLE IF NOT EXISTS derivation (
    evidence_id INTEGER NOT NULL REFERENCES evidence (id),
    input_id    INTEGER NOT NULL REFERENCES evidence (id),
    PRIMARY KEY (evidence_id, input_id),
    CHECK (evidence_id <> input_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS retraction (
    evidence_id  INTEGER PRIMARY KEY REFERENCES evidence (id),
    retracted_at TEXT NOT NULL,
    reason       TEXT NOT NULL CHECK (length(reason) > 0)
);
CREATE INDEX IF NOT EXISTS retraction_evidence ON retraction (evidence_id);

CREATE TABLE IF NOT EXISTS score (
    id          INTEGER PRIMARY KEY,
    subject     TEXT NOT NULL,
    name        TEXT NOT NULL,
    as_of       TEXT NOT NULL,
    computed_at TEXT NOT NULL,
    config_sha256 TEXT NOT NULL,
    value       REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS score_component (
    score_id  INTEGER NOT NULL REFERENCES score (id),
    component TEXT NOT NULL,
    weight    REAL NOT NULL,
    value     REAL NOT NULL,
    PRIMARY KEY (score_id, component)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS score_input (
    score_id    INTEGER NOT NULL,
    component   TEXT NOT NULL,
    evidence_id INTEGER NOT NULL REFERENCES evidence (id),
    PRIMARY KEY (score_id, component, evidence_id),
    FOREIGN KEY (score_id, component) REFERENCES score_component (score_id, component)
) WITHOUT ROWID;

-- The only way to read a score out. A score with any component that lacks evidence, or whose
-- evidence was retracted, does not appear here.
CREATE VIEW IF NOT EXISTS supported_score AS
SELECT s.* FROM score s
WHERE EXISTS (SELECT 1 FROM score_component c WHERE c.score_id = s.id)
  AND NOT EXISTS (
    SELECT 1 FROM score_component c
    WHERE c.score_id = s.id
      AND NOT EXISTS (SELECT 1 FROM score_input i
                      WHERE i.score_id = c.score_id AND i.component = c.component))
  AND NOT EXISTS (
    SELECT 1 FROM score_input i JOIN retraction r ON r.evidence_id = i.evidence_id
    WHERE i.score_id = s.id);

CREATE TRIGGER IF NOT EXISTS evidence_no_update BEFORE UPDATE ON evidence
BEGIN SELECT RAISE(ABORT, 'evidence rows are append-only'); END;
CREATE TRIGGER IF NOT EXISTS evidence_no_delete BEFORE DELETE ON evidence
BEGIN SELECT RAISE(ABORT, 'evidence rows are append-only'); END;
CREATE TRIGGER IF NOT EXISTS source_no_update BEFORE UPDATE ON source
BEGIN SELECT RAISE(ABORT, 'source rows are append-only'); END;
CREATE TRIGGER IF NOT EXISTS source_no_delete BEFORE DELETE ON source
BEGIN SELECT RAISE(ABORT, 'source rows are append-only'); END;
CREATE TRIGGER IF NOT EXISTS evidence_not_before_source BEFORE INSERT ON evidence
WHEN NEW.observed_at < (SELECT observed_at FROM source WHERE id = NEW.source_id) AND NEW.dated_by = 'observation'
BEGIN SELECT RAISE(ABORT, 'evidence observed before its source was read'); END;

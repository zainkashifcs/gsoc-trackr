"""Load the founding operation's repository figures and scores as unverified evidence.

They are kept to be checked, not used: AsOfView hides unverified rows unless asked, and scores built
on them are flagged. The archive itself is imported from Google's API and is verified separately.

Run: uv run python tools/import_founding.py FOUNDING_DIR DATABASE
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from gsoc_trackr.store import EvidenceStore
from gsoc_trackr.timeutil import to_utc

METHOD = "founding-import/1"
REPOSITORY_LISTS = ("repositories", "darkhorse_repositories", "gitlab_repositories")
SKIPPED = {"forge", "project", "description", "url", "mirror_url", "requested_slug", "repo", "category",
           "collected_at_utc"}  # fmt: skip
SCORES = ("org_cont", "repo_slots", "quant_sys", "credibility", "acceptance", "depth_cv",
          "responsiveness", "long_term")  # fmt: skip


def scalars(record: dict[str, Any], prefix: str = "") -> Iterator[tuple[str, Any]]:
    """Leaf values only. Lists hold logins and samples, which are not imported."""
    for key, value in record.items():
        if isinstance(value, dict):
            yield from scalars(value, f"{prefix}{key}.")
        elif key not in SKIPPED and not isinstance(value, list) and value is not None:
            yield f"{prefix}{key}", value


def subject_for(repo: str) -> str:
    slug = repo.split(" ")[0].lower()
    host = slug.split("/")[0]
    return f"repo:{slug}" if "." in host else f"repo:github.com/{slug}"


def import_founding(store: EvidenceStore, folder: Path) -> int:
    before = store.count("evidence")
    with store.transaction():
        for name in ("iter1_github_metrics.json", "iter2_darkhorse_metrics.json"):
            path = folder / "data" / name
            if path.exists():
                _metrics(store, path)
        _scores(store, folder / "data" / "final_scoring_matrix.json")
    return store.count("evidence") - before


def _metrics(store: EvidenceStore, path: Path) -> None:
    body = path.read_bytes()
    data = json.loads(body)
    generated = to_utc(data["generated_at_utc"])
    source = store.add_source(url=f"founding:{path.name}", kind="founding", observed_at=generated, body=body)
    for record in [r for key in REPOSITORY_LISTS for r in data.get(key, ())]:
        when = to_utc(record.get("collected_at_utc") or generated)
        subject = subject_for(record.get("repo") or f"{record['forge']}/{record['project']}")
        for key, value in scalars(record):
            store.add_evidence(
                subject=subject, predicate=f"founding.{key}", value=value,
                valid_at=when, observed_at=when, source=source, dated_by="observation",
                method=METHOD, confidence=0.5, status="unverified",
            )  # fmt: skip


def _scores(store: EvidenceStore, path: Path) -> None:
    body = path.read_bytes()
    when = "2026-12-25T23:00:00Z"
    source = store.add_source(
        url=f"founding:{path.name}", kind="founding", observed_at=when, body=body,
        note="sub-scores were typed in by hand, not computed",
    )  # fmt: skip
    for rank, row in enumerate(json.loads(body)["ranked_top_15"], 1):
        store.add_evidence(
            subject=subject_for(row["repo"]), predicate="founding.typed_score",
            value={"rank": rank, "label": row["repo"], "total": sum(row[s] for s in SCORES),
                   **{s: row[s] for s in SCORES}},
            valid_at=when, observed_at=when, source=source, dated_by="observation",
            method=METHOD, confidence=0.2, status="unverified",
        )  # fmt: skip


if __name__ == "__main__":
    with EvidenceStore.open(sys.argv[2]) as opened:
        print(import_founding(opened, Path(sys.argv[1])), "unverified rows added")

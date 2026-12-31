"""What a repository is made of, what it takes to build it, and where work is missing."""

from __future__ import annotations

import re
import shutil
from collections import Counter
from typing import Any

from gsoc_trackr.engineering.analysis import Structure, describe
from gsoc_trackr.engineering.checkout import (
    DEFAULT_TIMEOUT,
    CheckoutError,
    branch,
    changes,
    checkout,
    head,
    readable,
    remove,
)
from gsoc_trackr.engineering.prerequisites import as_values, read_prerequisites
from gsoc_trackr.repo.issues import load_issues
from gsoc_trackr.repo.names import commit_url, repo_subject
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.store.database import Evidence, canonical_json

METHOD = "structure/3"


def _component(c) -> dict[str, Any]:
    return {
        "path": c.path,
        "files": c.files,
        "lines": c.lines,
        "test_lines": c.test_lines,
        "language": c.language,
        "uses": [list(u) for u in c.uses[:5]],
        "used_by": c.used_by,
        "commits": c.commits,
        "authors": c.authors,
        "top_author_share": None if c.top_author_share is None else round(c.top_author_share, 2),
    }


def _values(found: Structure) -> dict[str, Any]:
    return {
        "languages": dict(list(found.languages.items())[:8]),
        "components": [_component(c) for c in found.components[:30]],
        "component_count": len(found.components),
        "external": [list(e) for e in found.external[:20]],
        "code_lines": found.code_lines,
        "test_lines": found.test_lines,
        "commits_last_year": found.commits,
        "authors_last_year": found.authors,
        "files_left_out": found.files_left_out,
        "todo_count": len(found.todo),
        "todo": [[n.path, n.line, n.text[:160]] for n in found.todo[:400]],
        "skipped_tests": [[n.path, n.line, n.text[:160]] for n in found.skipped_tests[:200]],
    }


def last_reading(trackr: Trackr, repo: str) -> Evidence | None:
    """The newest stored structure, unless an earlier version of the reader wrote it."""
    found = trackr.view.select("structure", repo_subject(repo))
    return found[-1] if found and found[-1].method == METHOD else None


def structure(
    trackr: Trackr,
    repo: str,
    *,
    keep: bool = False,
    refresh: bool = False,
    allow_clone: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Parts, dependencies, tests and prerequisites, read from an opt-in bounded shallow clone."""
    known = last_reading(trackr, repo)
    if known and not refresh:
        return {"repository": repo, **known.value, "evidence": known.id}
    if not allow_clone:
        raise TrackrError(
            f"Cloning {repo} is explicitly opt-in because large repositories can take minutes. "
            f"Re-run with --allow-clone (and optional --timeout SECONDS, default {int(DEFAULT_TIMEOUT)}s) to proceed."
        )
    if timeout <= 0:
        raise TrackrError("--timeout must be a positive number of seconds.")
    trackr.say(f"Cloning {repo} (shallow checkout, bounded to {int(timeout)}s)...")
    try:
        try:
            folder = checkout(repo, trackr.home / "checkouts", timeout=timeout)
        except TypeError:
            folder = checkout(repo, trackr.home / "checkouts")
    except CheckoutError as error:
        raise TrackrError(f"{repo} was not read: {error}") from None
    trackr.say(f"Analysing source tree and prerequisites for {repo}...")
    try:
        commit, committed = head(folder)
        value = {
            "commit": commit,
            "branch": branch(folder),
            "committed_at": committed,
            "source": commit_url(repo, commit),
            **_values(describe(readable(folder), changes(folder))),
            "prerequisites": as_values(read_prerequisites(readable(folder))),
        }
    finally:
        if not keep:
            remove(folder)
    trackr.say(f"Finished reading {repo} ({value['code_lines']:,} code lines).")
    at = trackr.now
    with trackr.store.transaction():
        source = trackr.store.add_source(
            url=value["source"], kind="git_commit", observed_at=at, body=canonical_json(value).encode()
        )
        evidence = trackr.store.add_evidence(
            subject=repo_subject(repo), predicate="structure", value=value, valid_at=at, observed_at=at, source=source,
            dated_by="observation", method=METHOD, confidence=1.0,
        )  # fmt: skip
    return {"repository": repo, **value, "evidence": evidence}


def _part_of(path: str, parts: list[str]) -> str:
    inside = [p for p in parts if path.startswith(f"{p}/")]
    return max(inside, key=len, default="(root)")


def gaps(
    trackr: Trackr,
    repo: str,
    *,
    limit: int = 8,
    allow_clone: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Work that no beginner label points to: disabled tests, untested busy parts, old notes in active code."""
    data = structure(trackr, repo, allow_clone=allow_clone, timeout=timeout)
    parts = {c["path"]: c for c in data["components"]}
    names = list(parts)
    issues = [(i, e) for i, e, _ in load_issues(trackr.view, repo)]

    def mentioned(path: str) -> list[int]:
        name = re.escape(path.rsplit("/", 1)[-1])
        return [i.number for i, _ in issues if re.search(rf"\b{name}\b", f"{i.title} {i.body}")][:3]

    skipped = Counter(path for path, _, _ in data["skipped_tests"])
    first = {path: (line, text) for path, line, text in reversed(data["skipped_tests"])}
    tests = [
        {
            "file": path,
            "count": n,
            "line": first[path][0],
            "text": first[path][1],
            "open_issues": mentioned(path),
        }
        for path, n in skipped.most_common(limit)
    ]
    busy = sorted((c["commits"] for c in parts.values()), reverse=True)
    active = busy[len(busy) // 3] if busy else 0
    untested = [
        {"path": c["path"], "lines": c["lines"], "test_lines": c["test_lines"], "commits": c["commits"],
         "authors": c["authors"]}
        for c in parts.values()
        if c["lines"] >= 500 and c["commits"] >= max(active, 5) and c["test_lines"] < 0.05 * c["lines"]
        and not any(o["test_lines"] and c["path"] in [u[0] for u in o["uses"]] for o in parts.values())
    ][:limit]  # fmt: skip
    notes = Counter(_part_of(path, names) for path, _, _ in data["todo"])
    todo = []
    for part, number in notes.most_common():
        about = parts.get(part)
        if about and about["commits"] >= max(active, 3):
            examples = [[p, line, t] for p, line, t in data["todo"] if _part_of(p, names) == part][:3]
            todo.append({"path": part, "notes": number, "commits": about["commits"], "examples": examples})
    lonely = [
        {
            "path": c["path"],
            "lines": c["lines"],
            "commits": c["commits"],
            "top_author_share": c["top_author_share"],
        }
        for c in parts.values()
        if c["commits"] >= max(active, 10) and (c["top_author_share"] or 0) >= 0.8
    ][:limit]
    return {
        "repository": repo,
        "commit": data["commit"],
        "source": data["source"],
        "disabled_tests": tests,
        "busy_and_untested": untested,
        "notes_in_active_code": todo[:limit],
        "one_person_parts": lonely,
        "issues_compared": len(issues),
        "evidence": data["evidence"],
        "note": "These are leads, not tasks. Ask a maintainer before starting. Found by reading the code, nothing was run.",
    }


def free_space_gb(trackr: Trackr) -> float:
    return shutil.disk_usage(trackr.home).free / 1024**3


def clean(trackr: Trackr) -> dict[str, Any]:
    """Delete checkouts that `structure --keep` left behind."""
    folder = trackr.home / "checkouts"
    names = sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
    for name in names:
        remove(folder / name)
    if folder.is_dir() and any(folder.iterdir()):
        raise TrackrError(f"Some files in {folder} could not be deleted.")
    return {"deleted": names}

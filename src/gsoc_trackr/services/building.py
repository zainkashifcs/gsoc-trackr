"""Build a repository, run its tests and reproduce ordinary bugs, always inside the sandbox."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from gsoc_trackr.engineering.recipes import Recipe, count_tests, custom, recipe_for
from gsoc_trackr.engineering.sandbox import Outcome, Sandbox, SandboxUnavailableError
from gsoc_trackr.repo.issues import Known, availability, collect_issue, load_issues
from gsoc_trackr.repo.names import commit_url, elsewhere, repo_key, repo_subject, repo_url
from gsoc_trackr.repo.opportunities import parts_of
from gsoc_trackr.services import engineering
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.store.database import canonical_json

METHOD = "sandbox/1"
STEPS = ("fetch", "build", "test")


def _step(outcome: Outcome) -> dict[str, Any]:
    return {
        "ok": outcome.ok,
        "exit_code": outcome.exit_code,
        "seconds": outcome.seconds,
        "stopped_by": outcome.stopped_by,
        "tail": outcome.output.strip()[-1500:],
    }


def _recipe(
    trackr: Trackr, repo: str, fetch: str | None, build: str | None, test: str | None, size_mb: int
) -> Recipe:
    url = repo_url(repo)
    if fetch or build or test:
        return custom(url, fetch=fetch or "", build=build or "true", test=test or "true", size_mb=size_mb)
    systems = engineering.structure(trackr, repo, allow_clone=True)["prerequisites"]["build_systems"]
    chosen = recipe_for([file for _, file in systems], url)
    if chosen is None:
        named = ", ".join(n for n, _ in systems) or "no known build file"
        raise TrackrError(
            f"No ready recipe for {repo} ({named}). Give the commands with --fetch, --build and --test."
        )
    return chosen


def _save_log(trackr: Trackr, repo: str, at: str, outcomes: dict[str, Outcome]) -> str:
    folder = trackr.home / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{repo_key(repo).replace('/', '__')}-{at.replace(':', '')}.log"
    body = "\n".join(
        f"##### {name}, exit {o.exit_code}, {o.seconds} s\n{o.output}" for name, o in outcomes.items()
    )
    path.write_text(body, encoding="utf-8")
    return str(path)


def build(
    trackr: Trackr,
    repo: str,
    *,
    fetch: str | None = None,
    build: str | None = None,
    test: str | None = None,
    issue: int | None = None,
    script: str | None = None,
    minutes: int = 20,
    memory_mb: int = 3500,
    size_mb: int = 3000,
) -> dict[str, Any]:
    """Fetch, build and test in a box without network after the first step. With ``script``, check a bug too.

    The script runs after the build, in the source folder, with the toolchain ready. It must end with 0 if the
    bug shows and with 1 if it does not. Anything else means that the script itself is broken. It runs twice, so
    an accident is not reported as a reproduction.
    """
    repo_url(repo)  # refuses a malformed name before anything runs
    if script and issue is None:
        raise TrackrError("Give the issue number that the script reproduces.")
    recipe = _recipe(trackr, repo, fetch, build, test, size_mb)
    wanted = Path(script).read_text(encoding="utf-8") if script else None
    outcomes: dict[str, Outcome] = {}
    try:
        with Sandbox(size_mb=recipe.size_mb) as box:
            for name in STEPS:
                outcomes[name] = box.shell(
                    getattr(recipe, name), stage="fetch" if name == "fetch" else "build", seconds=minutes * 60,
                    memory_mb=memory_mb,
                )  # fmt: skip
                if not outcomes[name].ok and name != "test":
                    break
            if wanted and "build" in outcomes and outcomes["build"].ok:
                for attempt in ("bug 1", "bug 2"):
                    outcomes[attempt] = box.shell(
                        f"cd src\n{recipe.enter}\n{wanted}", seconds=minutes * 60, memory_mb=memory_mb
                    )
            used = box.shell("du -sm /work 2>/dev/null | cut -f1 || true", seconds=60).output.split()
    except SandboxUnavailableError as error:
        raise TrackrError(str(error)) from None
    at = trackr.now
    commit = re.search(r"^[0-9a-f]{40}$", outcomes["fetch"].output, re.M)
    counts = count_tests(outcomes["test"].output) if "test" in outcomes else None
    value: dict[str, Any] = {
        "commit": commit[0] if commit else None,
        "recipe": {"name": recipe.name, **{n: getattr(recipe, n) for n in STEPS}},
        "steps": {n: _step(o) for n, o in outcomes.items() if n in STEPS},
        "tests": {"passed": counts.passed, "failed": counts.failed, "skipped": counts.skipped}
        if counts
        else None,
        "disk_mb": int(used[0]) if used and used[0].isdigit() else None,
        "limits": {"minutes": minutes, "memory_mb": memory_mb, "size_mb": recipe.size_mb},
        "log": _save_log(trackr, repo, at, outcomes),
    }
    evidence = _store(trackr, repo, "build", value, at)
    result = {"repository": repo, **value, "evidence": evidence}
    if wanted:
        runs = [o for n, o in outcomes.items() if n.startswith("bug")]
        verdict = _verdict([o.exit_code for o in runs])
        bug = {
            "issue": issue, "commit": value["commit"], "reproduced": verdict == "reproduced", "verdict": verdict, "script": wanted,
            "runs": [_step(o) for o in runs], "build": evidence,
        }  # fmt: skip
        result["bug"] = {**bug, "evidence": _store(trackr, repo, "reproduction", bug, at)}
    return result


def _verdict(codes: list[int]) -> str:
    if not codes:
        return "not tried, the build failed"
    if set(codes) == {0}:
        return "reproduced"
    if set(codes) == {1}:
        return "not shown"
    return "unstable" if set(codes) == {0, 1} else "script broken"


def _store(trackr: Trackr, repo: str, predicate: str, value: dict[str, Any], at: str) -> int:
    with trackr.store.transaction():
        source = trackr.store.add_source(
            url=commit_url(repo, value["commit"] or "HEAD"), kind="sandbox_run", observed_at=at,
            body=canonical_json(value).encode(),
        )  # fmt: skip
        return trackr.store.add_evidence(
            subject=repo_subject(repo), predicate=predicate, value=value, valid_at=at, observed_at=at,
            source=source, dated_by="observation", method=METHOD, confidence=1.0,
        )  # fmt: skip


_FILE = re.compile(r"\b[\w./-]*[\w-]+\.(?:c|cc|cpp|cxx|h|hpp|py|rs|go|java|kt|js|ts|rb|scala|jl|r)\b", re.I)


def _the_issue(trackr: Trackr, repo: str, number: int) -> Known:
    """The issue as it is now, or as it was read last if there is no access to GitHub."""
    if elsewhere(repo):
        raise TrackrError("Issues are read for GitHub only.")
    if trackr.has_token:
        if found := collect_issue(trackr.client, trackr.store, repo, number):
            return found
        raise TrackrError(f"{repo} has no open issue {number}. It may be closed, or be a pull request.")
    for known in load_issues(trackr.view, repo):
        if known[0].number == number:
            return known
    raise TrackrError(
        f"Issue {number} is not among the open ones that were read last. Set GITHUB_TOKEN to read it now."
    )


def feasibility(trackr: Trackr, repo: str, issue: int) -> dict[str, Any]:
    """Can one person do this here? Answered from the build log, the tests and the code around the issue."""
    subject = repo_subject(repo)
    about, issue_id, _ = _the_issue(trackr, repo, issue)
    builds = trackr.view.select("build", subject)
    found = engineering.structure(trackr, repo)
    good, bad, open_points = [], [], []
    if not builds:
        open_points.append(f"It has not been built here. Run `gsoc-trackr build {repo}`.")
    else:
        last = builds[-1].value
        steps = last["steps"]
        broken = next((n for n in STEPS if n in steps and not steps[n]["ok"]), None)
        if broken in ("fetch", "build"):
            why = steps[broken]["stopped_by"] or f"exit code {steps[broken]['exit_code']}"
            bad.append(f"The {broken} step failed here ({why}).")
        else:
            minutes = sum(s["seconds"] for s in steps.values()) / 60
            good.append(f"It builds here in {minutes:.0f} minutes with {last['disk_mb']} MB of disk.")
            tests = last["tests"]
            if tests is None:
                open_points.append("No test report could be read, so changes are harder to check.")
            elif tests["failed"]:
                open_points.append(f"{tests['failed']} tests fail before any change, {tests['passed']} pass.")
            else:
                good.append(f"All {tests['passed']} tests pass before any change.")
    names = {c["path"]: c for c in found["components"]}
    text = f"{about.title}\n{about.body}\n" + "\n".join(c.text for c in about.comments if c.maintainer)
    files = list(dict.fromkeys(_FILE.findall(text)))[:20]
    touched = {p for f in files for p in names if f.startswith(f"{p}/")}
    for part in sorted(touched)[:3]:
        c = names[part]
        good.append(f"It points at {part}: {c['lines']} lines, {c['authors']} authors last year.")
        if not c["test_lines"] and not any(
            part in [u[0] for u in o["uses"]] and o["test_lines"] for o in names.values()
        ):
            open_points.append(f"{part} has no tests that use it directly.")
    if not touched:
        open_points.append("The issue names no file, so finding the place is part of the work.")
    parts = parts_of(about, trackr.now)
    if parts["maintainer_interest"]:
        good.append("A maintainer has taken part in the discussion.")
    else:
        open_points.append("No maintainer has said that this is wanted.")
    if parts["undecided"]:
        bad.append(
            "Its labels or its title say that a decision is still missing."
            if parts["undecided"] == 1
            else "It may wait for other work."
        )
    state = availability(about, trackr.now)
    if state.state != "free":
        bad.append(f"It is {state.state}: {'; '.join(state.reasons)}.")
    open_points += [f"{note[0].upper()}{note[1:]}." for note in state.notes]
    bugs = [b for b in trackr.view.select("reproduction", subject) if b.value["issue"] == issue]
    if bugs:
        shown = bugs[-1].value["reproduced"]
        (good if shown else open_points).append(
            "The bug was reproduced here."
            if shown
            else f"The last attempt to reproduce the bug here ended with: {bugs[-1].value['verdict']}."
        )
    verdict = "blocked" if bad else "ready" if builds and len(open_points) <= 1 else "possible"
    return {
        "repository": repo,
        "issue": issue,
        "title": about.title,
        "url": about.url,
        "verdict": verdict,
        "for": good,
        "against": bad,
        "open": open_points,
        "evidence": [issue_id, found["evidence"], *(b.id for b in builds[-1:]), *(b.id for b in bugs[-1:])],
    }

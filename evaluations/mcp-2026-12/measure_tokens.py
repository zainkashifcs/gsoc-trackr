"""Measure recommendation output against the eight repaired-run captures, offline.

    uv run python evaluations/mcp-2026-12/measure_tokens.py --captures FOLDER

FOLDER is the --work directory used by repaired-2026-12/run.py. The tracked
result.json records lengths and issue checks. Its companion PERSON-new.txt
files contain the original stdout followed by a blank line and stderr. Replay
only the fields visible on stdout, using the report to cross-check repositories
and issues. Read timestamps and rule dates absent from the capture stay absent.

With --inputs FOLDER, render the original service JSON (PERSON-new.json) if
it was also saved. The historical runner did not save these files by default.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from statistics import mean
from typing import Any

from gsoc_trackr.render_strategy import recommend

BASELINE = Path(__file__).resolve().parents[1] / "repaired-2026-12" / "result.json"
HEADER = re.compile(r"^(?P<name>\S.*?) \((?P<id>[\w-]+)\), score (?P<score>[\d.]+)$", re.M)
CHANCE = re.compile(r"Takes part in (\d+): (\d+)%\. Basis: (.+)\. Record: (\S+)")
BASIS = re.compile(r"of (\d+) earlier cases? with (.+), (\d+)% took part the next year")
REPO = re.compile(r"Repository: (\S+) \((.*)\)\.(?: Also: (.+))?")
HEALTH = re.compile(
    r"Newcomers since (\S+): (\d+) first pull requests?, (\d+) merged(?: \((\d+) of them by hand\))?,"
    r" (\d+) open; answered in 7 days (.+), merged in 30 days (.+)\. (\S+)"
)
TOPICS = {
    "AI-made code": "code", "pull request text": "pull_request_text", "disclosing AI use": "disclosure",
    "AI in proposals": "proposal", "contact": "early_contact", "a task before applying": "entry_task",
}
RULE = re.compile(r'Rule on ([^:,]+)(?:, ([^:]+))?: (.*?)"(.*)" (https?://\S+)(?: under "(.*)")?')
ISSUE = re.compile(r"Issue, ([^:]+): #(\d+) (.+) (https?://\S+)(?: \((.*)\))?")
NEWS = re.compile(r'About (\d+)(?:, ([^:]+))?: "(.*)" (\S+) \(([^)]+)\)')
YEAR = re.compile(r" \((20\d{2})\)(?:; |$)")
DATE = re.compile(r"\b20\d\d-\d\d-\d\d\b")
# Approximate cl100k's pre-tokenisation. Estimate longer alphabetic chunks as
# subwords and non-ASCII chunks by UTF-8 byte length. No vocabulary is bundled.
CHUNKS = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")


def estimated_tokens(text: str) -> int:
    return sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in CHUNKS.findall(text))


def rate(text: str) -> dict[str, float] | None:
    values = re.findall(r"(\d+)%", text)
    return dict(zip(("estimate", "low", "high"), (int(s) / 100 for s in values), strict=True)) if values else None


def recent_projects(text: str) -> list[list[str | None]]:
    start, projects = 0, []
    for found in YEAR.finditer(text):
        projects.append([text[start:found.start()], found[1], None])
        start = found.end()
    return projects


def policy_rule(row: dict[str, Any], match: re.Match[str]) -> None:
    name, stance, contact, excerpt, url, under = match.groups()
    q: dict[str, Any] = {"quote": excerpt, "url": url, "under": under or ""}
    if days := DATE.findall(contact):
        if "after" in contact:
            q["window"] = {"from": None, "to": days[0]}
        else:
            q["window"] = {"from": days[0], "to": days[1] if len(days) == 2 else None}
    row.setdefault("policy", {"topics": {}})["topics"][TOPICS[name]] = {
        "stance": stance or "not judged", "quotes": [q],
    }


def issue_line(row: dict[str, Any], line: str) -> None:
    issues = row.setdefault("issues", {"issues": []})["issues"]
    if found := ISSUE.fullmatch(line.strip()):
        state, number, title, url, reasons = found.groups()
        issues.append({"availability": state, "number": int(number), "title": title, "url": url,
                       "reasons": reasons.split("; ") if reasons else [], "weak_points": [], "notes": [],
                       "last_comment": None})
    elif not issues:
        raise ValueError(f"Issue detail without an issue: {line}")
    elif line.strip().startswith("against it: "):
        issues[-1]["weak_points"] = line.strip().split(": ", 1)[1].split(", ")
    elif line.strip().startswith("note: "):
        issues[-1]["notes"].append(line.strip().split(": ", 1)[1])
    elif comment := re.fullmatch(r'last comment, by (.*?) on (\S+): "(.*)"', line.strip()):
        issues[-1]["last_comment"] = {"by_maintainer": comment[1] == "a maintainer", "at": comment[2], "text": comment[3]}
    else:
        raise ValueError(f"Unrecognised issue detail: {line}")


def read_row(header: re.Match[str], body: str) -> dict[str, Any]:
    row = {**header.groupdict(), "final_score": float(header["score"]), "basis": None, "similar_projects": [],
           "against": [], "problems": [], "repository_against": []}
    coming: dict[str, Any] = {"year": 2027, "said": [], "pages": [], "read": []}
    for line in body.splitlines():
        if not line:
            continue
        if line.startswith("    ") or line.startswith("  Issue, "):
            issue_line(row, line)
            continue
        line = line.strip()
        if found := CHANCE.fullmatch(line):
            row.update(chance=int(found[2]) / 100, archive_url=found[4])
            if history := BASIS.fullmatch(found[3]):
                row["basis"] = {"cases": int(history[1]), "record": history[2], "share": int(history[3]) / 100}
        elif line.startswith("Fits: "):
            languages, _, projects = line.removeprefix("Fits: ").partition(". Past projects: ")
            row["shared_languages"] = [] if languages == "no shared language on record" else languages.split(", ")
            row["similar_projects"] = recent_projects(projects)
        elif found := REPO.fullmatch(line):
            repo = found[1].removeprefix("https://").removeprefix("github.com/")
            reasons = found[2].split("; ") if found[2] != "the only one" else []
            row.update(repository=repo, repository_why=reasons, other_repositories=(found[3] or "").split(", ") if found[3] else [])
        elif found := HEALTH.fullmatch(line):
            since, sample, merges, by_hand, opened, answer, merge, url = found.groups()
            row["health"] = {"window": [since], "source": url, "note": "", "newcomers": {
                "first_pull_requests": int(sample), "merged": int(merges), "still_open": int(opened),
                "merged_by_hand": int(by_hand or 0), "answered_within_7_days": rate(answer),
                "merged_within_30_days": rate(merge),
            }}
        elif found := RULE.fullmatch(line):
            policy_rule(row, found)
        elif found := NEWS.fullmatch(line):
            coming["said"].append({"about": found[2] or "mention", "quote": found[3], "url": found[4], "at": found[5]})
        elif line.startswith("Page for "):
            coming["pages"].append(line.split(": ", 1)[1])
        elif line.startswith("About 2027: nothing yet on "):
            coming["read"] = line.split("nothing yet on ", 1)[1].split(", ")
        elif line.startswith("About 2027:") and "could not be read" in line:
            pass
        elif line.startswith("Against: "):
            warning = line.removeprefix("Against: ")
            row["against"].append(warning)
            if warning.startswith(("mostly ", "no change since", "it takes no")):
                row["repository_against"].append(warning)
        elif line.startswith("Not checked: "):
            row["problems"].append(line.removeprefix("Not checked: "))
        elif line.startswith("No rule found on: "):
            row.setdefault("policy", {"topics": {}})
        elif "health" in row and not row["health"]["note"]:
            row["health"]["note"] = line
        else:
            raise ValueError(f"Unrecognised recommendation line: {line}")
    row["coming"] = coming
    return row


def replay(stdout: str) -> dict[str, Any]:
    lines = stdout.splitlines()
    foot = next(i for i, line in enumerate(lines) if line.startswith("Free issues are open"))
    body = "\n".join(lines[1:foot])
    also, _, trailing = body.partition("Also measured:\n")
    ranked, _, late = also.partition("\nNot finished after ")
    other, _, other_late = trailing.partition("\nNot finished after ")
    headings = list(HEADER.finditer(ranked))
    rows = [read_row(h, ranked[h.end():headings[i + 1].start() if i + 1 < len(headings) else len(ranked)])
            for i, h in enumerate(headings)]
    data: dict[str, Any] = {"profile": lines[0].removeprefix("Profile: "), "recommended": rows,
                            "test": [], "note": lines[-1], "proposal_rule": None, "also_checked": []}
    for entry in other.splitlines():
        if found := re.fullmatch(r"  - (.*) ([\d.]+): (.*)", entry):
            data["also_checked"].append({"name": found[1], "score": float(found[2]), "why_not": found[3].split("; ")})
    if late or other_late:
        seconds, names = (late or other_late).split(" seconds: ", 1)
        data.update(seconds=float(seconds), not_finished=names.split(". Run the same command again", 1)[0].split(", "))
    for line in lines[foot + 1:]:
        if contact := re.fullmatch(r'Before the first pull request, Google says: "(.*)" (\S+)', line):
            data["contact_first"] = {"quote": contact[1], "url": contact[2]}
        elif limit := re.fullmatch(r'Google allows (\d+) proposals?: "(.*)" (\S+)', line):
            data["proposal_rule"] = {"count": int(limit[1]), "quote": limit[2], "url": limit[3]}
        elif line.startswith("Tested on "):
            data["test"] = [
                {"forecasts": int(n), "from": int(low) / 100, "to": int(high) / 100, "came_true": int(rate_) / 100}
                for n, low, high, rate_ in re.findall(r"of (\d+) forecasts from (\d+)% to (\d+)%, (\d+)% came true", line)
            ]
    return data


def check_facts(run: dict[str, Any], data: dict[str, Any], summary: str, full: str) -> tuple[int, int]:
    assert len(data["recommended"]) == run["organisations"], run["person"]
    for row in data["recommended"]:
        for fact in (row["name"], row["archive_url"], (row.get("health") or {}).get("source")):
            assert not fact or (fact in summary and fact in full), (run["person"], fact)
        for topic, rule in (row.get("policy") or {}).get("topics", {}).items():
            if not rule["quotes"]:
                continue
            first = next((q for q in rule["quotes"] if q.get("window")), rule["quotes"][0])
            if rule["stance"] == "banned" or topic in ("early_contact", "disclosure", "entry_task"):
                assert first["url"] in full and first["url"] in summary, (run["person"], topic)
            if first.get("window"):
                for date in filter(None, first["window"].values()):
                    assert date in summary and date in full, (run["person"], date)
    assert summary.count("[BAN]") >= sum(
        rule["stance"] == "banned" for row in data["recommended"]
        for rule in (row.get("policy") or {}).get("topics", {}).values() if rule["quotes"]
    )
    for repo in run["repositories"]:
        assert f"https://github.com/{repo}" in summary and f"https://github.com/{repo}" in full, (run["person"], repo)
    issues = [i["issue"].replace("#", "/issues/") for i in run["issues"] if i.get("offered", True)]
    for issue in issues:
        assert f"https://github.com/{issue}" in full, (run["person"], issue)
    retained = sum(f"https://github.com/{issue}" in summary for issue in issues)
    assert retained == min(5, len(issues)), (run["person"], retained, len(issues))
    assert summary.count("[verified free]") + summary.count("[unverified]") <= 5
    return retained, len(issues)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--captures", required=True, type=Path, help="folder with the original PERSON-new.txt files")
    parser.add_argument("--inputs", type=Path, help="optional folder with saved PERSON-new.json service results")
    args = parser.parse_args()
    report = json.loads(BASELINE.read_text(encoding="utf-8"))
    repaired = [run for run in report["runs"] if run["version"] == "new"]
    assert len(repaired) == 8
    values, retained, total = [], 0, 0
    print(f"{'Profile':<10} {'Old chars':>10} {'Summary':>10} {'Full':>10} {'Old est.':>10} {'Summary':>10} {'Full':>10}")
    for run in repaired:
        key = f"{run['person']}-new"
        path = args.captures / f"{key}.txt"
        if not path.is_file():
            parser.error(f"missing original capture {path}. result.json contains counts only.")
        size = run["characters"]
        captured = path.read_text(encoding="utf-8")
        stdout = captured[:size]
        assert captured[size:size + 1] == "\n" and stdout.endswith("\n") and "\nChances are about" in stdout, path
        data = json.loads((args.inputs / f"{key}.json").read_text(encoding="utf-8")) if args.inputs else replay(stdout)
        summary, full = (recommend(data, detail=detail) for detail in ("summary", "full"))
        kept, seen = check_facts(run, data, summary, full)
        retained, total = retained + kept, total + seen
        row = (len(stdout), len(summary), len(full), *(estimated_tokens(t) for t in (stdout, summary, full)))
        values.append(row)
        print(f"{run['person']:<10}" + "".join(f" {n:>10,}" for n in row))
    old, summary, full, old_tokens, summary_tokens, full_tokens = means = tuple(map(mean, zip(*values, strict=True)))
    print(f"{'Mean':<10}" + "".join(f" {n:>10,.2f}" for n in means))
    print(f"Summary reduction: {1 - summary / old:.2%} characters, {1 - summary_tokens / old_tokens:.2%} estimated tokens.")
    print(f"Full reduction: {1 - full / old:.2%} characters, {1 - full_tokens / old_tokens:.2%} estimated tokens.")
    print(f"Characters / 4: {old / 4:,.2f} old, {summary / 4:,.2f} summary, {full / 4:,.2f} full.")
    print(f"Verified organisation names, repository and evidence URLs, bans and explicit contact windows. "
          f"Retained {retained}/{total} saved issues under the five-issue cap; full retained all {total}.")


if __name__ == "__main__":
    main()

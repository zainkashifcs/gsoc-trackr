"""Run `recommend` of two versions for the people in people.json and check the answers. See PLAN.md.

    python run.py --old FOLDER --new FOLDER --work FOLDER --out FILE

FOLDER holds a checkout with its environment. GITHUB_TOKEN is a token without scopes.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "benchmarks"))
import check_issue  # noqa: E402

VERSIONS = {
    "old": ("gsoc-radar", "GSOC_RADAR_GITHUB_TOKEN"),
    "new": ("gsoc-trackr", "GSOC_TRACKR_GITHUB_TOKEN"),
}
LIMIT = 600
_ISSUE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")
_REPOSITORY = re.compile(r"^\s*Repository:?\s+(?:https://github\.com/)?([\w.-]+/[\w.-]+)", re.M)


def run(version, folder, home, *arguments, limit=LIMIT):
    name, variable = VERSIONS[version]
    env = {**os.environ, variable: os.environ["GITHUB_TOKEN"], "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    command = ["uv", "run", "--offline", name, "--home", str(home), *arguments]
    began = time.monotonic()
    try:
        done = subprocess.run(command, cwd=folder, env=env, capture_output=True, encoding="utf-8", timeout=limit,
                              stdin=subprocess.DEVNULL)  # fmt: skip
        out, err, code = done.stdout, done.stderr, done.returncode
    except subprocess.TimeoutExpired:
        out, err, code = "", f"stopped after {limit} seconds", None
        subprocess.run(["taskkill", "/F", "/IM", f"{name}.exe"], capture_output=True)
    return {"exit": code, "seconds": round(time.monotonic() - began, 1), "text": out, "errors": err[-600:]}


def toml(person, version):
    about = {k: v for k, v in person["about"].items() if version == "new" or k != "experience"}
    lines = ["[languages]", *(f'"{k}" = {v}' for k, v in person["languages"].items()), "", "[about]"]
    return "\n".join([*lines, *(f"{k} = {json.dumps(v)}" for k, v in about.items())]) + "\n"


def looked_up(reference, now):
    """The independent check, and whether something has to be cleared up first."""
    found = check_issue.check(reference, now)
    base = "/repos/" + reference.replace("#", "/issues/")
    issue, _ = check_issue.get(base)
    comments = check_issue.everything(f"{base}/comments?per_page=100")
    staff = {"OWNER", "MEMBER", "COLLABORATOR"}
    lately = [
        c for c in comments
        if check_issue.when(c["created_at"]) > now - timedelta(days=30) and c["author_association"] not in staff
        and c["user"]["type"] != "Bot" and c["user"]["login"] != issue["user"]["login"]
    ]  # fmt: skip
    newest = max([issue["created_at"], *(c["created_at"] for c in comments)])
    silent = check_issue.when(newest) < now - timedelta(days=730)
    return {**found, "stranger_wrote_lately": bool(lately), "silent_for_two_years": silent}


def judged(answer, now):
    text = answer["text"].partition("Also measured")[0]
    organisations = re.split(r"\n(?=\S[^\n]*\([\w-]+\), score )", text)[1:]
    repositories = _REPOSITORY.findall(text)
    issues = [looked_up(f"{r}#{n}", now) for r, n in dict.fromkeys(_ISSUE.findall(text))]
    pushed = {r: check_issue.get(f"/repos/{r}")[0]["pushed_at"] for r in dict.fromkeys(repositories)}
    old = [r for r, at in pushed.items() if check_issue.when(at) < now - timedelta(days=90)]
    next_year = [o for o in organisations if re.search(r"(?:About|Page for) 2027(?!: nothing)", o)]
    contact = [o for o in organisations if re.search(r'Rule on contact|early contact: [^\n]*"', o)]
    tasks = [o for o in organisations if "Rule on a task before applying" in o]
    return {
        "organisations": len(organisations), "measured": sum("Newcomers since" in o for o in organisations),
        "characters": len(answer["text"]), "repositories": pushed, "no_push_for_90_days": old, "issues": issues,
        "about_2027": len(next_year), "contact_quoted": len(contact), "task_quoted": len(tasks),
    }  # fmt: skip


def inputs(version, folder, home, work):
    """The four inputs on which agents lost calls."""
    entry = {
        "languages": {"python": 2},
        "about": {"interests": "databases", "experience": "beginner", "project_hours": 175},
    }
    file = work / "profile.json"
    file.write_text(
        json.dumps({"languages": {"python": 2}, "about": {"interests": "databases"}}), encoding="utf-8"
    )
    words = {"languages": {"python": "comfortable"}, "about": {"interests": "databases"}}
    tried = {
        "country as its people write it": ("size", "--country", "Türkiye", "--hours", "20"),
        "profile in a JSON file": ("match", "--profile", str(file)),
        "profile with entries it does not know": ("match", "--profile", json.dumps(entry)),
        "levels in words": ("match", "--profile", json.dumps(words)),
    }
    results = {name: run(version, folder, home, *a, limit=120) for name, a in tried.items()}
    return {name: {"accepted": r["exit"] == 0, "errors": r["errors"][-200:]} for name, r in results.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--old", "--new", "--work", "--out"):
        parser.add_argument(name, type=Path, required=True)
    options = parser.parse_args()
    options.work.mkdir(parents=True, exist_ok=True)
    folders, result = (
        {"old": options.old, "new": options.new},
        {"started_at": datetime.now(UTC).isoformat(), "runs": []},
    )
    for version, folder in folders.items():
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=folder, capture_output=True, text=True, check=True
        )
        first = run(version, folder, options.work / f"home-{version}", "update")
        result[version] = {"commit": sha.stdout.strip(), "update": [first["exit"], first["seconds"]],
                           "inputs": inputs(version, folder, options.work / f"home-{version}", options.work)}  # fmt: skip
    for who, person in json.loads((HERE / "people.json").read_text(encoding="utf-8")).items():
        for version, folder in folders.items():
            file = options.work / f"{who}-{version}.toml"
            file.write_text(toml(person, version), encoding="utf-8")
            answer = run(
                version, folder, options.work / f"home-{version}", "recommend", "--profile", str(file)
            )
            (options.work / f"{who}-{version}.txt").write_text(
                answer["text"] + "\n" + answer["errors"], encoding="utf-8"
            )
            row = {"person": who, "version": version, "exit": answer["exit"], "seconds": answer["seconds"]}
            try:
                row |= (
                    judged(answer, datetime.now(UTC)) if answer["exit"] == 0 else {"errors": answer["errors"]}
                )
            except Exception as error:  # the run counts, and the check is made again by hand
                row["check_failed"] = repr(error)
            result["runs"].append(row)
            options.out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
            print(
                who,
                version,
                row["exit"],
                row["seconds"],
                row.get("measured"),
                len(row.get("issues", [])),
                flush=True,
            )


if __name__ == "__main__":
    main()

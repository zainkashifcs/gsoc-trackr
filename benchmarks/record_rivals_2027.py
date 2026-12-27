"""Record what the other tools forecast for 2027, for the prospective test of PROTOCOL.md section 4.

    uv run python benchmarks/record_rivals_2027.py --out FOLDER [--note TEXT]

Each tool runs once, in a new workspace of the sandbox, from the commit that was audited and with the
command its own documents or code give. The files it writes go to FOLDER, which stays out of version
control. The result file keeps the command, the commit, the hash of each file and, where the licence allows
it, the name and the value of every organisation in the order of the tool.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "agents")]

import ledger  # noqa: E402
from box_shell import DISTRO, in_box  # noqa: E402

WORK = "/var/lib/gsoc-radar/work"
Rows = list[tuple[str, float | None]]
FETCH = (
    "set -e; cd /work; rm -rf src; mkdir src;"
    " curl -fsSL https://codeload.github.com/{repo}/tar.gz/{commit} | tar -xz --strip-components=1 -C src; cd src; "
)


def _table(name: str, value: str) -> Callable[[bytes], Rows]:
    def read(body: bytes) -> Rows:
        rows = csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
        return [(row[name], float(row[value])) for row in rows]

    return read


def _json_list(value: Callable[[Mapping[str, Any]], float | None], key: str = "") -> Callable[[bytes], Rows]:
    def read(body: bytes) -> Rows:
        told = json.loads(body)
        return [(row["name"], value(row)) for row in (told[key] if key else told)]

    return read


HEMANT = """.venv/bin/python - <<'STEP'
import asyncio, json
from gsoc_radar.gsoc_fetcher import GSoCFetcher
found = asyncio.run(GSoCFetcher().get_predicted_organizations(force_refresh=True))
json.dump(found, open("/work/predicted.json", "w"), default=str)
STEP"""

# ``states`` says how PROTOCOL.md section 4 scores the values.
TOOLS: Mapping[str, dict[str, Any]] = {
    "anandkaranubc/git-into-gsoc": {
        "commit": "e60c3a5c1d4d3e7a17019ed1058de1422e14555a (package 0.30.0)",
        "licence": "MIT",
        "command": "set -e; export GIG_DATA_DIR=$(mktemp -d) GIG_CACHE_DIR=$(mktemp -d) GIG_USE_GH_CLI=false;"
        " uvx git-into-gsoc@0.30.0 orgs --year 2027 --limit 10000 --output json > /work/orgs.json",
        "files": ("orgs.json",),
        "states": "order",
        "says": "The list is the official one of 2026, 'the best predictor of who returns'. Its order is"
        " meant as a fit, not as a chance.",
        "read": _json_list(lambda row: None, "organizations"),
    },
    "ChetanDevv06/gsoc-2027-org-predictor": {
        "commit": "1b3e8f398a3a91292bb619cf8b520da88781af20",
        "licence": "MIT",
        "command": "uv venv -q --python 3.12 .venv;"
        " uv pip install -q --python .venv/bin/python requests pandas scikit-learn==1.10.0;"
        " mkdir -p data/raw data/processed; (cd scripts && ../.venv/bin/python importer.py);"
        " .venv/bin/python scripts/build_features.py; .venv/bin/python scripts/train_model.py",
        "files": ("src/data/processed/predictions_2027.csv", "src/data/raw/organizations.json"),
        "states": "probability",
        "read": _table("name", "prob_2027"),
    },
    "starDust1703/Orglytics": {
        "commit": "b20139be59497c7a925291454edc9d2d12c21cd9",
        "licence": None,
        "command": "cp src/backend/gsoc_t_year_predictions.csv /work/published.csv",
        "files": ("published.csv",),
        "states": "probability",
        "read": _table("Organization", "Probability 2027"),
    },
    "hemant-rgb/gsoc-2027-radar": {
        "commit": "f018732bc0fb6f88ba14f176c01a04e448e960da",
        "licence": "MIT",
        "command": "uv venv -q --python 3.12 .venv; uv pip install -q --python .venv/bin/python -e .; "
        + HEMANT,
        "files": ("predicted.json",),
        "states": "order",
        "read": _json_list(lambda row: float(row["prediction_score"])),
    },
    "AmrendraTheCoder/orgscout": {
        "commit": "9fb11bef4b5de72d8fcd65ae52f12fd1b411c64c",
        "licence": "MIT",
        "command": "python3 -m orgscout fetch;"
        " python3 -m orgscout rank --skills python --all --top 100000 --json > /work/rank.json",
        "files": ("rank.json",),
        "states": "order",
        "read": _json_list(lambda row: row["parts"]["reliability"]),
    },
}


def _copy_out(workspace: str, file: str) -> bytes:
    path = f"{WORK}/{workspace}/{file}"
    done = subprocess.run(  # noqa: S603
        ["wsl.exe", "-d", DISTRO, "-u", "root", "--exec", "cat", "--", path],  # noqa: S607
        capture_output=True, check=True,
    )  # fmt: skip
    return done.stdout


def _numbers(rows: Iterable[tuple[str, float | None]]) -> dict[str, Any]:
    values = [value for _, value in rows if value is not None]
    return {"lowest": min(values), "highest": max(values), "sum": sum(values)} if values else {}


def record(repo: str, tool: Mapping[str, Any], out: Path) -> dict[str, Any]:
    workspace = "rec27-" + re.sub(r"[^\w.-]", "-", repo)
    commit = tool["commit"]
    whole = re.fullmatch(r"[0-9a-f]{40}", commit)
    command = (FETCH.format(repo=repo, commit=commit) if whole else "") + tool["command"]
    started = time.monotonic()
    code, output = in_box(workspace, command, 1800)
    told: dict[str, Any] = {
        "commit": commit, "licence": tool["licence"], "command": command, "workspace": workspace,
        "states": tool["states"], "says": tool.get("says", ""), "exit": code, "seconds": round(time.monotonic() - started, 1),
    }  # fmt: skip
    if code:
        return {**told, "error": output[-1500:]}
    folder = out / workspace
    folder.mkdir(parents=True, exist_ok=True)
    bodies = {file: _copy_out(workspace, file) for file in tool["files"]}
    for file, body in bodies.items():
        (folder / Path(file).name).write_bytes(body)
    rows = tool["read"](bodies[tool["files"][0]])
    return {
        **told,
        "files": {f: {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)} for f, b in bodies.items()},
        "organisations": len(rows),
        "different_names": len({name for name, _ in rows}),
        **_numbers(rows),
        "rows": [list(row) for row in rows] if tool["licence"] else "not published: the tool has no licence",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="folder outside version control")
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started = time.monotonic()
    body = {repo: record(repo, tool, options.out) for repo, tool in TOOLS.items()}
    path = ledger.record("rivals-2027", body, note=options.note, seconds=time.monotonic() - started)
    for repo, told in body.items():
        sys.stdout.write(f"{repo}: {told.get('organisations', told.get('error'))}\n")
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

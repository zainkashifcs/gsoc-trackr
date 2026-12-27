"""What other tools say about a project's AI rules, for PROTOCOL.md section 7.

Four tools read such rules. Each runs in the sandbox of tools/competitor-run.sh with the command its own
documents give. Only ahmad-punch/contrib-scout turns what it reads into a label. The others hand sentences
or whole files to the reader, so only the passages they show can be compared.
"""

from __future__ import annotations

import base64
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "agents")]

from box_shell import in_box  # noqa: E402

CODE = {
    "ban": ("banned",),
    "restricted": ("restricted",),
    # The tool says nothing about permission here, so both readings of a bare duty to disclose are accepted.
    "disclose-required": ("allowed", "mentioned"),
    "disclose-encouraged": ("allowed", "mentioned"),
    "encouraged": ("allowed",),
}
DISCLOSURE = {"disclose-required": ("required",), "disclose-encouraged": ("mentioned",)}
SILENT = ("not stated",)


def blob(repo: str, path: str) -> str:
    """Address of a file at the newest commit, on GitHub or on the GitLab server that ``repo`` names."""
    if repo.count("/") > 1:
        return f"https://{repo}/-/blob/HEAD/{path}"
    return f"https://github.com/{repo}/blob/HEAD/{path}"


def git_into_gsoc(raw: str, repo: str) -> dict[str, Any]:
    found = [p for p in json.loads(raw).get("policies", []) if p["kind"] == "ai"]
    return {"quotes": [{"quote": p["text"], "url": blob(repo, p["source"])} for p in found]}


def ahmad_punch(raw: str, repo: str) -> dict[str, Any]:
    told = json.loads(raw)
    entry = told["recorded"].get("entry") if told["recorded"]["status"] == "found" else None
    stance = entry["stance"] if entry else told["scan"]["stance"]
    quotes = [{"quote": e["text"], "url": blob(repo, e["file"])} for e in told["scan"]["evidence"]]
    if entry and entry.get("quote"):
        # Some recorded entries are summaries, and the tool marks them so. They are not quotations.
        row = {"quote": entry["quote"], "url": entry["sourceUrl"]}
        quotes.append(row if entry.get("quoteKind") == "verbatim" else {**row, "summary": True})
    labels = {"code": CODE.get(stance, SILENT), "disclosure": DISCLOSURE.get(stance, SILENT)}
    return {"quotes": quotes, "labels": labels, "stance": stance, "recorded": bool(entry)}


def freesialuo(raw: str, repo: str) -> dict[str, Any]:
    return {"files": [{"path": f["path"], "text": f.get("text") or ""} for f in json.loads(raw)["files"]]}


def xblwh(raw: str, repo: str) -> dict[str, Any]:
    found = json.loads(raw)["policy"]["findings"]
    return {"quotes": [{"quote": f["quote"], "url": f["url"].partition("#")[0]} for f in found]}


# Its answer ends with the advice to read the files it links to as well, with --path. This does so for the
# first eight links into the same repository that are about contributing or about AI.
FOLLOW = """python3 - <<'STEP'
import json, re, subprocess
def ask(*more):
    done = subprocess.run(["/work/cs-bin", "policy", "{repo}", *more], capture_output=True, text=True)
    if done.returncode: raise SystemExit(done.stderr)
    return json.loads(done.stdout)
first = ask()
about = re.compile(r"polic|contribut|gsoc|(?<![a-z])(?:ai|llm)(?![a-z])", re.I)
links = [x for x in first["links"] if "://" not in x and about.search(x)][:8]
more = ask(*[y for x in links for y in ("--path", x)])["files"] if links else []
known = {{f["path"] for f in first["files"]}}
print(json.dumps({{"files": first["files"] + [f for f in more if f["path"] not in known]}}))
STEP"""

TOOLS: Mapping[str, dict[str, Any]] = {
    "anandkaranubc/git-into-gsoc": {
        "workspace": "arm-a1",
        "command": "git-into-gsoc orient {repo} --output json",
        "read": git_into_gsoc,
        "gitlab": True,
    },
    "ahmad-punch/contrib-scout": {
        "workspace": "rb-ahmad-punch__contrib-scout",
        "files": {"recorded.mjs": "/work/out/recorded.mjs"},
        "command": "node /work/out/recorded.mjs {repo}",
        "read": ahmad_punch,
    },
    "freesialuo/contrib-scout": {
        "workspace": "rb-freesialuo__contrib-scout",
        "files": {"gh": "/work/out/gh"},
        "command": "chmod +x /work/out/gh; export CONTRIB_SCOUT_GH=/work/out/gh; " + FOLLOW,
        "read": freesialuo,
    },
    "xblwh/contrib-scout": {
        "workspace": "xblwh-scout",
        "command": "cd /work/src && python3 -m contrib_scout research {repo} --limit 1 --no-source-hints"
        " --format json --out /work/tmp/found.json >/dev/null && cat /work/tmp/found.json",
        "read": xblwh,
    },
}


def install(tool: Mapping[str, Any]) -> None:
    for name, target in tool.get("files", {}).items():
        text = (HERE / "policy" / name).read_text(encoding="utf-8")
        packed = base64.b64encode(text.encode()).decode()
        code, output = in_box(tool["workspace"], f"echo {packed} | base64 -d > {target}", 60)
        if code:
            raise SystemExit(f"{name} could not be put into the sandbox: {output[-300:]}")


def ask(tool: Mapping[str, Any], places: Mapping[str, str]) -> dict[str, Any]:
    """One project put to one tool. ``places`` holds its address and, if that is not GitHub, its mirror."""
    repo = places["home"] if tool.get("gitlab") else places["github"]
    if not re.fullmatch(r"[\w./-]+", repo):
        raise ValueError(f"not a repository address: {repo}")
    code, output = in_box(tool["workspace"], tool["command"].format(repo=repo), 300)
    start = output.find("{")
    try:
        if code or start < 0:
            raise ValueError(f"exit {code}")
        raw = json.dumps(json.JSONDecoder().raw_decode(output[start:])[0])
        return {"repository": repo, **tool["read"](raw, repo), "characters": len(raw)}
    except (ValueError, KeyError, TypeError) as problem:
        return {"repository": repo, "error": f"{type(problem).__name__}: {problem}", "output": output[-500:]}

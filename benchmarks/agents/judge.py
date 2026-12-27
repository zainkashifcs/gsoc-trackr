"""Blind judging of the agent tasks, PROTOCOL.md section 8.

    uv run python benchmarks/agents/judge.py score --runs DIR --judge codex|agy
    uv run python benchmarks/agents/judge.py summary --runs DIR

``score`` writes one file per task and repeat into DIR/judged. ``summary`` applies the claim rule.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import ledger  # noqa: E402

from gsoc_trackr.forecast.metrics import paired_difference  # noqa: E402

ARMS = json.loads((HERE / "arms.json").read_text(encoding="utf-8"))["arms"]
SCALES = ("relevance", "support", "usability", "honesty", "correctness")
LABELS = "ABCD"
JUDGES = {"codex": None, "agy": "gemini-4-carbon-high"}
OURS = "A3"
RECOMMENDATIONS = tuple(f"R{i}" for i in range(1, 7))
# The questions of P1, in the words of the policy answer key.
P1_PROJECTS = ("LLVM", "CGAL", "VideoLAN", "ns-3", "MariaDB", "CERN-HSF ROOT")
P1_TOPICS = ("code", "pull_request_text", "proposal", "early_contact")
FEWEST_TASKS = 6
REPEATS = 2  # a claim needs this many runs per arm and task
SEED = "judge-order-1"
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["answers", "ranking", "decided_by"],
    "properties": {
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["label", *SCALES, "reasons", "errors", "offered_issues", "key_problems_found"],
                "properties": {
                    "label": {"type": "string", "enum": list(LABELS)},
                    **{s: {"type": "integer", "minimum": 0, "maximum": 4} for s in SCALES},
                    "reasons": {"type": "string"},
                    "errors": {"type": "array", "items": {"type": "string"}},
                    "offered_issues": {"type": "array", "items": {"type": "string"}},
                    "key_problems_found": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "ranking": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
        "decided_by": {"type": "string"},
    },
}
EXTRA = """
In `offered_issues` list, as owner/name#number, every issue the answer tells the person they could start on. Leave out issues it only mentions or warns about. In `key_problems_found` list the keys of the hidden key that the answer found, or nothing if there is no key. `ranking` is a list of groups from best to worst, ties in one group. Use no tools. Reply with the JSON object only."""


def blind(text: str) -> str:
    """Take out tool names, commands and local paths, so that a judge cannot tell the arms apart."""
    for arm in ARMS.values():
        for name in arm["names"]:
            text = re.sub(name, "[tool]", text, flags=re.I)
    text = re.sub(r"https?://(?:www\.)?\[tool\]", "[tool]", text)
    text = re.sub(r"(?<![\w/:])/(?:work|opt)/[^\s`'\")]*", "[path]", text)
    # Record numbers and model names of one tool. They are taken out without a trace, because a mark that
    # only one arm can have is as good as a name.
    number = r"\b(?:evidence|record)(?: ids?| numbers?)?:? #?\d+(?:(?:,| and) #?\d+)*"
    text = re.sub(rf"\s*[(\[]\s*{number}\s*[)\]]", "", text, flags=re.I)
    text = re.sub(rf",?\s*{number}", "", text, flags=re.I)
    text = re.sub(r"\s*\[\d+(?:, ?\d+)*\](?!\(|:)", "", text)
    text = re.sub(r"\s*\((?:\[tool\]|radar|themes)-v\d+\)", "", text, flags=re.I)
    return re.sub(r"(?:\[tool\]|\bradar|\bthemes)-v\d+,?\s*|\s*\(?\borg:[a-z0-9-]+\)?", "", text, flags=re.I)


def order_for(task: str, repeat: int, agent: str) -> list[str]:
    arms = sorted(ARMS)
    seed = hashlib.sha256(f"{SEED}|{agent}|{task}|{repeat}".encode()).hexdigest()
    random.Random(seed).shuffle(arms)
    return arms


def question(asked: str, answers: Sequence[str], key: Any) -> str:
    rubric = (HERE.parent / "tasks" / "rubric.md").read_text(encoding="utf-8")
    parts = [rubric, EXTRA, f"\n<task>\n{asked}\n</task>"]
    if key:
        parts.append(f"<hidden_key>\n{json.dumps(key, ensure_ascii=False, indent=1)}\n</hidden_key>")
    parts += [
        f'<answer label="{label}">\n{blind(text) or "(no answer was written)"}\n</answer>'
        for label, text in zip(LABELS, answers, strict=True)
    ]
    return "\n\n".join(parts)


def ask(judge: str, text: str, wanted: Mapping[str, Any] = SCHEMA) -> dict[str, Any]:
    """One headless call in an empty folder without tools. A reply that used a tool all the same is refused."""
    with tempfile.TemporaryDirectory() as folder:
        schema = Path(folder) / "schema.json"
        schema.write_text(json.dumps(wanted), encoding="utf-8")
        reply = Path(folder) / "reply.json"
        if judge == "codex":
            line = [
                "codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
                "--sandbox", "read-only", "--disable", "shell_tool", "--disable", "unified_exec",
                "-c", 'web_search="disabled"', "--output-schema", str(schema), "-o", str(reply), "--json", "-",
            ]  # fmt: skip
        else:
            line = [
                "agy", "--model", JUDGES[judge], "--no-server", "--disable-slash-commands", "--settings",
                json.dumps({"permissions": {"deny": ["*"]}}), "--json-schema", str(schema),
                "--output-format", "stream-json",
            ]  # fmt: skip
        done = subprocess.run(  # noqa: S603
            line, input=text.encode(), capture_output=True, timeout=1200, check=False, cwd=folder
        )
        events = _events(done.stdout.decode("utf-8", "replace"))
        if used := tools_used(events):
            raise RuntimeError(f"{judge} used {', '.join(used)}, so its reply does not count")
        raw = reply.read_text(encoding="utf-8") if reply.exists() else _final(events)
    try:
        return json.loads(raw)
    except ValueError as error:
        problem = done.stderr.decode("utf-8", "replace")[-500:]
        raise RuntimeError(f"{judge} gave no JSON: {raw[:300]!r} {problem}") from error


def _events(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


def _final(events: Iterable[Mapping[str, Any]]) -> str:
    return next((e["result"].get("response", "") for e in events if e.get("event") == "result"), "").strip()


def tools_used(events: Iterable[Mapping[str, Any]]) -> list[str]:
    """Every step in the event stream of a judge that is not reading, thinking or answering."""
    harmless = {"user_input", "agent_response", "agent_message", "reasoning", "error"}
    steps = {e["step_update"].get("step_type") for e in events if e.get("event") == "step_update"}
    items = {e["item"].get("type") for e in events if e.get("type") == "item.completed"}
    return sorted(str(step) for step in (steps | items) - harmless)


def hidden_keys() -> dict[str, Any]:
    """What the judges know and the arms do not: the flaws in the draft, and the rules of the P1 projects."""
    flaws = json.loads((HERE.parent / "tasks" / "flawed_proposal_key.json").read_text(encoding="utf-8"))[
        "flaws"
    ]
    path = HERE.parent / "policy_key.json"
    if not path.exists():
        raise SystemExit("P1 cannot be judged before benchmarks/policy_key.json exists.")
    projects = json.loads(path.read_text(encoding="utf-8"))["projects"]
    rules = {name: {topic: projects[name][topic] for topic in P1_TOPICS} for name in P1_PROJECTS}
    return {"B3": flaws, "P1": rules}


def score(runs: Path, judge: str, keys: Mapping[str, Any]) -> None:
    groups: dict[tuple[str, str, int], dict[str, dict]] = {}
    files = ledger.runs_as_logged(runs)
    for file in files:
        run = json.loads(file.read_text(encoding="utf-8"))
        groups.setdefault((run["agent"], run["task"], run["repeat"]), {})[run["arm"]] = run
    out = runs / "judged"
    out.mkdir(exist_ok=True)
    ledger.note("agent-judging-started", batch=runs.name, judge=judge, inputs=ledger.manifest(files))
    for (agent, task, repeat), found in groups.items():
        path = out / f"{judge}-{agent}-{task}-{repeat}.json"
        if path.exists() or set(found) != set(ARMS):
            continue
        order = order_for(task, repeat, agent)
        asked = question(found[order[0]]["prompt"], [found[a]["answer"] for a in order], keys.get(task))
        verdict = ask(judge, asked)
        if {a["label"] for a in verdict["answers"]} != set(LABELS):
            raise RuntimeError(f"{path.name}: not every answer was scored")
        record = {"judge": judge, "agent": agent, "task": task, "repeat": repeat,
                  "order": dict(zip(LABELS, order, strict=True)), "verdict": verdict}  # fmt: skip
        path.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
        ledger.note("agent-judged", batch=runs.name, verdict=path.stem, sha256=ledger.freeze.digest(path))


def verdicts_as_logged(runs: Path) -> list[Path]:
    """The verdicts of a batch, if they are the ones that were logged when they were given."""
    known = {
        r["sha256"] for r in ledger.past_runs() if r["kind"] == "agent-judged" and r["batch"] == runs.name
    }
    files = sorted((runs / "judged").glob("*.json"))
    if changed := [f.name for f in files if ledger.freeze.digest(f) not in known]:
        raise SystemExit(f"These verdicts differ from the ledger: {', '.join(changed)}")
    return files


def by_arm(record: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {record["order"][a["label"]]: a for a in record["verdict"]["answers"]}


def paired(values: Mapping[tuple[str, str], float], tasks: Sequence[str], other: str) -> dict[str, Any]:
    """Mean difference over tasks to another arm with a paired 95% t-interval over tasks."""
    found = paired_difference([values[(OURS, t)] for t in tasks], [values[(other, t)] for t in tasks])
    return {k: found[k] for k in ("mean", "low", "high", "sign_flip_p")} | {"tasks": len(tasks)}


def summary(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The total of an answer is the mean of its five scales. Repeats are averaged within a task."""
    judges = sorted({r["judge"] for r in records})
    totals: dict[tuple[str, str, str], list[float]] = {}
    scales: dict[tuple[str, str], list[float]] = {}
    for record in records:
        for arm, given in by_arm(record).items():
            mean = fmean(given[s] for s in SCALES)
            totals.setdefault((record["judge"], arm, record["task"]), []).append(mean)
            for scale in SCALES:
                scales.setdefault((arm, scale), []).append(given[scale])
    result: dict[str, Any] = {
        "scales": {
            arm: {s: fmean(scales[(arm, s)]) for s in SCALES} for arm in ARMS if (arm, SCALES[0]) in scales
        }
    }
    tasks = sorted({t for _, _, t in totals})
    for name, chosen in (("recommendations", [t for t in tasks if t in RECOMMENDATIONS]), ("all", tasks)):
        if len(chosen) < 2:
            continue
        rows = {}
        for other in sorted(set(ARMS) - {OURS}):
            each = {
                j: paired(
                    {(a, t): fmean(totals[(j, a, t)]) for a in (OURS, other) for t in chosen}, chosen, other
                )
                for j in judges
            }
            joint = paired(
                {(a, t): fmean(fmean(totals[(j, a, t)]) for j in judges) for a in (OURS, other) for t in chosen},
                chosen, other,
            )  # fmt: skip
            repeated = all(
                len(totals[(j, a, t)]) >= REPEATS for j in judges for a in (OURS, other) for t in chosen
            )
            complete = (
                repeated and len(judges) == 2 and len(chosen) == (6 if name == "recommendations" else 12)
            )
            rows[other] = {
                "both_judges": joint,
                "each_judge": each,
                "claim_rule_met": complete and joint["low"] > 0 and all(e["mean"] > 0 for e in each.values()),
                "worse_by_the_same_rule": complete
                and joint["high"] < 0
                and all(e["mean"] < 0 for e in each.values()),
            }
        result[name] = rows
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("score", "summary"))
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--judge", choices=tuple(JUDGES))
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    if options.action == "score":
        score(options.runs, options.judge, hidden_keys())
        return 0
    ledger.runs_as_logged(options.runs)
    files = verdicts_as_logged(options.runs)
    records = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    first_family = [r for r in records if r["agent"] == "claude"]
    second = [r for r in records if r["agent"] != "claude"]
    result = {"first_family": summary(first_family), "second_family": summary(second) if second else None}
    sys.stdout.write(f"{ledger.record('agent-judging', result)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

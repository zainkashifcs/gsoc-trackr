"""Run the agent tasks of PROTOCOL.md section 8.

    uv run python benchmarks/agents/run_tasks.py prepare [ARM ...]
    uv run python benchmarks/agents/run_tasks.py run --out DIR [--arms A0,A3] [--tasks R1,B2] [--repeats 1,2]
                                                     [--agent claude|codex] [--parallel 2] [--again REASON]

``prepare`` installs each tool in its own template workspace. ``run`` copies the template for every run, so
no run sees what another one left. The agent has no tool except the shell in ``box_shell.py``. Every run waits
for a full GitHub quota, and the arms take turns in going first. The ledger gets a line before the batch and
one for every run with the hash of its result. A run that is in the ledger is repeated only with a reason.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import box_shell  # noqa: E402
import check_issue  # noqa: E402
import ledger  # noqa: E402

ARMS = json.loads((HERE / "arms.json").read_text(encoding="utf-8"))
TASKS = json.loads((HERE.parent / "tasks" / "tasks.json").read_text(encoding="utf-8"))
PROFILES = json.loads((HERE.parent / "tasks" / "profiles.json").read_text(encoding="utf-8"))["profiles"]
WORK = "/var/lib/gsoc-radar/work"
SECONDS, CALLS, KILL_AFTER = 1200, 60, 1500
EFFORT = "high"
# Requests left that count as a full quota: 60 an hour without a token, 5,000 with one.
ENOUGH = {60: 58, 5000: 1000}
ISSUE = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|\b([\w.-]+/[\w.-]+)#(\d+)")
SYSTEM = """You help one person prepare for Google Summer of Code. Today is {today}.

You can act only through the `shell` tool. It runs commands on a Linux machine with internet access, curl, git and Python 3.12. The working folder is /work. You have at most 60 commands and 20 minutes, so keep enough time to write the answer.

Your last message is all the person gets to read. Write it for them, in at most 1,200 words. Nobody can answer questions, so work with what you were told. Do not name command-line tools you used, local paths or internal record numbers in it. Cite public pages."""
INSTALLED = """

A tool is installed on the machine. These are its own instructions for agents. Its files are in {folder}.

<tool_instructions>
{text}
</tool_instructions>"""


def as_root(script: str, *, stdin: bytes | None = None, timeout: int = 900) -> str:
    line = ["bash", "-c", script]
    if sys.platform == "win32":
        line = ["wsl.exe", "-d", box_shell.DISTRO, "-u", "root", "--exec", *line]
    done = subprocess.run(  # noqa: S603
        line, input=stdin or b"", capture_output=True, timeout=timeout, check=False
    )
    if done.returncode:
        raise RuntimeError(done.stderr.decode("utf-8", "replace")[-2000:])
    return done.stdout.decode("utf-8", "replace")


def template(arm: str) -> str:
    return f"arm-{arm.lower()}"


def own_files(paths: Sequence[str]) -> bytes:
    """A tar archive of the committed files below ``paths``."""
    return subprocess.run(  # noqa: S603
        ["git", "archive", "--format=tar", "HEAD", "--", *paths], cwd=ledger.ROOT, capture_output=True, check=True  # noqa: S607
    ).stdout  # fmt: skip


def prepare(arm: str) -> dict[str, Any]:
    """Export the pinned commit into a new template and do the documented setup there."""
    about, name = ARMS["arms"][arm], template(arm)
    folder = f"{WORK}/{name}"
    as_root(f"rm -rf {folder} && mkdir -p {folder}/tool && chmod 755 {folder}")
    if not about["tool"]:
        return {"arm": arm, "setup": []}
    if about["source"].startswith("https://"):
        archive = f"{about['source'].replace('github.com', 'codeload.github.com')}/tar.gz/{about['commit']}"
        as_root(f"curl -fsSL {shlex.quote(archive)} | tar -xz --strip-components=1 -C {folder}/tool")
    else:
        as_root(f"tar -x -C {folder}/tool", stdin=own_files(about["files"]))
    as_root(f"id gsocradar && chown -R gsocradar:gsocradar {folder}")
    steps = []
    for command in about["setup"]:
        started = time.monotonic()
        code, output = box_shell.in_box(name, command, 900)
        steps.append(
            {
                "command": command,
                "exit": code,
                "seconds": round(time.monotonic() - started, 1),
                "end": output[-600:],
            }
        )
        if code:
            raise RuntimeError(f"{arm}: {command} failed: {output[-1500:]}")
    size = as_root(f"du -sk {folder} | cut -f1").strip()
    return {"arm": arm, "setup": steps, "kilobytes": int(size)}


def quota(workspace: str) -> dict[str, int]:
    """GitHub's own count for the sandbox, which this question does not reduce."""
    ask = (
        'curl -s ${GITHUB_TOKEN:+-H "Authorization: Bearer $GITHUB_TOKEN"} https://api.github.com/rate_limit'
    )
    code, output = box_shell.in_box(workspace, ask, 60)
    if code:
        raise RuntimeError(f"no answer about the GitHub quota: {output[-300:]}")
    return json.loads(output)["resources"]["core"]


def wait_for_quota(workspace: str, sleep: Callable[[float], None] = time.sleep) -> dict[str, int]:
    while (now := quota(workspace))["remaining"] < ENOUGH.get(now["limit"], now["limit"] // 5):
        sleep(max(30.0, min(3600.0, now["reset"] - time.time() + 5)))
    return now


def turns(arms: Sequence[str], number: int) -> list[str]:
    """The arms in an order that starts one further each time, so that no arm always goes first."""
    start = number % len(arms)
    return [*arms[start:], *arms[:start]]


def person(name: str) -> str:
    about = PROFILES[name]
    rest = "; ".join(
        f"{field.replace('_', ' ')}: {', '.join(value) if isinstance(value, list) else value}"
        for field, value in about.items()
        if field != "summary"
    )
    return f"About me: {about['summary']} ({rest}.)"


def prompt(task: str, repository: str | None = None) -> str:
    about = TASKS["tasks"][task]
    general = TASKS["open_prompt" if about.get("wording") == "open" else "recommendation_prompt"]
    text = about.get("prompt") or general
    if "profile" in about:
        text = text.replace("{PROFILE}", person(about["profile"]))
    if "{REPOSITORY}" in text:
        if not repository:
            raise ValueError("D1 needs a repository, see PROTOCOL.md section 8")
        text = text.replace("{REPOSITORY}", repository)
    if attachment := about.get("attachment"):
        text += f"\n\n<draft>\n{(HERE.parent / 'tasks' / attachment).read_text(encoding='utf-8')}\n</draft>"
    return text


def system_prompt(arm: str, today: str) -> str:
    about, text = ARMS["arms"][arm], SYSTEM.format(today=today)
    if not about["tool"]:
        return text
    document = as_root(f"cat {WORK}/{template(arm)}{about['instructions'].removeprefix('/work')}")
    return text + INSTALLED.format(folder=about["instructions"].rpartition("/")[0], text=document)


def command_for(agent: str, model: str | None, folder: Path, server: list[str]) -> list[str]:
    """A headless agent whose only tool is the sandbox shell."""
    if agent == "claude":
        config = folder / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {"box": {"command": server[0], "args": server[1:]}}}))
        return [
            "claude", "-p", "--model", model or ARMS["model"]["claude"], "--effort", EFFORT, "--tools", "", "--strict-mcp-config",
            "--mcp-config", str(config), "--allowedTools", "mcp__box__shell", "--setting-sources", "",
            "--disable-slash-commands", "--no-session-persistence", "--system-prompt-file", str(folder / "system.md"),
            "--output-format", "stream-json", "--verbose",
        ]  # fmt: skip
    chosen = ["-m", model] if model else []
    return [
        "codex", "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
        "--sandbox", "read-only", "--disable", "shell_tool", "--disable", "unified_exec", *chosen,
        "-c", f"mcp_servers.box.command={json.dumps(server[0])}",
        "-c", f"mcp_servers.box.args={json.dumps(server[1:])}",
        "-c", 'mcp_servers.box.default_tools_approval_mode="approve"',
        "-c", f"mcp_servers.box.tool_timeout_sec={box_shell.CALL_LIMIT_SECONDS + 60}",
        "-c", f"model_reasoning_effort={json.dumps(EFFORT)}", "-c", 'web_search="disabled"', "-c", f"model_instructions_file={json.dumps(str(folder / 'system.md'))}", "-",
    ]  # fmt: skip


def read_events(agent: str, raw: str) -> dict[str, Any]:
    """Final answer, token use and any foreign tool call, from the agent's own event stream."""
    rows = [json.loads(line) for line in raw.splitlines() if line.startswith("{")]
    if agent == "claude":
        last = next((r for r in reversed(rows) if r.get("type") == "result"), {})
        start = next((r for r in rows if r.get("subtype") == "init"), {})
        texts = [
            part["text"]
            for r in rows
            if r.get("type") == "assistant"
            for part in r["message"]["content"]
            if part["type"] == "text"
        ]
        return {
            "answer": last.get("result") or (texts[-1] if texts else ""),
            "usage": last.get("usage"),
            "by_model": last.get("modelUsage"),
            "model": start.get("model"),
            "tools": start.get("tools"),
            "error": last.get("subtype") if last.get("is_error") else None if last else "no result",
        }
    texts = [
        r["item"]["text"]
        for r in rows
        if r.get("type") == "item.completed" and r["item"].get("type") == "agent_message"
    ]
    done = next((r for r in reversed(rows) if r.get("type") == "turn.completed"), {})
    kinds = sorted({r["item"]["type"] for r in rows if r.get("type") == "item.completed"})
    return {
        "answer": texts[-1] if texts else "",
        "usage": done.get("usage"),
        "tools": kinds,
        "error": None if done else "no result",
    }


def issues_in(answer: str) -> list[str]:
    found = (m[1] and f"{m[1]}#{m[2]}" or f"{m[3]}#{m[4]}" for m in ISSUE.finditer(answer))
    return list(dict.fromkeys(found))


def check_issues(answer: str) -> list[dict[str, Any]]:
    """Whether each issue in the answer is free, looked up right after the run."""
    rows = []
    for reference in issues_in(answer):
        try:
            rows.append(check_issue.check(reference, datetime.now(UTC)))
        except (OSError, KeyError, ValueError) as problem:
            rows.append({"issue": reference, "free": None, "reasons": [f"check failed: {problem}"]})
    return rows


def make_room(folder: Path, again: str) -> bool:
    """Whether the run is to be made. A finished one is kept, or set aside if there is a reason to repeat it."""
    logged = any(
        r["kind"] == "agent-run" and (r["batch"], r["run"]) == (folder.parent.name, folder.name)
        for r in ledger.past_runs()
    )
    if logged and not again:
        if not (folder / "run.json").exists():
            raise SystemExit(
                f"{folder.name} is in the ledger but its result is gone. Give a reason with --again."
            )
        return False
    if folder.exists():
        if not logged:
            ledger.note("agent-run-unfinished", batch=folder.parent.name, run=folder.name)
        number = sum(1 for _ in folder.parent.glob(f"{folder.name}.set-aside-*")) + 1
        folder.rename(folder.with_name(f"{folder.name}.set-aside-{number}"))
    return True


def run_one(
    out: Path, agent: str, model: str | None, arm: str, task: str, repeat: int, repository: str | None,
    again: str = "",
) -> Path | None:  # fmt: skip
    name = f"{agent}-{arm}-{task}-{repeat}"
    folder = (out / name).resolve()
    if not make_room(folder, again):
        return None
    folder.mkdir(parents=True)
    workspace = f"run-{hashlib.sha256(str(folder).encode()).hexdigest()[:12]}"
    as_root(f"rm -rf {WORK}/{workspace} && cp -a {WORK}/{template(arm)} {WORK}/{workspace}")
    before = wait_for_quota(workspace)
    today = time.strftime("%d %B %Y", time.gmtime())
    (folder / "system.md").write_text(system_prompt(arm, today), encoding="utf-8", newline="\n")
    asked = prompt(task, repository)
    server = [
        sys.executable,
        str(HERE / "box_shell.py"),
        workspace,
        str(folder / "calls.jsonl"),
        str(SECONDS),
        str(CALLS),
    ]
    started_at, started = ledger.utc_now(), time.monotonic()
    # The nested agent must not think that it belongs to the session that started this script.
    clean = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("CLAUDECODE", "CLAUDE_CODE", "CLAUDE_EFFORT")) and not k.endswith("GITHUB_TOKEN")
    }
    killed = False
    try:
        done = subprocess.run(  # noqa: S603
            command_for(agent, model, folder, server), input=asked.encode(), capture_output=True,
            timeout=KILL_AFTER, check=False, cwd=folder, env=clean,
        )  # fmt: skip
        raw, errors = done.stdout, done.stderr
    except subprocess.TimeoutExpired as stopped:
        raw, errors, killed = stopped.stdout or b"", stopped.stderr or b"", True
    took = time.monotonic() - started
    (folder / "events.jsonl").write_bytes(raw)
    found = read_events(agent, raw.decode("utf-8", "replace"))
    log = folder / "calls.jsonl"
    calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    result: Mapping[str, Any] = {
        "agent": agent, "arm": arm, "task": task, "repeat": repeat, "repository": repository,
        "started_at": started_at, "seconds": round(took, 1), "killed": killed, "prompt": asked,
        "calls": sum("exit" in c for c in calls), "refused_calls": sum("refused" in c for c in calls),
        "quota_before": before, "quota_after": quota(workspace), "issues": check_issues(found["answer"]),
        "stderr": errors.decode("utf-8", "replace")[-1000:], **found,
    }  # fmt: skip
    (folder / "run.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    as_root(f"rm -rf {WORK}/{workspace}")
    ledger.note(
        "agent-run", batch=out.name, run=name, sha256=ledger.freeze.digest(folder / "run.json"),
        seconds=round(took, 1), killed=killed, error=found["error"], again=again,
    )  # fmt: skip
    return folder


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    actions = parser.add_subparsers(dest="action", required=True)
    first = actions.add_parser("prepare")
    first.add_argument("arms", nargs="*", default=list(ARMS["arms"]))
    second = actions.add_parser("run")
    second.add_argument("--out", type=Path, required=True)
    second.add_argument("--arms", default=",".join(ARMS["arms"]))
    second.add_argument("--tasks", default=",".join(TASKS["tasks"]))
    second.add_argument("--repeats", default="1,2")
    second.add_argument("--agent", choices=("claude", "codex"), default="claude")
    second.add_argument("--model")
    second.add_argument("--repositories", default="", help="for D1, one per repeat, separated by commas")
    second.add_argument("--parallel", type=int, default=1)
    second.add_argument("--again", default="", help="why finished runs are repeated")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    if options.action == "prepare":
        for arm in options.arms:
            done = prepare(arm)
            ledger.note("agent-setup", **done)
            sys.stdout.write(json.dumps(done) + "\n")
        return 0
    repositories = [r for r in options.repositories.split(",") if r]
    jobs: list[tuple[Any, ...]] = []
    for repeat in map(int, options.repeats.split(",")):
        for number, task in enumerate(options.tasks.split(",")):
            repository = repositories[repeat - 1] if task == "D1" else None
            jobs += [
                (options.agent, options.model, arm, task, repeat, repository, options.again)
                for arm in turns(options.arms.split(","), number + repeat - 1)
            ]
    planned = [f"{agent}-{arm}-{task}-{repeat}" for agent, _, arm, task, repeat, *_ in jobs]
    ledger.note("agent-batch-started", batch=options.out.name, runs=planned, again=options.again)
    with ThreadPoolExecutor(options.parallel) as pool:
        for folder in pool.map(lambda job: run_one(options.out, *job), jobs):
            if folder:
                sys.stdout.write(f"{folder}\n")
                sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())

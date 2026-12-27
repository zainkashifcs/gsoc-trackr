"""The one tool an agent under test gets: a shell in the locked sandbox of tools/competitor-run.sh.

A small MCP server over stdin and stdout. The model runs on the host, its commands never do. The limits
of PROTOCOL.md section 8 are kept here: after 60 calls or 20 minutes every further call is refused, so the
agent has to answer with what it has. Every call is logged with its whole output.

    box_shell.py <workspace> <log.jsonl> <seconds> <calls>
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

OUTPUT_LIMIT = 30_000
CALL_LIMIT_SECONDS = 300
RUNNER = "/var/lib/gsoc-radar/competitor-run.sh"
DISTRO = "Ubuntu-24.04"
TOOL = {
    "name": "shell",
    "description": "Run a bash command on the Linux machine. Files in /work are kept between calls, processes and"
    " variables are not. Output beyond 30,000 characters is cut in the middle.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "timeout": {"type": "integer", "description": "Seconds, at most 300. Default 120."},
        },
        "required": ["command"],
        "additionalProperties": False,
    },
}
# The command arrives on stdin, so nothing has to survive two layers of quoting.
READ_AND_RUN = 'script=$(cat); exec bash -c "$script" </dev/null'


def in_box(workspace: str, command: str, seconds: int) -> tuple[int, str]:
    line = ["bash", RUNNER, workspace, "--time", str(seconds), "--", "bash", "-c", READ_AND_RUN]
    if sys.platform == "win32":
        line = ["wsl.exe", "-d", DISTRO, "-u", "root", "--exec", *line]
    try:
        done = subprocess.run(  # noqa: S603
            line, input=command.encode(), capture_output=True, timeout=seconds + 30, check=False,
            # The path of the token file is handed over and translated. The token itself is not.
            env={**os.environ, "WSL_UTF8": "1", "WSLENV": "RADAR_COMPETITOR_TOKEN_FILE/p"},
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return 124, "The command was stopped at its time limit."
    text = (done.stdout + done.stderr).decode("utf-8", "replace")
    return done.returncode, text


def shorten(text: str, limit: int = OUTPUT_LIMIT) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n[... {len(text) - 2 * half} characters left out ...]\n{text[-half:]}"


class Box:
    def __init__(
        self,
        log: Path,
        seconds: float,
        calls: int,
        run: Callable[[str, int], tuple[int, str]],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._log, self._seconds, self._calls, self._run, self._clock = log, seconds, calls, run, clock
        self._started = clock()
        self._used = 0

    def call(self, command: str, timeout: int = 120) -> tuple[str, bool]:
        """The text for the model, and whether it is an error."""
        spent = self._clock() - self._started
        if spent >= self._seconds or self._used >= self._calls:
            what = "The 20 minutes are over" if spent >= self._seconds else "All tool calls are used"
            self._write(command=command, refused=what, at=round(spent, 1))
            return f"{what}. No further command is run. Write your final answer now.", True
        self._used += 1
        allowed = max(1, min(timeout, CALL_LIMIT_SECONDS, int(self._seconds - spent) + 1))
        code, output = self._run(command, allowed)
        took = self._clock() - self._started - spent
        self._write(command=command, exit=code, output=output, at=round(spent, 1), seconds=round(took, 1))
        left = f"[exit {code}. {self._calls - self._used} calls left, {max(0, self._seconds - spent - took) / 60:.0f} minutes left]"
        return f"{shorten(output)}\n{left}", False

    def _write(self, **row: Any) -> None:
        with self._log.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")


def answer(message: dict[str, Any], box: Box) -> dict[str, Any] | None:
    method, given = message.get("method"), message.get("params") or {}
    if "id" not in message:
        return None
    if method == "initialize":
        body: Any = {
            "protocolVersion": given.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "box", "version": "1"},
        }
    elif method == "tools/list":
        body = {"tools": [TOOL]}
    elif method == "tools/call":
        wanted = given.get("arguments") or {}
        if given.get("name") != "shell" or not isinstance(wanted.get("command"), str):
            text, bad = "Give a command as text.", True
        else:
            text, bad = box.call(wanted["command"], int(wanted.get("timeout") or 120))
        body = {"content": [{"type": "text", "text": text}], "isError": bad}
    elif method == "ping":
        body = {}
    else:
        error = {"code": -32601, "message": "unknown method"}
        return {"jsonrpc": "2.0", "id": message["id"], "error": error}
    return {"jsonrpc": "2.0", "id": message["id"], "result": body}


def main() -> None:
    workspace, log, seconds, calls = sys.argv[1:]
    box = Box(Path(log), float(seconds), int(calls), lambda c, s: in_box(workspace, c, s))
    for raw in sys.stdin.buffer:
        if raw.strip() and (reply := answer(json.loads(raw), box)):
            sys.stdout.buffer.write(json.dumps(reply).encode() + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()

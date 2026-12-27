"""Run a stranger's build in a box that cannot reach the host. Safety lives in ``data/sandbox.sh``."""

from __future__ import annotations

import base64
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from types import TracebackType

MIN_FREE_BYTES = 4 * 1024**3
OUTPUT_LIMIT = 200_000


class SandboxUnavailableError(RuntimeError):
    """No safe way to run a build here. Building without one is never an option."""


@dataclass(frozen=True, slots=True)
class Outcome:
    command: tuple[str, ...]
    stage: str
    exit_code: int
    seconds: float
    output: str
    # Which limit ended the run, if one did.
    stopped_by: str | None

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def _launcher(distro: str | None) -> list[str]:
    if sys.platform == "win32":
        wsl = shutil.which("wsl.exe")
        if wsl is None:
            raise SandboxUnavailableError("Builds need WSL 2 on Windows, and wsl.exe was not found.")
        # --exec starts bash directly. Without it a root shell would expand the arguments first.
        return [wsl, *(["-d", distro] if distro else []), "-u", "root", "--exec", "bash", "-s", "--"]
    if sys.platform.startswith("linux"):
        if os.geteuid() == 0:
            return ["bash", "-s", "--"]
        if shutil.which("sudo"):
            return ["sudo", "-n", "bash", "-s", "--"]
    raise SandboxUnavailableError("Builds need Linux with systemd and root, or WSL 2.")


def _host_disk() -> Path:
    # The WSL disk file lives on the system drive, so that drive is the one that fills up.
    return Path(os.environ.get("SYSTEMDRIVE", "C:") + "\\") if sys.platform == "win32" else Path("/var/lib")


def _verdict(output: str) -> tuple[str, str | None, int]:
    """Split off the last line, which the sandbox prints after the command has ended."""
    text, _, last = output.rstrip("\n").rpartition("\n")
    found = re.fullmatch(r"\[sandbox\] ([a-z-]+) (\d+)", last)
    return (text, found[1], int(found[2])) if found else (output, None, -1)


class Sandbox:
    """One box, destroyed when the ``with`` block ends."""

    def __init__(self, *, size_mb: int = 3000, distro: str | None = None) -> None:
        self.name = f"box-{secrets.token_hex(6)}"
        self.size_mb = size_mb
        self._start = _launcher(distro)
        self._script = (
            resources.files("gsoc_trackr.data").joinpath("sandbox.sh").read_bytes().replace(b"\r\n", b"\n")
        )

    def _call(self, *arguments: str, timeout: float) -> subprocess.CompletedProcess[bytes]:
        # The script arrives on standard input, so the sandboxed command gets none of ours.
        return subprocess.run(  # noqa: S603
            [*self._start, *arguments], input=self._script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=timeout, check=False,
        )  # fmt: skip

    def __enter__(self) -> Sandbox:
        free = shutil.disk_usage(_host_disk()).free
        if free < MIN_FREE_BYTES + self.size_mb * 1024**2:
            raise SandboxUnavailableError(
                f"Only {free / 1024**3:.1f} GB free. A {self.size_mb} MB box must leave 4 GB spare."
            )
        made = self._call("create", self.name, str(self.size_mb), timeout=120)
        if made.returncode != 0:
            self.destroy()
            raise SandboxUnavailableError(
                f"Could not create a box: {made.stdout.decode(errors='replace').strip()}"
            )
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.destroy()

    def destroy(self) -> None:
        self._call("destroy", self.name, timeout=120)

    def run(
        self, command: Sequence[str], *, stage: str = "build", seconds: int = 900, memory_mb: int = 3000
    ) -> Outcome:
        """Run in the box. Only the ``fetch`` stage has a network, and only to public addresses."""
        started = time.monotonic()
        packed = base64.b64encode(b"".join(part.encode() + b"\0" for part in command)).decode()
        done = self._call("run", self.name, stage, str(seconds), str(memory_mb), packed, timeout=seconds + 60)
        spent = time.monotonic() - started
        text, result, code = _verdict(done.stdout.decode("utf-8", "replace"))
        if result is None:
            raise SandboxUnavailableError(f"The sandbox itself failed: {text.strip()[-500:]}")
        if len(text) > OUTPUT_LIMIT:
            text = f"{text[: OUTPUT_LIMIT // 4]}\n[... output cut ...]\n{text[-3 * OUTPUT_LIMIT // 4 :]}"
        stopped = {"timeout": "time", "oom-kill": "memory"}.get(result)
        if stopped is None and code != 0 and "No space left on device" in text:
            stopped = "disk"
        return Outcome(tuple(command), stage, code, round(spent, 1), text, stopped)

    def shell(self, script: str, **options) -> Outcome:
        return self.run(["bash", "-euo", "pipefail", "-c", script], **options)

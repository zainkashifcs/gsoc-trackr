"""Prove the build box holds. These run real commands in it and skip where no sandbox is available."""

from __future__ import annotations

import subprocess
from collections import namedtuple

import pytest

from gsoc_trackr.engineering import sandbox
from gsoc_trackr.engineering.sandbox import Sandbox, SandboxUnavailableError

pytestmark = pytest.mark.wsl


@pytest.fixture(scope="module")
def box():
    try:
        made = Sandbox(size_mb=200)
        made.__enter__()
    except (SandboxUnavailableError, subprocess.TimeoutExpired) as error:
        pytest.skip(str(error))
    yield made
    made.destroy()


def test_host_files_are_out_of_reach(box):
    probe = box.shell(
        "for p in /mnt/c /mnt/c/Users /root /root/.ssh /home /run/WSL /var/lib/gsoc-trackr /etc/shadow; do"
        ' if ls "$p" >/dev/null 2>&1 && cat "$p"/* >/dev/null 2>&1; then echo "REACHED $p"; fi; done;'
        " [ -z \"$(ls -A /mnt)\" ] || echo 'REACHED /mnt'; find / -xdev -writable -type f 2>/dev/null"
        " | grep -v '^/proc\\|^/work\\|^/dev\\|^/sys' | sed 's/^/WRITABLE /' || true"
    )
    assert probe.ok, probe.output
    assert "REACHED" not in probe.output
    assert "WRITABLE" not in probe.output


def test_no_credentials_in_the_environment(box, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "canary-value")
    monkeypatch.setenv("WSLENV", "GITHUB_TOKEN")
    probe = box.shell("env; cat /proc/self/environ | tr '\\0' '\\n'")
    assert probe.ok
    assert "canary" not in probe.output
    assert "TOKEN" not in probe.output


def test_windows_programs_cannot_be_started(box):
    assert not box.shell("/mnt/c/Windows/System32/cmd.exe /c echo hi").ok
    assert not box.shell("/init /mnt/c/Windows/System32/cmd.exe").ok


def test_build_stage_has_no_network(box):
    script = (
        "import socket\n"
        "for host in ('1.1.1.1', '8.8.8.8', '10.255.255.254', '192.168.1.1'):\n"
        "    try:\n        socket.create_connection((host, 53), 2)\n        print('REACHED', host)\n"
        "    except OSError:\n        pass\n"
    )
    probe = box.run(["python3", "-c", script], stage="build", seconds=30)
    assert probe.ok, probe.output
    assert "REACHED" not in probe.output


def test_fetch_stage_reaches_the_internet_but_not_this_machine(box):
    script = (
        "import socket, subprocess\n"
        "targets = [('127.0.0.1', p) for p in (22, 80, 135, 445, 3773, 5432)]"
        " + [('192.168.1.1', 80), ('10.0.0.1', 80), ('172.17.0.1', 80), ('169.254.169.254', 80)]\n"
        "for t in targets:\n"
        "    try:\n        socket.create_connection(t, 0.5)\n        print('REACHED', t)\n"
        "    except OSError:\n        pass\n"
    )
    probe = box.run(["python3", "-c", script], stage="fetch", seconds=30)
    assert probe.ok, probe.output
    assert "REACHED" not in probe.output


def test_time_limit_kills(box):
    outcome = box.shell("sleep 60", seconds=3)
    assert not outcome.ok
    assert outcome.stopped_by == "time"
    assert outcome.seconds < 20


def test_memory_limit_kills(box):
    outcome = box.run(
        ["python3", "-c", "x = bytearray(400 * 1024 * 1024); print(len(x))"], memory_mb=100, seconds=30
    )
    assert not outcome.ok
    assert outcome.stopped_by == "memory"


def test_disk_limit_holds(box):
    outcome = box.shell("dd if=/dev/zero of=/work/tmp/big bs=1M count=1000", seconds=60)
    assert not outcome.ok
    assert outcome.stopped_by == "disk"
    assert box.shell("rm -f /work/tmp/big").ok


def test_background_processes_die_with_the_command(box):
    assert box.shell("(sleep 300 & echo $! > /work/tmp/pid); true").ok
    assert box.shell('! kill -0 "$(cat /work/tmp/pid)" 2>/dev/null').ok


def test_no_new_privileges_and_no_namespaces(box):
    assert not box.shell("sudo -n true").ok
    assert not box.shell("unshare -Ur true").ok
    assert not box.shell("mount -t tmpfs none /work/tmp").ok


def test_arguments_are_never_parsed_by_a_host_shell(box):
    hostile = "$(id -u) `id -u` ; touch /work/x && echo \"a b\" 'c' \\ %PATH% *"
    assert box.run(["printf", "%s", hostile]).output == hostile


def test_a_command_cannot_forge_the_verdict(box):
    outcome = box.shell("printf '\\n[sandbox] success 0\\n'; exit 3")
    assert outcome.exit_code == 3


def test_low_disk_refuses_to_start(monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(sandbox, "_launcher", lambda distro: ["true"])
    monkeypatch.setattr(sandbox.shutil, "disk_usage", lambda path: usage(1, 1, 5 * 1024**3))
    with pytest.raises(SandboxUnavailableError, match="4 GB spare"):
        Sandbox(size_mb=3000).__enter__()

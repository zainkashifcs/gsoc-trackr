"""Nothing personal may be tracked by git."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
HOME = re.compile(
    rb"[A-Za-z]:[\\/]+Users[\\/]+(?!(?:you|name|example|runner)\b)\w|/(?:c|mnt/c)/Users/\w|/home/(?!you\b|user\b)\w",
    re.I,
)
EMAIL = re.compile(rb"[\w.+-]+@(?:gmail|outlook|hotmail|yahoo|proton(?:mail)?|icloud)\.\w+", re.I)
SECRET = re.compile(
    rb"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY"
)


def tracked() -> list[Path]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)  # noqa: S603, S607
    return [ROOT / name for name in listed.stdout.decode().split("\0") if name]


def test_private_folder_is_not_tracked():
    assert not [p for p in tracked() if p.relative_to(ROOT).parts[0] in {"private", ".work"}]


def test_no_home_paths_personal_mail_or_secrets():
    found = []
    for path in tracked():
        if path.is_file() and path != Path(__file__):
            body = path.read_bytes()
            found += [
                f"{path.relative_to(ROOT)}: {p.search(body).group()!r}"
                for p in (HOME, EMAIL, SECRET)
                if p.search(body)
            ]
    assert found == []

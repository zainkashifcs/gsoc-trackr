"""Repository names and the subjects used for them in the evidence store.

A plain ``owner/name`` is on GitHub. A project elsewhere is named with its server, as in
``gitlab.com/nsnam/ns-3-dev`` or the full address.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_NAME = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
_HOSTED = re.compile(r"((?:[a-z0-9-]+\.)+[a-z]{2,})/((?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]+)")
_PAPERWORK = re.compile(
    r"gsoc|summer[-_ ]?of|google[-_ ]?summer|season[-_ ]?of|outreachy|^mentor(?:ing|ship|s)?$|^\.github$"
    r"|\.github\.(?:io|com)$|^awesome[-_]|^(?:community|governance|proposals|meetings?|foundation)$",
    re.I,
)


def split_name(repo: str) -> tuple[str, str]:
    if not _NAME.fullmatch(repo):
        raise ValueError(f"expected owner/name, got {repo!r}")
    owner, name = repo.split("/")
    return owner, name


def is_paperwork(repo: str) -> bool:
    """Whether a repository organises the programme or the project instead of holding its code."""
    return bool(_PAPERWORK.search(repo.split("/")[-1]))


def elsewhere(repo: str) -> tuple[str, str] | None:
    """``(server, project path)`` for a project that is not on GitHub, else None."""
    parts = urlsplit(repo)
    text = f"{parts.hostname}{parts.path}" if parts.scheme == "https" and parts.hostname else repo
    found = _HOSTED.fullmatch(text.split("/-/")[0].strip("/").removesuffix(".git"))
    if not found or found[1] in ("github.com", "www.github.com"):
        return None
    return found[1], found[2]


def repo_key(repo: str) -> str:
    server = elsewhere(repo)
    return "/".join(server or ("github.com", repo)).lower()


def repo_url(repo: str) -> str:
    """Address of the project page. Refuses anything that is not a plain name, so it is safe in a command."""
    server = elsewhere(repo)
    if not server:
        split_name(repo)
    return "https://" + "/".join(server or ("github.com", repo))


def commit_url(repo: str, commit: str) -> str:
    return f"{repo_url(repo)}{'/-' if elsewhere(repo) else ''}/tree/{commit}"


def repo_subject(repo: str) -> str:
    return f"repo:{repo_key(repo)}"

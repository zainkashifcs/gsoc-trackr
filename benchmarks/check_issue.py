"""Independent check that a GitHub issue is free to take. Standard library only, shares no code with Trackr.

    python benchmarks/check_issue.py owner/name#123 [...]

Prints one JSON object per issue. An issue is free if it is open, unassigned, not a pull request, has no
open pull request that mentions it or is linked to it, and nobody asked for it or was given it in the last 60
days of comments without giving it back later. Set GITHUB_TOKEN to a token without scopes for a higher quota.
If the quota is used up, the check waits for the next one.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any

API = "https://api.github.com"
_NO = r"(?!\s*(?:\w+ ){0,3}(?:not|never|no longer)\b)"
_JOB = (
    r"(?:(?:start(?:ed|ing)? )?work(?:ing|ed)? on (?:this|it|that|the (?:issue|bug|fix|feature)|#\d+|an? (?:fix|pr|patch))"
    r"|(?:take|taking|took|claim(?:ing)?|grab(?:bing)?|tackl(?:e|ing)|pick(?:ing|ed)?)(?: up)? (?:this|it|that|up|on|the issue)"
    r"|take a (?:stab|crack|shot|go)|give (?:this|it) a (?:try|go|shot)"
    r"|(?:fix(?:ing)?|solv(?:e|ing)|implement(?:ing)?|handl(?:e|ing)|try(?:ing)?|do(?:ing)?|contribut(?:e|ing) to) (?:this|it|the issue)"
    r"|(?:open|submit|send|prepar)(?:e|ing)? (?:a|the|my)? ?(?:pr|pull request|patch|fix)"
    r"|start(?:ing)? (?:on|with) (?:this|it)|be assigned)\b"
)
# Someone says that they will do it, are doing it, or ask to be the one.
CLAIM = re.compile(
    rf"\b(?:i|we)(?:['’](?:ll|d|m|re|ve)| will| would| am| are| have| want| plan| intend| can)\b{_NO}[^.?!\n]{{0,30}}?\b{_JOB}"
    rf"|\blet me {_JOB}|\b(?:can|could|may|might) (?:i|we) (?:please )?(?:\w+ )?(?:{_JOB}|have (?:this|it)|work on\b)"
    r"|\b(?:is (?:this|it)|would it be) (?:ok(?:ay)?|fine|possible)[^.?!\n]{0,20}\bif i (?:take|work|try|do)\b"
    r"|\b(?:please )?assign (?:this |it |the issue )?(?:to )?me\b|\bassign(?:ed|ing)? (?:this |it )?to (?:you|@[\w-]+)"
    r"|\b(?:it['’]s|this is|all) yours\b|\bgo ahead\b"
    r"|^\s*[/.](?:assign|take|claim)\b(?!.*\bun)|^\s*\.?take\s*$",
    re.I | re.M,
)
RELEASE = re.compile(
    r"^\s*/(?:unassign|unclaim|release)\b|\bunassign(?:ed|ing)?\b|\b(?:free|up) (?:to take|for grabs)\b|\bup for grabs\b"
    r"|\b(?:not|no longer|n[o'’]t|stopped) (?:\w+ ){0,3}?(?:work(?:ing)? on|have (?:the )?time|continue|able to)\b"
    r"|\b(?:someone|anyone|others?) (?:else )?(?:can|may|could|is free to|should) (?:take|pick|work)|\bdropping this\b|\bgiving up\b",
    re.I | re.M,
)
RECENT = timedelta(days=60)
LONGEST_WAIT = 3700


def get(path: str) -> tuple[Any, dict[str, str]]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "issue-freshness-check"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(API + path, headers=headers), timeout=30
            ) as reply:
                return json.load(reply), dict(reply.headers)
        except urllib.error.HTTPError as error:
            pause = _pause(error, attempt)
            if pause is None or attempt == 3:
                raise
        time.sleep(pause)
    raise AssertionError("not reached")


def _pause(error: urllib.error.HTTPError, attempt: int) -> float | None:
    """Seconds until another try makes sense, or None if the answer is final."""
    if error.code >= 500:
        return 5.0 * 2**attempt
    if error.code not in (403, 429):
        return None
    if error.headers.get("Retry-After"):
        return min(float(error.headers["Retry-After"]) + 1, LONGEST_WAIT)
    if error.headers.get("X-RateLimit-Remaining") == "0":
        return min(max(float(error.headers["X-RateLimit-Reset"]) - time.time(), 0) + 5, LONGEST_WAIT)
    return 60.0 if error.code == 429 else None


def everything(path: str) -> list[dict]:
    items: list[dict] = []
    for page in range(1, 31):
        batch, _ = get(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        items += batch
        if len(batch) < 100:
            break
    return items


def when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def check(reference: str, now: datetime) -> dict:
    found = re.fullmatch(r"([\w.-]+/[\w.-]+)#(\d+)", reference)
    if not found:
        return {"issue": reference, "free": False, "reasons": ["not a readable issue reference"]}
    repo, number = found.groups()
    base = f"/repos/{repo}/issues/{number}"
    try:
        issue, _ = get(base)
    except urllib.error.HTTPError as error:
        if error.code in (404, 410):
            return {"issue": reference, "free": False, "reasons": ["does not exist"]}
        raise
    reasons = []
    if "pull_request" in issue:
        reasons.append("is a pull request")
    if issue["state"] != "open":
        reasons.append("closed")
    if issue["locked"]:
        reasons.append("locked")
    if issue["assignees"]:
        reasons.append("assigned")
    if not reasons:
        reasons += _linked(base) + _claimed(base, now)
    return {"issue": reference, "title": issue["title"], "checked_at": now.isoformat(timespec="seconds"),
            "free": not reasons, "reasons": reasons}  # fmt: skip


def _linked(base: str) -> list[str]:
    reasons, tied = [], 0
    for event in everything(f"{base}/timeline"):
        source = (
            (event.get("source") or {}).get("issue") if event.get("event") == "cross-referenced" else None
        )
        if source and "pull_request" in source and source["state"] == "open":
            reasons.append(f"open pull request {source['html_url']}")
        tied += (event.get("event") == "connected") - (event.get("event") == "disconnected")
    # A pull request tied to the issue by hand. The event does not say which one it is.
    return sorted(set(reasons)) or (["a pull request is linked to it"] if tied > 0 else [])


def said(body: str | None) -> str:
    """The words of the commenter: no quotations, code or hidden comments."""
    text = re.sub(r"(?s)```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)|<!--.*?-->|`[^`\n]*`", " ", body or "")
    return re.sub(r"(?m)^\s*>.*$", "", text)


def _claimed(base: str, now: datetime) -> list[str]:
    """The claims of the last 60 days that nobody gave back afterwards."""
    held: list[str] = []
    for comment in everything(f"{base}/comments"):
        if (comment.get("user") or {}).get("type") == "Bot" or now - when(comment["created_at"]) > RECENT:
            continue
        text = said(comment["body"])
        if RELEASE.search(text):
            held = []
        elif CLAIM.search(text):
            held = [*held, f"claimed in {comment['html_url']}"]
    return held


def main(arguments: list[str]) -> int:
    now = datetime.now(UTC)
    for reference in arguments:
        print(json.dumps(check(reference, now), ensure_ascii=False))
    return 0 if arguments else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

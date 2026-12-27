"""Open work and discussion outside GitHub: GitLab, Gerrit, Jira, Discourse and Mailman lists.

Every reader turns one public address into the same ``Item`` rows. All of it is text from strangers: it is
stored and shown as data, and nothing in it is ever followed.
"""

from __future__ import annotations

import gzip
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.timeutil import FORMAT, parse_utc, to_utc

LIMIT = 100


class UnknownSiteError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Item:
    kind: str  # issue, change, topic or mail
    title: str
    url: str
    created_at: str
    updated_at: str
    state: str
    replies: int
    labels: tuple[str, ...] = ()
    assigned: bool = False


@dataclass(frozen=True, slots=True)
class Reading:
    site: str
    system: str
    items: tuple[Item, ...]
    pages: tuple[Any, ...]  # the replies, kept as sources


def _origin(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise UnknownSiteError(f"expected an https address, got {url!r}")
    return f"https://{parts.netloc}", parts.path.strip("/")


def gitlab(client: Client, url: str, query: str, max_age: float) -> Reading:
    """Open issues and merge requests of a project on any GitLab server."""
    origin, path = _origin(url)
    project = quote(path.split("/-/")[0], safe="")
    items, pages = [], []
    for endpoint, kind in (("issues", "issue"), ("merge_requests", "change")):
        asked = {"state": "opened", "order_by": "updated_at", "per_page": LIMIT}
        asked |= {"search": query} if query else {}
        reply = client.get(
            f"{origin}/api/v4/projects/{project}/{endpoint}?{urlencode(asked)}", max_age=max_age
        )
        pages.append(reply)
        items += [
            Item(
                kind=kind,
                title=i["title"],
                url=i["web_url"],
                created_at=to_utc(i["created_at"]),
                updated_at=to_utc(i["updated_at"]),
                state=i["state"],
                replies=i.get("user_notes_count", 0),
                labels=tuple(i.get("labels", ())),
                assigned=bool(i.get("assignees") or i.get("assignee")),
            )
            for i in reply.json()
        ]
    return Reading(f"{origin}/{path}", "gitlab", tuple(items), tuple(pages))


def gerrit(client: Client, url: str, query: str, max_age: float) -> Reading:
    """Open changes on a Gerrit server. The path, if any, names the project."""
    origin, path = _origin(url)
    prefix = "/r" if path == "r" or path.startswith("r/") else ""
    project = path.removeprefix("r").strip("/") if prefix else path
    project = re.sub(r"^(?:q/.*|admin/repos/|plugins/gitiles/)", "", project)
    clean = re.sub(r'["\\]', " ", query).strip()
    terms = ["status:open"]
    terms += [f'project:"{project}"'] if project else []
    terms += [f'message:"{clean}"'] if clean else []
    asked = urlencode({"q": " ".join(terms), "n": LIMIT})
    reply = client.get(f"{origin}{prefix}/changes/?{asked}", max_age=max_age)
    items = [
        Item(
            kind="change",
            title=r["subject"],
            url=f"{origin}{prefix}/c/{r['project']}/+/{r['_number']}",
            created_at=_gerrit_time(r["created"]),
            updated_at=_gerrit_time(r["updated"]),
            state=r["status"].lower(),
            replies=r.get("total_comment_count", 0),
            labels=tuple(r.get("hashtags", ())),
        )
        for r in json.loads(reply.text.removeprefix(")]}'"))
    ]
    return Reading(f"{origin}/{path}".rstrip("/"), "gerrit", tuple(items), (reply,))


def _gerrit_time(text: str) -> str:
    return to_utc(text.split(".")[0].replace(" ", "T") + "Z")


def jira(client: Client, url: str, query: str, max_age: float) -> Reading:
    """Unresolved issues of a Jira project, such as https://jira.example.org/projects/ABC."""
    origin, path = _origin(url)
    found = re.search(r"(?:projects|browse)/([A-Z][A-Z0-9_]+)", path)
    if not found:
        raise UnknownSiteError("a Jira address must name a project, such as /projects/ABC")
    base = origin + ("/jira" if path.startswith("jira/") else "")
    clean = re.sub(r'["\\]', " ", query).strip()
    matching = f' AND text ~ "{clean}"' if clean else ""
    asked = {
        "jql": f"project = {found[1]} AND resolution = Unresolved{matching} ORDER BY updated DESC",
        "maxResults": LIMIT,
        "fields": "summary,created,updated,status,labels,assignee,comment",
    }
    try:
        reply = client.get(f"{base}/rest/api/2/search?{urlencode(asked)}", max_age=max_age)
    except FetchError as error:
        if error.status != 410:
            raise
        # Jira Cloud removed the old address. Servers that people run themselves still have only that one.
        reply = client.get(f"{base}/rest/api/3/search/jql?{urlencode(asked)}", max_age=max_age)
    items = []
    for row in reply.json()["issues"]:
        about = row["fields"]
        items.append(
            Item(
                kind="issue",
                title=about["summary"],
                url=f"{base}/browse/{row['key']}",
                created_at=_jira_time(about["created"]),
                updated_at=_jira_time(about["updated"]),
                state=about["status"]["name"],
                replies=(about.get("comment") or {}).get("total", 0),
                labels=tuple(about.get("labels") or ()),
                assigned=about.get("assignee") is not None,
            )
        )
    return Reading(f"{base}/projects/{found[1]}", "jira", tuple(items), (reply,))


def _jira_time(text: str) -> str:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%f%z").astimezone(UTC).strftime(FORMAT)


def discourse(client: Client, url: str, query: str, max_age: float) -> Reading:
    """Latest topics of a Discourse forum or category, or the topics that match a search."""
    origin, path = _origin(url)
    if query:
        asked = urlencode({"q": f"{query} order:latest"})
        reply = client.get(f"{origin}/search.json?{asked}", max_age=max_age)
        topics = reply.json().get("topics", [])
    else:
        listing = f"{path}.json" if path.startswith("c/") else "latest.json"
        reply = client.get(f"{origin}/{listing}", max_age=max_age)
        topics = reply.json()["topic_list"]["topics"]
    items = [
        Item(
            kind="topic",
            title=t["title"],
            url=f"{origin}/t/{t['slug']}/{t['id']}",
            created_at=to_utc(t["created_at"]),
            updated_at=to_utc(t.get("last_posted_at") or t["created_at"]),
            state="closed" if t.get("closed") else "open",
            replies=max(t.get("posts_count", 1) - 1, 0),
            labels=tuple(x["name"] if isinstance(x, dict) else str(x) for x in t.get("tags") or ()),
        )
        for t in topics
    ]
    return Reading(f"{origin}/{path}".rstrip("/"), "discourse", tuple(items), (reply,))


_MESSAGE = re.compile(r"^From .+? at .+?$\n(?=From: )", re.M)
_REPLY_MARK = re.compile(r"^(?:\s*(?:re|fwd?|aw):|\s*\[[^\]]*\])+\s*", re.I)


def pipermail(client: Client, url: str, query: str, max_age: float) -> Reading:
    """Threads of the two newest months of a Mailman 2 archive."""
    base = url if url.endswith("/") else f"{url}/"
    index = client.get(base, max_age=max_age)
    months = re.findall(r'href="(20\d\d-[A-Z][a-z]+)\.txt(\.gz)?"', index.text, re.I)[:2]
    if not months:
        raise UnknownSiteError("no monthly text archive on that page")
    threads: dict[str, list[tuple[str, str]]] = {}
    pages = [index]
    for month, packed in months:
        reply = client.get(f"{base}{month}.txt{packed}", max_age=max_age)
        pages.append(reply)
        body = gzip.decompress(reply.body) if reply.body[:2] == b"\x1f\x8b" else reply.body
        for message in _MESSAGE.split(body.decode("utf-8", "replace"))[1:]:
            subject = re.search(r"^Subject: (.+(?:\n[ \t].+)*)", message, re.M)
            sent = re.search(r"^Date: (.+)$", message, re.M)
            if subject and sent and (when := _mail_time(sent[1])):
                title = re.sub(r"\s+", " ", _REPLY_MARK.sub("", subject[1])).strip()
                threads.setdefault(title, []).append((when, month))
    wanted = query.lower().split()
    items = [
        Item(
            kind="mail",
            title=title,
            url=f"{base}{max(posts)[1]}/thread.html",
            created_at=min(posts)[0],
            updated_at=max(posts)[0],
            state="open",
            replies=len(posts) - 1,
        )
        for title, posts in threads.items()
        if title and all(w in title.lower() for w in wanted)
    ]
    return Reading(base, "pipermail", tuple(items), tuple(pages))


def _mail_time(text: str) -> str | None:
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return (when if when.tzinfo else when.replace(tzinfo=UTC)).astimezone(UTC).strftime(FORMAT)


READERS: dict[str, Callable[[Client, str, str, float], Reading]] = {
    "gitlab": gitlab,
    "gerrit": gerrit,
    "jira": jira,
    "discourse": discourse,
    "pipermail": pipermail,
}
_PROBES = (
    ("discourse", "/site/basic-info.json"),
    ("gitlab", "/api/v4/projects?per_page=1&simple=true"),
)


def system_of(client: Client, url: str) -> str:
    """Guess from the address, then ask the server one harmless question."""
    parts = urlsplit(url)
    host, path = parts.hostname or "", parts.path
    if "/pipermail/" in path:
        return "pipermail"
    if host.startswith("gitlab."):
        return "gitlab"
    if re.search(r"/(?:projects|browse)/[A-Z][A-Z0-9_]+", path):
        return "jira"
    if "gerrit" in host or host.startswith(("review.", "codereview.")):
        return "gerrit"
    origin, _ = _origin(url)
    for system, probe in _PROBES:
        try:
            client.get(origin + probe, max_age=30 * 86400).json()
        except (FetchError, ValueError):
            continue
        return system
    raise UnknownSiteError(
        f"{url} is not a GitLab, Gerrit, Jira, Discourse or Mailman address that Trackr can read."
    )


def read(
    client: Client, url: str, *, query: str = "", system: str | None = None, max_age: float = 3600
) -> Reading:
    chosen = system or system_of(client, url)
    if chosen not in READERS:
        raise UnknownSiteError(f"unknown system {chosen!r}; choose from {', '.join(READERS)}")
    found = READERS[chosen](client, url, query, max_age)
    newest = sorted(found.items, key=lambda i: parse_utc(i.updated_at), reverse=True)
    return Reading(found.site, found.system, tuple(newest), found.pages)

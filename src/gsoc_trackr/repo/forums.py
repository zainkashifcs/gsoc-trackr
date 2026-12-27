"""Find the rules for applicants that an organisation posts in its own forum.

Some organisations keep a page with ideas and put everything else into a forum category for GSoC. Most threads
there are about single ideas or come from applicants. The rules stand in the few that the staff opened.
Discourse is the only forum software that is read.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.repo.links import Place, links
from gsoc_trackr.repo.pages import DAY, Document

MAX_CATEGORIES, MAX_THREADS, LIST_PAGES = 2, 3, 2
_CATEGORY = re.compile(r"/c/(?:[^/]+/)*[^/]*(?:gsoc|summer[-_]?of[-_]?code|outreach)[^/]*(?:/\d+)?/?", re.I)
_GUIDANCE = re.compile(
    r"\b(?:info|information|guid\w+|rules?|polic\w+|how to|apply\w*|applications?|proposals?|templates?|faq"
    r"|read (?:this|me)|requirements?|welcome)\b",
    re.I,
)
_YEAR = re.compile(r"\b20[12]\d\b")


def categories(documents: Iterable[Document], place: Place) -> list[str]:
    """Categories about GSoC in the project's own forum that the pages link to."""
    found = [
        address.partition("#")[0].partition("?")[0].rstrip("/")
        for d in documents
        for _, address, _ in links(d.url, d.body)
        if _CATEGORY.fullmatch(urlsplit(address).path) and place.owns(address)
    ]
    return list(dict.fromkeys(found))[:MAX_CATEGORIES]


def _threads(client: Client, category: str, max_age: float) -> list[dict[str, Any]]:
    """Threads that the staff opened, from the first pages of the list."""
    found: dict[int, dict[str, Any]] = {}
    for number in range(LIST_PAGES):
        address = f"{category}.json" + (f"?page={number}" if number else "")
        try:
            shown = client.get(address, max_age=max_age).json()
            staff = {u["id"] for u in shown["users"] if u.get("admin") or u.get("moderator")}
            topics = shown["topic_list"]["topics"]
            found |= {t["id"]: t for t in topics if t["posters"] and t["posters"][0]["user_id"] in staff}
        except (FetchError, ValueError, KeyError, TypeError):
            break
        if not topics:
            break
    return list(found.values())


def guidance(client: Client, category: str, *, max_age: float = DAY) -> list[str]:
    """Addresses of the newest threads with general guidance, of the last two years that have any.

    A thread for the coming year may not repeat a rule that was given a year ago, so both are read.
    """

    def when(topic: dict[str, Any]) -> tuple[int, str]:
        return int(max(_YEAR.findall(topic["title"]), default=topic["created_at"][:4])), topic["created_at"]

    chosen = sorted(
        (t for t in _threads(client, category, max_age) if _GUIDANCE.search(t["title"])),
        key=when,
        reverse=True,
    )
    recent = [t for t in chosen if when(t)[0] >= when(chosen[0])[0] - 1]
    where = urlsplit(category)
    return [f"{where.scheme}://{where.netloc}/t/{t['slug']}/{t['id']}" for t in recent[:MAX_THREADS]]

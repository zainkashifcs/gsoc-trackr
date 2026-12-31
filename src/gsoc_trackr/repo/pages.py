"""Read one page in the form in which its text is easiest to find: a plain file, a wiki page or a forum thread."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Any
from urllib.parse import urldefrag, urlsplit

from gsoc_trackr.net import Client, FetchError, RateBudgetError
from gsoc_trackr.net.client import Response
from gsoc_trackr.timeutil import to_utc

DAY = 86400
# The staff of a forum makes people leaders by hand.
LEADER = 4
# Anybody can write there, and such a page does not say who speaks for the project.
_ANYBODY = re.compile(
    r"/pipermail/|/archives/list/|/mailarchive/|//groups\.google\.com/|/(?:viewtopic|showthread)\.php", re.I
)
_LISTING = re.compile(r"/_history$|/Special:|[?&](?:action|format)=|/log-?in\b", re.I)
_WIKI = re.compile(r"https://github\.com/([^/]+/[^/]+)/wiki(?:/([^/?#]+))?")
_WIKI_BODY = re.compile(
    r"<div id=\"wiki-body\".*?(?=<div id=\"wiki-footer\"|<div class=\"wiki-rightbar\"|\Z)", re.S
)
# A thread of a Discourse forum, with or without its title and the number of one post.
_THREAD = re.compile(r"(https?://[^/]+)/t/(?:[^/]*[^/\d][^/]*/)?(\d+)(?:/\d+)?/?(?:\?.*)?")


@dataclass(frozen=True, slots=True)
class Document:
    url: str  # where a person can read it
    path: str | None
    body: str
    content_type: str
    fetched_at: str
    # Date of the last commit that changed a file, or of a forum post.
    written_at: str | None = None
    dated_by: str = "git"
    etag: str | None = None
    last_modified: str | None = None
    raw_sha256: str | None = None
    commit: str | None = None

    @property
    def body_sha256(self) -> str:
        return self.raw_sha256 or sha256(self.body.encode()).hexdigest()

    @property
    def is_html(self) -> bool:
        return "html" in self.content_type or (self.path or "").lower().endswith((".html", ".htm"))

    def permalink(self, line: int) -> str | None:
        url = urldefrag(self.url).url
        file = re.fullmatch(r"(https://github\.com/[^/]+/[^/]+/blob/|https://[^/]+/.+/-/blob/)([^/]+)(/.+)", url)
        if file and not self.is_html:
            ref = self.commit if self.commit and file[2] == "HEAD" else file[2]
            return f"{file[1]}{ref}{file[3]}#L{line}"
        return None

    @classmethod
    def from_response(
        cls, url: str, path: str | None, reply: Response, *, content_type: str | None = None,
        written_at: str | None = None,
    ) -> Document:
        return cls(
            url, path, reply.text,
            reply.headers.get("content-type", "") if content_type is None else content_type,
            reply.fetched_at, written_at, etag=reply.headers.get("etag"),
            last_modified=reply.headers.get("last-modified"), raw_sha256=sha256(reply.body).hexdigest(),
        )


def source_address(url: str) -> tuple[str, str | None]:
    """GitHub shows files and wiki pages inside an application page. Read the plain file instead."""
    url = urldefrag(url).url
    file = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/blob/([^?#]+)", url)
    if file:
        return f"https://raw.githubusercontent.com/{file[1]}/{file[2]}", file[2].split("/", 1)[-1]
    gitlab = re.fullmatch(r"(https://[^/]+/.+)/-/blob/([^/]+)/([^?#]+)", url)
    if gitlab:
        return f"{gitlab[1]}/-/raw/{gitlab[2]}/{gitlab[3]}", gitlab[3]
    if wiki := _WIKI.fullmatch(url):
        name = wiki[2] or "Home"
        return f"https://raw.githubusercontent.com/wiki/{wiki[1]}/{name}.md", f"{name}.md"
    front = re.fullmatch(r"https://github\.com/([^/?#]+/[^/?#]+)/?(?:\?[^#]*)?", url)
    if front:
        return f"https://raw.githubusercontent.com/{front[1]}/HEAD/README.md", "README.md"
    return url, None


def is_listing(url: str) -> bool:
    """Pages about pages, such as a history or a form to log in."""
    return bool(_LISTING.search(url))


def read(client: Client, url: str, *, max_age: float = DAY) -> list[Document]:
    """One web page, or those posts of a forum thread that speak for the project. Empty if it cannot be read.

    Pages fail often and must not stop a scan.
    """
    if _ANYBODY.search(url):
        return []
    posts = _posts(client, url, max_age)
    if posts is not None:
        return posts
    found = _plain(client, url, max_age)
    return [found] if found else []


def is_silent(client: Client, url: str, *, max_age: float = DAY) -> bool:
    """Whether an unreadable document lacks a confirmed deletion."""
    thread = _THREAD.fullmatch(urldefrag(url).url)
    address = f"{thread[1]}/t/{thread[2]}.json" if thread else source_address(url)[0]
    try:
        reply = client.get(address, max_age=max_age, ok=(200, 404, 410))
        wiki = urldefrag(url).url
        if reply.status in (404, 410) and _WIKI.fullmatch(wiki):
            reply = client.get(wiki, max_age=max_age, ok=(200, 404, 410))
    except FetchError:
        return True
    return reply.status == 200


def page(client: Client, url: str, *, max_age: float = DAY) -> Document | None:
    """The same as one document, or None."""
    found = read(client, url, max_age=max_age)
    if not found or found[0].dated_by != "server_timestamp":
        return found[0] if found else None
    return replace(found[0], url=url, body="\n".join(d.body for d in found), written_at=None)


def _plain(client: Client, url: str, max_age: float) -> Document | None:
    address, path = source_address(url)
    try:
        reply = client.get(address, max_age=max_age)
    except FetchError as error:
        if isinstance(error, RateBudgetError) and "github" in (urlsplit(address).hostname or ""):
            raise
        return _shown_wiki(client, url, max_age) if error.status == 404 else None
    kind = reply.headers.get("content-type", "")
    if kind and not re.search(r"html|text|markdown", kind):
        return None
    return Document.from_response(url, path or urlsplit(url).path, reply)


def _shown_wiki(client: Client, url: str, max_age: float) -> Document | None:
    """Some wikis have no plain files. Their text stands in the page that GitHub shows."""
    address = urldefrag(url).url
    if not _WIKI.fullmatch(address):
        return None
    try:
        reply = client.get(address, max_age=max_age)
    except FetchError:
        return None
    body = _WIKI_BODY.search(reply.text)
    if not body:
        return None
    return replace(Document.from_response(url, urlsplit(url).path, reply), body=body[0],
                   content_type="text/html", raw_sha256=None)


def _posts(client: Client, url: str, max_age: float) -> list[Document] | None:
    """What the staff of a forum wrote in a thread. None if the address is no such thread.

    Anybody can ask and answer in a forum. A sentence of a visitor is no rule of the project, so a thread that
    does not say who wrote what is left out.
    """
    thread = _THREAD.fullmatch(urldefrag(url).url)
    if not thread:
        return None
    site, number = thread.groups()
    try:
        reply = client.get(f"{site}/t/{number}.json", max_age=max_age)
        posts = reply.json()["post_stream"]["posts"]
        speak = [p for p in posts if p["staff"] or p.get("trust_level") == LEADER]
        return [_post(site, p, reply) for p in speak if p["cooked"]]
    except (FetchError, ValueError, KeyError, TypeError):
        return []


def _post(site: str, post: dict[str, Any], reply: Response) -> Document:
    edited = post.get("version", 1) > 1
    return Document(
        url=f"{site}/t/{post['topic_slug']}/{post['topic_id']}/{post['post_number']}",
        path=None,
        body=post["cooked"],
        content_type="text/html",
        fetched_at=reply.fetched_at,
        written_at=min(to_utc(post["updated_at"] if edited else post["created_at"]), reply.fetched_at),
        dated_by="server_timestamp",
        etag=reply.headers.get("etag"),
        last_modified=reply.headers.get("last-modified"),
    )

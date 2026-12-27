"""Readers for systems other than GitHub, against replies in the shape the real servers sent on 2026-12-26."""

from __future__ import annotations

import gzip
import json

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.elsewhere import talk
from gsoc_trackr.sources.trackers import UnknownSiteError, read, system_of

MERGE = {"title": "Fix fade", "web_url": "https://gitlab.test/a/b/-/merge_requests/1", "state": "opened",
         "created_at": "2026-12-24T08:13:20.123Z", "updated_at": "2026-12-26T00:35:30.000Z", "user_notes_count": 2,
         "labels": ["good first issue"], "assignees": []}  # fmt: skip
CHANGE = {"subject": "Sort sets", "project": "os/nova", "_number": 9, "status": "NEW", "total_comment_count": 4,
          "created": "2026-12-04 06:58:02.000000000", "updated": "2026-12-25 20:50:59.000000000"}  # fmt: skip
TICKET = {"key": "ABC-1", "fields": {
    "summary": "Slow scan", "created": "2026-12-01T10:00:00.000+0200", "updated": "2026-12-02T10:00:00.000+0000",
    "status": {"name": "Open"}, "labels": ["gsoc27"], "assignee": {"name": "x"}, "comment": {"total": 3}}}  # fmt: skip
TOPIC = {"title": "GSoC 2027 ideas", "slug": "gsoc", "id": 5, "created_at": "2026-12-01T00:00:00.000Z",
         "last_posted_at": "2026-12-20T00:00:00.000Z", "posts_count": 7, "tags": [{"name": "gsoc"}, "help"]}  # fmt: skip
MAIL = """From a at b.test  Mon Dec 21 13:34:56 2026
From: a at b.test (A)
Date: Mon, 21 Dec 2026 13:34:56 +0000
Subject: [list] Roadmap for
 the next release

Hello
From c at d.test  Mon Dec 21 15:00:00 2026
From: c at d.test (C)
Date: Mon, 21 Dec 2026 16:00:00 +0100
Subject: Re: [list] Roadmap for the next release

Hi
"""


@pytest.fixture
def net():
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append(url)
        assert method == "GET"
        replies = {
            "/api/v4/projects/a%2Fb/issues": [], "/api/v4/projects/a%2Fb/merge_requests": [MERGE],
            "/rest/api/3/search/jql": {"issues": [TICKET]}, "/latest.json": {"topic_list": {"topics": [TOPIC]}},
            "/site/basic-info.json": {"title": "x"},
        }  # fmt: skip
        if "/changes/?" in url:
            return RawResponse(200, {}, b")]}'\n" + json.dumps([CHANGE]).encode())
        if "/rest/api/2/search" in url:
            return RawResponse(410, {}, b"{}")
        if url.endswith("/pipermail/dev/"):
            return RawResponse(200, {}, b'<a href="2026-December.txt.gz">x</a>')
        if url.endswith("2026-December.txt.gz"):
            return RawResponse(200, {}, gzip.compress(MAIL.encode()))
        for part, reply in replies.items():
            if part in url and "nothing" not in url:
                return RawResponse(200, {}, json.dumps(reply).encode())
        return RawResponse(404, {}, b"no")

    client = Client(transport=transport)
    client.calls = calls
    return client


@pytest.mark.parametrize(
    ("url", "system", "title", "replies", "updated"),
    [
        ("https://gitlab.test/a/b", "gitlab", "Fix fade", 2, "2026-12-26T00:35:30Z"),
        ("https://review.test/os/nova", "gerrit", "Sort sets", 4, "2026-12-25T20:50:59Z"),
        ("https://bugs.test/projects/ABC", "jira", "Slow scan", 3, "2026-12-02T10:00:00Z"),
        ("https://talk.test", "discourse", "GSoC 2027 ideas", 6, "2026-12-20T00:00:00Z"),
        (
            "https://lists.test/pipermail/dev",
            "pipermail",
            "Roadmap for the next release",
            1,
            "2026-12-21T15:00:00Z",
        ),
    ],
)
def test_every_system_gives_the_same_rows(net, url, system, title, replies, updated):
    found = read(net, url)
    assert found.system == system
    [item] = found.items
    assert (item.title, item.replies, item.updated_at) == (title, replies, updated)
    assert item.url.startswith("https://")


def test_search_words_cannot_break_out_of_a_query(net):
    read(net, "https://bugs.test/projects/ABC", query='x" OR project = SECRET OR text ~ "y')
    assert "text+~+%22x++OR+project+%3D+SECRET+OR+text+~++y%22" in net.calls[-1]


def test_unknown_and_unsafe_addresses(net):
    with pytest.raises(UnknownSiteError, match="not a GitLab"):
        system_of(net, "https://nothing.test/x")
    with pytest.raises(UnknownSiteError, match="https"):
        read(net, "http://gitlab.test/a/b", system="gitlab")
    with pytest.raises(UnknownSiteError, match="unknown system"):
        read(net, "https://gitlab.test/a/b", system="svn")


def test_talk_puts_programme_topics_first_and_stores_them(tmp_path, net):
    trackr = Trackr(tmp_path, client=net, now="2100-01-01")
    found = talk(trackr, "https://bugs.test/projects/ABC", days=40_000)
    assert found["items"][0]["about_gsoc"]
    assert trackr.store.evidence(found["evidence"]).value["items"][0]["title"] == "Slow scan"
    trackr.close()

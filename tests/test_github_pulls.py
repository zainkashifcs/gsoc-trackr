from __future__ import annotations

import json
import re

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.github import (
    TooManyPullsError,
    collect_pulls,
    first_pull_numbers,
    is_bot,
    load_pulls,
    parse_pull,
    pulls_coverage,
)


def person(login, kind="User"):
    return {"__typename": kind, "login": login}


def note(login, at, association="NONE", kind="User"):
    return {"createdAt": at, "authorAssociation": association, "author": person(login, kind)}


def node(number, author="new", created="2026-10-01T00:00:00Z", **extra):
    base = {
        "number": number,
        "createdAt": created,
        "updatedAt": created,
        "mergedAt": None,
        "closedAt": None,
        "isDraft": False,
        "authorAssociation": "NONE",
        "author": person(author) if author else None,
        "mergedBy": None,
        "comments": {"totalCount": 0, "nodes": []},
        "reviews": {"totalCount": 0, "nodes": []},
        "timelineItems": {"nodes": []},
        "labels": {"nodes": []},
    }
    return {**base, **extra}


class FakeGitHub:
    """Answers the two queries the collector sends, from a list of nodes, newest first."""

    def __init__(self, nodes, firsts, page=2, answers=None):
        self.nodes, self.firsts, self.page, self.bodies = nodes, firsts, page, []
        self.answers = answers or {}

    def size_of(self, query):
        return self.page

    def __call__(self, method, url, headers, body, timeout):
        sent = json.loads(body)
        self.bodies.append(sent)
        size = self.size_of(sent["query"])
        if "pullRequest(number" in sent["query"]:
            full = self.answers[sent["variables"]["number"]]
            start = int(sent["variables"]["comments"] or 0)
            page = {"hasNextPage": start + 100 < len(full), "endCursor": str(min(start + 100, len(full)))}
            empty = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
            comments = {"pageInfo": page, "nodes": full[start : start + 100]}
            data = {"repository": {"pullRequest": {"comments": comments, "reviews": empty}}}
        elif "pullRequests" in sent["query"]:
            start = int(sent["variables"]["cursor"] or 0)
            chunk = self.nodes[start : start + size]
            more = start + size < len(self.nodes)
            data = {
                "repository": {
                    "pullRequests": {
                        "totalCount": len(self.nodes),
                        "pageInfo": {"hasNextPage": more, "endCursor": str(start + size)},
                        "nodes": chunk,
                    }
                }
            }
        else:
            logins = re.findall(r"author:([\w-]+)", sent["query"])
            data = {
                f"a{i}": {"nodes": [{"number": self.firsts[a]}] if a in self.firsts else []}
                for i, a in enumerate(logins)
            }
        return RawResponse(200, {}, json.dumps({"data": data}).encode())


def test_answers_skip_the_author_and_bots():
    pull = parse_pull(
        node(
            1,
            comments={
                "nodes": [
                    note("new", "2026-10-01T01:00:00Z"),
                    note("ci", "2026-10-01T02:00:00Z", kind="Bot"),
                    note("other", "2026-10-01T03:00:00Z"),
                    note("boss", "2026-10-02T00:00:00Z", "MEMBER"),
                ]
            },
            reviews={"nodes": [note("boss2", "2026-10-01T20:00:00Z", "OWNER")]},
        )
    )
    assert pull.first_response(maintainer_only=False).by == "other"
    assert pull.first_response(maintainer_only=True).by == "boss2"


def test_merge_and_close_by_others_count_as_answers():
    merged = parse_pull(
        node(1, mergedAt="2026-10-03T00:00:00Z", closedAt="2026-10-03T00:00:00Z", mergedBy=person("boss"))
    )
    assert (merged.outcome, merged.responses[0].kind) == ("merged", "merge")
    event = {"createdAt": "2026-10-04T00:00:00Z", "actor": person("boss")}
    closed = parse_pull(node(2, closedAt="2026-10-04T00:00:00Z", timelineItems={"nodes": [event]}))
    assert (closed.outcome, closed.responses[0].kind) == ("closed", "close")
    own = {"createdAt": "2026-10-04T00:00:00Z", "actor": person("new")}
    withdrawn = parse_pull(node(3, closedAt="2026-10-04T00:00:00Z", timelineItems={"nodes": [own]}))
    assert withdrawn.responses == ()
    # Closed by a maintainer, opened again, then closed by its author.
    reopened = parse_pull(node(4, closedAt="2026-10-05T00:00:00Z", timelineItems={"nodes": [event, own]}))
    assert reopened.first_response(maintainer_only=True).by == "boss"


def test_a_late_maintainer_is_found_behind_twenty_other_comments(store):
    chatter = [note(f"p{i}", f"2026-10-01T01:{i % 60:02}:00Z") for i in range(130)]
    late = note("boss", "2026-10-02T00:00:00Z", "MEMBER")
    full = {5: [*chatter, late], 6: chatter, 7: [late, *chatter]}
    nodes = [
        node(n, f"new{n}", comments={"totalCount": len(full[n]), "nodes": full[n][:20]}) for n in (7, 6, 5)
    ]
    github = FakeGitHub(nodes, {}, answers=full)
    collect_pulls(Client(transport=github), store, "o/r", since="2026-09-01")
    pulls, _ = load_pulls(store.as_of("2030-01-01"), "o/r")
    staff = {p.number: p.first_response(maintainer_only=True) for p in pulls}
    assert (staff[5].by, staff[6], staff[7].by) == ("boss", None, "boss")
    asked = [b["variables"]["number"] for b in github.bodies if "pullRequest(number" in b["query"]]
    assert sorted(asked) == [5, 5, 6, 6]  # number 7 was answered among the first twenty


@pytest.mark.parametrize(
    ("login", "kind", "expected"),
    [
        ("x[bot]", "User", True),
        ("ci", "Bot", True),
        ("llvmbot", "User", True),
        ("talbot", "User", False),
        ("Root-CI", "User", True),
        ("some-robot", "User", True),
    ],
)
def test_bot_detection(login, kind, expected):
    assert is_bot(person(login, kind)) is expected


def test_deleted_author_is_kept_but_never_called_new(store):
    github = FakeGitHub([node(5, author=None)], {})
    collect_pulls(Client(transport=github), store, "o/r", since="2026-09-01")
    [pull], _ = load_pulls(store.as_of("2030-01-01"), "o/r")
    assert (pull.author, pull.first_by_author) == ("ghost", None)


def test_collection_stops_at_the_window_and_marks_first_pulls(store):
    github = FakeGitHub(
        [
            node(9, "regular", "2026-10-09T00:00:00Z"),
            node(8, "fresh", "2026-10-08T00:00:00Z", authorAssociation="CONTRIBUTOR"),
            node(7, "fresh", "2026-10-07T00:00:00Z", authorAssociation="CONTRIBUTOR"),
            node(3, "old", "2026-08-01T00:00:00Z"),
            node(2, "older", "2026-07-01T00:00:00Z"),
        ],
        {"regular": 1, "fresh": 7},
    )
    assert collect_pulls(Client(transport=github), store, "O/R", since="2026-10-01") == 3
    pulls, rows = load_pulls(store.as_of("2030-01-01"), "o/r")
    assert {p.number: p.first_by_author for p in pulls} == {7: True, 8: False, 9: False}
    assert sorted(rows) == [7, 8, 9]
    assert len([b for b in github.bodies if "pullRequests" in b["query"]]) == 2


def test_unknown_to_search_stays_unknown(store):
    github = FakeGitHub([node(4, "hidden")], {})
    collect_pulls(Client(transport=github), store, "o/r", since="2026-09-01")
    [pull], _ = load_pulls(store.as_of("2030-01-01"), "o/r")
    assert pull.first_by_author is None


def test_an_earlier_pull_request_that_the_search_left_out_counts(store):
    # Seen on opencv/opencv: the search called #30422 somebody's first, and #29926 stood in the same list.
    github = FakeGitHub([node(9, "zoe"), node(8, "zoe"), node(7, "zoe")], {"zoe": 8})
    collect_pulls(Client(transport=github), store, "o/r", since="2026-09-01")
    pulls, _ = load_pulls(store.as_of("2030-01-01"), "o/r")
    assert {p.number: p.first_by_author for p in pulls} == {7: True, 8: False, 9: False}


def test_login_cannot_inject_into_the_query():
    github = FakeGitHub([], {})
    assert first_pull_numbers(Client(transport=github), "o/r", ['x") { mutation', "ok"]) == {"ok": None}
    assert "mutation" not in github.bodies[0]["query"]


def test_repository_name_is_validated(store):
    with pytest.raises(ValueError, match="owner/name"):
        collect_pulls(Client(transport=FakeGitHub([], {})), store, "o/r is:public", since="2026-09-01")


def test_latest_reading_wins(store):
    client = Client(transport=FakeGitHub([node(4, "a")], {"a": 4}))
    collect_pulls(client, store, "o/r", since="2026-09-01")
    merged = node(4, "a", mergedAt="2026-10-03T00:00:00Z", mergedBy=person("boss"))
    later = Client(transport=FakeGitHub([merged], {"a": 4}), clock=lambda: 4102444800.0)
    collect_pulls(later, store, "o/r", since="2026-09-01")
    [pull], _ = load_pulls(store.as_of("2100-01-02"), "o/r")
    assert pull.outcome == "merged"
    [before], _ = load_pulls(store.as_of("2099-01-01"), "o/r")
    assert before.outcome == "open"


def test_a_window_that_is_too_large_stores_nothing(store):
    github = FakeGitHub([node(i, "a", "2026-10-09T00:00:00Z") for i in range(9, 0, -1)], {"a": 1})
    with pytest.raises(TooManyPullsError, match="label"):
        collect_pulls(Client(transport=github), store, "o/r", since="2026-10-01", max_pages=2)
    assert store.count("evidence") == 0


def test_labels_narrow_the_query_and_the_view(store):
    tagged = node(9, "a", "2026-10-09T00:00:00Z", labels={"nodes": [{"name": "libc"}]})
    github = FakeGitHub([tagged, node(8, "b", "2026-10-08T00:00:00Z")], {"a": 9, "b": 8})
    collect_pulls(Client(transport=github), store, "o/r", since="2026-10-01", label="libc")
    assert github.bodies[0]["variables"]["labels"] == ["libc"]
    view = store.as_of("2030-01-01")
    assert [p.number for p in load_pulls(view, "o/r", label="libc")[0]] == [9]
    assert pulls_coverage(view, "o/r") is None
    assert pulls_coverage(view, "o/r", "libc")[0] == "2026-10-01T00:00:00Z"

"""Rules that stand in an organisation's forum. The forum here is invented."""

from __future__ import annotations

import json

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.forums import categories, guidance
from gsoc_trackr.repo.links import place_of
from gsoc_trackr.repo.pages import Document, page, read
from gsoc_trackr.repo.policy_sources import collect_policy, load_policy

FORUM = "https://talk.pq.test"
STAFF, VISITOR = 1, 2
BAN = "GSoC proposals generated using Large Language Models (LLMs) will not be accepted."


def topic(number, title, *, by=STAFF, on="2026-02-24"):
    return {
        "id": number, "title": title, "slug": f"thread-{number}", "created_at": f"{on}T10:00:00.123Z",
        "posters": [{"description": "Original Poster", "user_id": by}],
    }  # fmt: skip


def post(number, text, *, by=STAFF, version=1):
    return {
        "post_number": number, "topic_id": 7, "topic_slug": "thread-7", "user_id": by, "staff": by == STAFF,
        "cooked": text and f"<p>{text}</p>", "version": version,
        "created_at": "2026-02-24T20:35:13.956Z", "updated_at": "2026-03-01T00:00:00.000Z",
    }  # fmt: skip


THREADS = [
    topic(1, "[GSoC 2026] Improve the parser"),
    topic(2, "How to write a proposal?", by=VISITOR),
    topic(7, "GSoC 2026: projects, proposals and other information"),
]
OLDER = [
    topic(8, "GSoC 2025: information", on="2025-03-07"),
    topic(9, "GSoC 2022: information", on="2022-03-07"),
]
POSTS = [
    post(1, "Welcome."),
    post(2, f"To add to this, {BAN}"),
    post(3, "AI tools are allowed.", by=VISITOR),
    post(4, "", by=STAFF),
]


def forum(asked=None, posts=POSTS):
    people = [{"id": STAFF, "admin": True}, {"id": VISITOR}]
    answers = {
        f"{FORUM}/c/community/gsoc.json": {"users": people, "topic_list": {"topics": THREADS}},
        f"{FORUM}/c/community/gsoc.json?page=1": {"users": people, "topic_list": {"topics": OLDER}},
        f"{FORUM}/t/7.json": posts if isinstance(posts, int) else {"post_stream": {"posts": posts}},
        "https://api.github.com/repos/p/q": {"homepage": "https://pq.test"},
        "https://pq.test/ideas": f'<a href="{FORUM}/c/community/gsoc">Forum</a>',
    }

    def transport(method, url, headers, body, timeout):
        if asked is not None:
            asked.append(url)
        found = answers.get(url)
        if found is None or isinstance(found, int):
            return RawResponse(found or 404, {}, b"")
        text = found if isinstance(found, str) else json.dumps(found)
        return RawResponse(200, {"content-type": "text/html"}, text.encode())

    return Client(transport=transport, sleep=lambda seconds: None)


@pytest.mark.parametrize(
    "address",
    [
        f"{FORUM}/t/thread-7/7",
        f"{FORUM}/t/thread-7/7/2",
        f"{FORUM}/t/7",
        f"{FORUM}/t/thread-7/7?u=somebody#x",
    ],
)
def test_of_a_thread_only_the_staff_counts(address):
    found = read(forum(), address)
    assert [d.url for d in found] == [f"{FORUM}/t/thread-7/7/1", f"{FORUM}/t/thread-7/7/2"]
    assert [d.written_at for d in found] == ["2026-02-24T20:35:13Z"] * 2
    assert not any("allowed" in d.body for d in found)


def test_the_opener_counts_only_if_the_staff_trusts_them():
    question = [post(1, "Is AI allowed? AI tools are banned elsewhere.", by=VISITOR), *POSTS[1:]]
    assert [d.url[-2:] for d in read(forum(posts=question), f"{FORUM}/t/7")] == ["/2"]
    leader = [{**question[0], "trust_level": 4}, *POSTS[1:]]
    assert [d.url[-2:] for d in read(forum(posts=leader), f"{FORUM}/t/7")] == ["/1", "/2"]


def test_a_thread_that_gives_no_answer_is_not_read_as_a_page():
    asked = []
    assert read(forum(asked, posts=503), f"{FORUM}/t/thread-7/7") == []
    assert set(asked) == {f"{FORUM}/t/7.json"}


def test_a_thread_read_as_one_page_keeps_its_address():
    address = f"{FORUM}/t/thread-7/7"
    found = page(forum(), address)
    assert (found.url, found.written_at) == (address, None)
    assert "Welcome" in found.body and "Large Language Models" in found.body and "allowed" not in found.body


def test_an_edited_post_counts_from_its_last_change(monkeypatch):
    monkeypatch.setitem(POSTS[1], "version", 3)
    assert read(forum(), f"{FORUM}/t/7")[1].written_at == "2026-03-01T00:00:00Z"


@pytest.mark.parametrize("status", [200, 404])
def test_a_thread_that_does_not_say_who_wrote_what_is_left_out(status):
    def web(method, url, headers, body, timeout):
        html = b"<p>GSoC proposals written by AI tools will be rejected.</p>"
        return RawResponse(status if url.endswith(".json") else 200, {"content-type": "text/html"}, html)

    assert read(Client(transport=web), f"{FORUM}/t/thread-7/7") == []


@pytest.mark.parametrize(
    "address",
    [
        "https://lists.pq.test/pipermail/gsoc/2026-March/000123.html",
        "https://lists.pq.test/archives/list/gsoc@pq.test/thread/ABC/",
        "https://forum.pq.test/viewtopic.php?t=12",
        "https://groups.google.com/g/pq-gsoc/c/abc",
    ],
)
def test_messages_on_lists_and_other_forums_are_no_rules(address):
    def web(method, url, headers, body, timeout):
        return RawResponse(200, {"content-type": "text/html"}, b"<p>AI use must be disclosed.</p>")

    assert read(Client(transport=web), address) == []
    assert len(read(Client(transport=web), "https://pq.test/gsoc/lists.html")) == 1


def test_categories_about_gsoc_in_the_projects_own_forum_are_found():
    body = f"""<a href="{FORUM}/c/community/gsoc/32?u=me">GSoC</a> <a href="{FORUM}/c/community/gsoc/32">Again</a>
<a href="{FORUM}/c/general">General</a> <a href="https://forum.other.test/c/gsoc">Another project</a>"""
    pages = [Document("https://pq.test/ideas", None, body, "text/html", "2026-12-27T00:00:00Z")]
    assert categories(pages, place_of("p/q", ["https://pq.test"])) == [f"{FORUM}/c/community/gsoc/32"]


def test_guidance_is_what_the_staff_opened_in_the_last_two_years_that_have_any():
    assert guidance(forum(), f"{FORUM}/c/community/gsoc") == [
        f"{FORUM}/t/thread-7/7",
        f"{FORUM}/t/thread-8/8",
    ]


@pytest.mark.parametrize("answer", [b"<html>", b"[]", b'{"users": []}'])
def test_a_forum_that_answers_something_else_has_no_guidance(answer):
    def web(method, url, headers, body, timeout):
        return RawResponse(200, {}, answer)

    assert guidance(Client(transport=web), f"{FORUM}/c/gsoc") == []


def test_a_rule_in_the_forum_is_found_from_the_ideas_page(store):
    collect_policy(forum(), store, "p/q", pages=["https://pq.test/ideas"])
    [rule] = [r for r in load_policy(store.as_of("2100-01-01"), "p/q") if r["topic"] == "proposal"]
    assert rule["stance"] == "banned"
    assert rule["quote"].endswith(BAN)
    assert rule["url"] == f"{FORUM}/t/thread-7/7/2"
    assert (rule["since"], rule["dated_by"]) == ("2026-02-24T20:35:13Z", "server_timestamp")

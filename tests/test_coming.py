"""What organisations say about the coming year. Every page here is invented."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from gsoc_trackr import render
from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.services.coming import account_of, coming
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.sources.coming import meaning, next_year_addresses, read_coming

YEAR = 2027


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("https://x.org/wiki/SummerOfCode2026/Projects", ["https://x.org/wiki/SummerOfCode2027/Projects"]),
        ("https://x.org/gsoc/2025/ideas-2025", ["https://x.org/gsoc/2027/ideas-2027"]),
        ("https://x.org/gsoc26/ideas", ["https://x.org/gsoc27/ideas"]),
        ("https://x.org/gsoc/ideas", []),
        ("https://x.org/t/26/ideas", []),
    ],
)
def test_the_address_for_the_coming_year(address, expected):
    assert next_year_addresses(address, YEAR) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("No GSoC on the main project in 2027", "refusal"),
        ("We have decided not to apply for Google Summer of Code 2027.", "refusal"),
        ("The Penguin Foundation will not be participating in GSoC 2027.", "refusal"),
        ("Moving to an invite-only process with a smaller cohort", "limit"),
        ("We will not consider unsolicited GSoC proposals for 2027.", "limit"),
        ("In 2027 we will only accept proposals from existing contributors to GSoC.", "limit"),
        ("Penguin is a candidate mentoring organization of the Google Summer of Code 2027.", "takes part"),
        ("We will apply to participate in GSoC 2027 for the 12th year.", "takes part"),
        ("GSoC 2027 Projects", "mention"),
        ("Unsolicited pull requests will be closed without review.", "mention"),
        ("The parallel version cannot run on overlapping ranges.", "mention"),
        ("This year we will not take part.", "refusal"),
        ("If you do not take part in the weekly GSoC 2027 meetings, you will fail.", "mention"),
        ("Students who will not apply for GSoC 2027 are welcome too.", "mention"),
        ("GSoC 2027 proposals written by an AI will not be accepted.", "mention"),
    ],
)
def test_sentences_are_sorted_by_what_they_say(text, expected):
    assert meaning(text) == expected


def found_by_title(title, association="MEMBER", **more):
    return {
        "title": title, "url": f"https://github.com/penguin/x/issues/{len(title)}", "authorAssociation": association,
        "createdAt": "2026-11-02T00:00:00Z", **more,
    }  # fmt: skip


def client_for(pages, titles=(), token="t0ken"):
    asked = []

    def transport(method, url, headers, body, timeout):
        asked.append(url)
        if url.endswith("/graphql"):
            asked.append(json.loads(body)["variables"]["q"])
            data = {
                "issues": {"nodes": list(titles)},
                "talks": {"nodes": []},
                "rateLimit": {"remaining": 4000},
            }
            return RawResponse(200, {}, json.dumps({"data": data}).encode())
        text = pages.get(url)
        if text is None:
            return RawResponse(404, {}, b"")
        kind = "text/plain" if "raw.githubusercontent" in url else "text/html"
        return RawResponse(200, {"content-type": kind}, text.encode())

    moment = datetime(2026, 12, 25, 12, tzinfo=UTC).timestamp()
    made = Client(token=token, transport=transport, clock=lambda: moment)
    made.asked = asked
    return made


OLD = "https://penguin.org/gsoc/2026/ideas"
NEW = "https://penguin.org/gsoc/2027/ideas"
NEWS = "https://blog.penguin.org/about-gsoc-2027/"


def test_the_new_page_and_the_announcement_it_links_to_are_read():
    pages = {
        OLD: f"<p>Work on https://github.com/ice/old</p><p>See <a href='{NEWS}'>changes to GSoC 2027</a>.</p>",
        NEW: "<h1>Ideas for GSoC 2027</h1><p>Port <a href='https://github.com/ice/compiler'>the compiler</a>.</p>"
        "<p>More in <a href='https://github.com/ice/compiler/issues/5'>issue 5</a>.</p>"
        "<p>We planned all of these ideas for GSoC 2027.</p><a href='https://penguin.org/login?to=gsoc-2027'>Log in</a>",
        "https://penguin.org/login?to=gsoc-2027": "<p>Log in for GSoC 2027 and more.</p>",
        NEWS: "<h1>GSoC 2027</h1><p>This will be a closed process.</p><p>We will apply for GSoC 2027.</p>"
        "<p>Other projects paused.</p>",
    }
    found = read_coming(client_for(pages), OLD, YEAR, own=["https://penguin.org"])
    assert [d.url for d in found.documents] == [NEW, OLD, NEWS]
    assert [(s.about, s.quote) for s in found.said] == [
        ("limit", "This will be a closed process."),
        ("takes part", "We will apply for GSoC 2027."),
        ("mention", "We planned all of these ideas for GSoC 2027."),
        ("mention", "See changes to GSoC 2027."),
    ]
    assert found.pages == (NEW, NEWS)
    assert found.repositories == {"ice/compiler": 2, "ice/old": 1}


def test_titles_dates_and_menus_are_no_statements():
    pages = {
        OLD: "<p>Ideas</p>",
        NEW: "<title>GSoC 2027 post - Penguin community site</title><p>November 16, 2026 GSoC 2027</p>"
        "<ul><li>Our GSoC 2027 timeline and first steps</li></ul><p>We collect ideas for GSoC 2027 (until May).</p>",
    }
    found = read_coming(client_for(pages), OLD, YEAR)
    assert [s.quote for s in found.said] == ["We collect ideas for GSoC 2027 (until May)."]


def test_what_was_decided_for_another_year_says_nothing_about_this_one():
    pages = {
        OLD: "<p>Ideas</p>",
        NEW: "<h1>GSoC 2027</h1><p>We decided not to participate in GSoC 2026.</p>"
        "<p>We will not consider unsolicited proposals, neither in 2026 nor in 2027.</p>",
    }
    found = read_coming(client_for(pages), OLD, YEAR)
    assert [(s.about, "neither in 2026" in s.quote) for s in found.said] == [("limit", True)]


def test_an_ideas_page_that_only_lists_other_pages_is_read_one_level_further():
    first, second = "https://penguin.org/gsoc/2026/compiler", "https://penguin.org/projects/gsoc2026/map.html"
    pages = {
        OLD: "<p>Rules are in https://github.com/ice/gsoc</p>"
        f"<a href='{first}'>Compiler</a> <a href='{second}'>Map</a> <a href='{OLD}?action=edit'>Edit</a>"
        "<a href='https://penguin.org/about'>About</a> <a href='https://penguin.org/gsoc/2025/old'>Last year</a>",
        first: "<p>Work on https://github.com/ice/compiler. This will be a closed process.</p>",
        second: "<p>Work on https://github.com/ice/map, see https://github.com/ice/map/issues/2</p>",
    }
    client = client_for(pages)
    found = read_coming(client, OLD, YEAR)
    assert found.repositories == {"ice/map": 2, "ice/gsoc": 1, "ice/compiler": 1}
    assert [d.url for d in found.documents] == [OLD, first, second]
    assert (found.pages, found.said) == ((), ())
    assert not [url for url in client.asked if "edit" in url or "about" in url or "2025" in url]


def test_an_ideas_page_that_names_a_repository_is_not_followed_further():
    below = f"{OLD}/compiler"
    pages = {OLD: f"<a href='{below}'>Compiler</a> in https://github.com/ice/compiler", below: "<p>More</p>"}
    assert [d.url for d in read_coming(client_for(pages), OLD, YEAR).documents] == [OLD]


def test_a_page_of_another_site_is_not_followed():
    pages = {
        OLD: "<p>Read <a href='https://other.net/gsoc-2027'>these GSoC 2027 tips</a> first.</p>",
        "https://other.net/gsoc-2027": "<h1>GSoC 2027</h1><p>No GSoC for anybody.</p>",
    }
    found = read_coming(client_for(pages), OLD, YEAR, own=["https://penguin.org"])
    assert [d.url for d in found.documents] == [OLD]
    assert [s.about for s in found.said] == ["mention"]


def test_a_missing_wiki_page_that_shows_the_front_page_is_no_page_for_the_year():
    old = "https://github.com/penguin/x/wiki/GSoC-2026"
    new = "https://github.com/penguin/x/wiki/GSoC-2027"
    shown = '<div id="wiki-body"><p>Welcome to the wiki.</p></div>'
    raw = "https://raw.githubusercontent.com/wiki/penguin/x/GSoC-{}.md"
    found = read_coming(client_for({new: shown, raw.format(2026): "Ideas"}), old, YEAR)
    assert found.pages == ()
    assert [d.url for d in found.documents] == [old]
    # A page of its own counts even if its text does not name the year.
    assert read_coming(client_for({raw.format(2027): "Ideas"}), old, YEAR).pages == (new,)


def test_a_server_that_ignores_the_name_in_the_address_shows_no_new_page():
    old, new = (f"https://penguin.org/pages/75/Ideas+{year}+GSoC" for year in (2026, 2027))
    same = "<h1>Ideas</h1><p>Soon: <a href='https://penguin.org/pages/99/GSoC-2027'>GSoC 2027</a></p>"
    assert read_coming(client_for({old: same, new: same}), old, YEAR).pages == ()
    other = "<h1>Ideas</h1><p>New ones only, without a year.</p>"
    assert read_coming(client_for({old: same, new: other}), old, YEAR).pages == ()
    assert read_coming(client_for({old: same, new: f"{other}<p>For 2027.</p>"}), old, YEAR).pages == (new,)


def test_titles_by_people_of_the_project_count_and_others_do_not():
    titles = [
        found_by_title("No GSoC on the main project in 2027"),
        found_by_title("GSoC 2027 introduction: I am a student", "NONE"),
        found_by_title("GSoC 2027 preparation", "COLLABORATOR"),
        found_by_title("Bump version to 2027.1", "MEMBER"),
    ]
    client = client_for({}, titles)
    found = read_coming(client, None, YEAR, owner="penguin")
    assert [(s.about, s.quote) for s in found.said] == [
        ("refusal", "No GSoC on the main project in 2027"),
        ("mention", "GSoC 2027 preparation"),
    ]
    assert any("user:penguin" in str(a) and "created:>=2026-07-01" in str(a) for a in client.asked)


def test_nothing_is_searched_without_a_token():
    client = client_for({}, [found_by_title("GSoC 2027")], token=None)
    assert read_coming(client, None, YEAR, owner="penguin").said == ()


# Stored and shown


@pytest.fixture
def trackr(tmp_path, store):
    pages = {
        NEW: "<h1>GSoC 2027</h1><p>We moved to an invitation-only process.</p><p>We will take part in GSoC 2027.</p>"
    }
    made = Trackr(tmp_path / "home", client=client_for(pages), now="2026-12-26")
    made.store = store
    yield made


CARD = SimpleNamespace(id="penguin", ideas_url=OLD, website="https://penguin.org")


def test_a_reading_is_stored_and_not_repeated_on_the_same_day(trackr):
    found = coming(trackr, CARD, YEAR)
    assert [s["about"] for s in found["said"]] == ["limit", "takes part"]
    assert (
        trackr.store.evidence(found["said"][0]["evidence"]).quote == "We moved to an invitation-only process."
    )
    asked = len(trackr.client.asked)
    assert coming(trackr, CARD, YEAR) == found
    assert len(trackr.client.asked) == asked
    shown = "\n".join(render.news(found))
    assert f"Page for 2027: {NEW}" in shown
    assert "About 2027, limit: ⟦data: We moved to an invitation-only process.⟧" in shown


def test_an_unreadable_page_is_said_to_be_one(trackr):
    found = coming(
        trackr, SimpleNamespace(id="walrus", ideas_url="https://walrus.test/ideas", website=None), YEAR
    )
    assert (found["read"], found["said"]) == ([], [])
    assert "could not be read" in render.news(found)[0]


def test_the_account_comes_from_the_ideas_page_or_from_past_projects(trackr):
    on_github = SimpleNamespace(
        id="penguin", ideas_url="https://github.com/ice/gsoc/blob/main/x.md", website=None
    )
    assert account_of(trackr, on_github) == "ice"
    assert account_of(trackr, CARD) is None


def test_a_title_keeps_the_day_it_was_written(tmp_path, store):
    titles = [found_by_title("No GSoC on the main project in 2027")]
    made = Trackr(tmp_path / "home", client=client_for({}, titles), now="2026-12-26")
    made.store = store
    card = SimpleNamespace(id="penguin", ideas_url="https://github.com/ice/gsoc", website=None)
    [said] = coming(made, card, YEAR)["said"]
    assert (said["about"], said["at"]) == ("refusal", "2026-11-02")
    assert store.evidence(said["evidence"]).valid_at.startswith("2026-11-02")

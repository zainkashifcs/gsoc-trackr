"""From a repository to its organisation and the rules on that organisation's pages. All names are invented."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from gsoc_trackr import render, render_strategy
from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.services import proposals
from gsoc_trackr.services.belonging import organisation_of
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.repositories import policy

NOW = "2026-12-26T00:00:00Z"
CLOCK = datetime(2026, 12, 25, 23, tzinfo=UTC).timestamp()
IDEAS = "https://umbrella.test/gsoc/2026"
ORGS = {
    "ice": (2026, "https://icecompiler.test", "https://github.com/ice/gsoc/wiki/Ideas", ["former/engine"]),
    "umbrella": (2026, "https://umbrella.test", IDEAS, ["sub/alpha", "sub/alpha", "Sub/Beta"]),
    "gone": (2019, "https://gone.test", None, ["old/tool"] * 5),
}
NAMED = {"far/named": 2, "sub/gamma": 1, "kernel/big": 1}


def renamed(name):
    return {
        "nameWithOwner": name, "owner": {"__typename": "Organization"}, "parent": None, "description": "",
        "repositoryTopics": {"nodes": []}, "primaryLanguage": None, "languages": {"edges": []},
        "stargazerCount": 5, "diskUsage": 1, "createdAt": "2020-01-01T00:00:00Z", "pushedAt": None,
        "isArchived": False, "licenseInfo": None, "isFork": False, "homepageUrl": None,
        "pullRequests": {"totalCount": 0}, "issues": {"totalCount": 0},
    }  # fmt: skip


@pytest.fixture
def web():
    pages = {
        IDEAS: "<p>GSoC proposals generated using AI will not be accepted.</p>",
        "https://api.github.com/repos/sub/alpha": {"homepage": ""},
    }
    asked = []

    def transport(method, url, headers, body, timeout):
        asked.append(url)
        if url.endswith("/graphql"):
            made = {"r0": renamed("Present/Engine"), "rateLimit": {"remaining": 4000}}
            return RawResponse(200, {}, json.dumps({"data": made}).encode())
        if url not in pages:
            return RawResponse(404, {}, b"")
        if isinstance(pages[url], int):
            return RawResponse(pages[url], {}, b"")
        text = pages[url] if isinstance(pages[url], str) else json.dumps(pages[url])
        return RawResponse(200, {"content-type": "text/html"}, text.encode())

    client = Client(transport=transport, token="t0ken", clock=lambda: CLOCK)  # noqa: S106
    client.pages, client.asked, client.transport = pages, asked, transport
    return client


@pytest.fixture
def trackr(tmp_path, web):
    made = Trackr(tmp_path, client=web, now=NOW)
    source = made.store.add_source(url="https://a.test", kind="t", observed_at="2026-12-01", body=b"a")
    common = {"observed_at": "2026-12-01", "source": source, "dated_by": "official_archive", "method": "t",
              "confidence": 1.0}  # fmt: skip
    for org, (year, website, ideas, links) in ORGS.items():
        about = {"year": year, "name": org.title(), "archive_key": org, "website": website, "ideas_url": ideas,
                 "tech_tags": [], "topic_tags": [], "categories": []}  # fmt: skip
        dated = {"subject": f"org:{org}", "valid_at": f"{year}-05-01", **common}
        made.store.add_evidence(predicate="participated", value=about, **dated)
        for number, link in enumerate(links):
            value = {
                "year": year,
                "id": f"{org}{number}",
                "code_url": f"https://github.com/{link}/pull/{number}",
            }
            made.store.add_evidence(predicate="project", value=value, **dated)
    made.store.add_evidence(
        subject="org:umbrella", predicate="coming_read", value={"year": 2027, "repositories": NAMED},
        valid_at="2026-12-01", **{**common, "dated_by": "observation"},
    )  # fmt: skip
    return made


@pytest.mark.parametrize(
    ("repo", "org", "why"),
    [
        ("sub/Alpha", "umbrella", "2 past projects worked in it"),
        ("ice/anything", "ice", "its pages stand in the same account"),
        ("sub/delta", "umbrella", "3 past projects worked in the same account"),
        ("far/named", "umbrella", "its ideas page names it"),
        ("sub/gamma", "umbrella", "its ideas page names it"),
        ("gitlab.com/icecompiler/main", "ice", "its site has the same name"),
        ("present/engine", "ice", "past projects worked in it under another name"),
        ("kernel/big", None, None),  # one link on an ideas page is often a reference
        ("old/tool", None, None),  # it stopped taking part years ago
    ],
)
def test_the_organisation_behind_a_repository(trackr, repo, org, why):
    found = organisation_of(trackr, repo)
    assert (found and (found.card.id, found.why)) == (org and (org, why))


def test_without_an_archive_or_a_login_nothing_is_guessed(tmp_path, trackr, web):
    assert organisation_of(Trackr(tmp_path / "new", client=web, now=NOW), "sub/alpha") is None
    offline = Client(transport=lambda *a: pytest.fail("asked the network"))
    assert organisation_of(Trackr(trackr.home, client=offline, now=NOW), "present/engine") is None


def test_the_rules_on_the_organisations_pages_are_found_without_naming_them(trackr, web):
    found = policy(trackr, "sub/alpha")
    assert found["organisation"]["id"] == "umbrella"
    [quote] = found["topics"]["proposal"]["quotes"]
    assert (quote["stance"], quote["url"]) == ("banned", IDEAS)
    assert "Organisation: Umbrella (2 past projects worked in it)" in render.policy(found)
    web.asked.clear()
    assert policy(trackr, "sub/alpha")["topics"] == found["topics"]
    assert web.asked == []  # also because the page for 2027, which does not exist yet, is not asked for again


def test_a_page_that_gives_no_answer_is_named_and_keeps_its_rules(trackr, web):
    before = policy(trackr, "sub/alpha")
    assert "Gave no answer" not in render.policy(before)
    web.pages[IDEAS] = 403
    later = Client(transport=web.transport, clock=lambda: CLOCK + 2 * 86_400)
    found = policy(Trackr(trackr.home, client=later, now="2026-12-28T00:00:00Z"), "sub/alpha")
    assert found["topics"]["proposal"]["stance"] == "banned"
    assert found["without_an_answer"] == [IDEAS]
    assert f"rules are those of the last reading: {IDEAS}" in render.policy(found)


def test_a_repository_without_an_organisation_says_so(trackr, web):
    web.pages["https://api.github.com/repos/kernel/big"] = {"homepage": None}
    assert "No GSoC organisation was found" in render.policy(policy(trackr, "kernel/big"))


def test_a_proposal_is_held_against_the_rules_even_if_nobody_read_them_before(trackr, web):
    source = trackr.store.add_source(url="https://g.test", kind="t", observed_at="2026-12-01", body=b"g")
    for name, size, day in (
        ("project_work_start", None, "05-24"),
        ("final_submission_deadline", "medium", "08-23"),
        ("project_completion", "medium", "11-09"),
    ):
        value = {"year": 2027, "name": name, "label": name, "at": f"2027-{day}T18:00:00Z", "size": size}
        trackr.store.add_evidence(
            subject="programme:gsoc", predicate="milestone", value=value, valid_at="2026-12-01",
            observed_at="2026-12-01", source=source, dated_by="observation", method="t", confidence=1.0,
        )  # fmt: skip
    without = proposals.proposal(trackr, "umbrella")
    assert "were not read" in render_strategy.proposal(without)
    found = proposals.proposal(trackr, "umbrella", repo="sub/alpha")
    assert found["organisation_rule"]["stance"] == "banned"
    web.pages.pop("https://api.github.com/repos/sub/alpha")
    with pytest.raises(FetchError, match="no public repository"):
        proposals.proposal(trackr, "umbrella", repo="sub/missing")

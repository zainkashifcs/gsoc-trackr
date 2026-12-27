"""Busy repositories: newcomers are complete, little is read in full, and every answer says how far back it goes."""

from __future__ import annotations

import json
import re
from datetime import timedelta

import pytest

from gsoc_trackr import render, render_strategy
from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.github import pulls_coverage
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.repositories import health, heatmap, present_name, refresh_pulls
from gsoc_trackr.timeutil import FORMAT, parse_utc
from test_github_pulls import FakeGitHub, node, person

NOW = "2026-12-20T00:00:00Z"
LATER = "2027-01-19T00:00:00Z"
FACTS = {
    "nameWithOwner": "o/r", "owner": {"__typename": "Organization"}, "parent": None, "description": "",
    "repositoryTopics": {"nodes": []}, "primaryLanguage": None, "languages": {"edges": []}, "stargazerCount": 5,
    "diskUsage": 1, "createdAt": "2020-01-01T00:00:00Z", "pushedAt": NOW, "isArchived": False, "licenseInfo": None,
    "pullRequests": {"totalCount": 70}, "issues": {"totalCount": 0},
}  # fmt: skip


class Repository(FakeGitHub):
    """Also knows the basic facts, lists without detail, and finds pull requests by number."""

    def __call__(self, method, url, headers, body, timeout):
        sent = json.loads(body)
        if "stargazerCount" in sent["query"]:
            return RawResponse(200, {}, json.dumps({"data": {"r0": FACTS}}).encode())
        if numbers := re.findall(r"p(\d+): pullRequest\(number: (\d+)\)", sent["query"]):
            self.bodies.append(sent)
            known = {n["number"]: n for n in self.nodes}
            found = {f"p{i}": known[int(number)] for i, number in numbers}
            return RawResponse(200, {}, json.dumps({"data": {"repository": found}}).encode())
        return super().__call__(method, url, headers, body, timeout)

    def size_of(self, query):
        return 100 if "first: 100" in query else 50

    def asked(self, what):
        return sum(what in b["query"] for b in self.bodies)

    @property
    def full_pages(self):
        return self.asked("pullRequests(first: 50")

    @property
    def list_pages(self):
        return self.asked("pullRequests(first: 100")


def repository(*periods, until=NOW, newcomer_every=1):
    """``periods`` are ``(days, pull requests a day)``, newest first. Everything is merged after a day."""
    end, moments = parse_utc(until), []
    start = end
    for days, per_day in periods:
        moments += [start - timedelta(days=(i + 1) / per_day) for i in range(days * per_day)]
        start -= timedelta(days=days)
    nodes, first = [], {"regular": 1}
    for number, opened in zip(range(len(moments) + 9, 9, -1), moments, strict=True):
        done = opened + timedelta(days=1)
        merged = done.strftime(FORMAT) if done <= end else None
        author = "regular" if number % newcomer_every else f"p{number}"
        first.setdefault(author, number)
        nodes.append(
            node(number, author, opened.strftime(FORMAT), mergedAt=merged, closedAt=merged,
                 mergedBy=person("boss") if merged else None, updatedAt=merged or opened.strftime(FORMAT))
        )  # fmt: skip
    return Repository(nodes, first, page=50)


@pytest.fixture
def at(tmp_path):
    """Trackr with one data folder, looking at a repository at a moment."""

    def look(github, now=NOW, home="home"):
        client = Client(transport=github, clock=lambda: parse_utc(now).timestamp())
        return Trackr(tmp_path / home, client=client, now=now)

    return look


def test_where_changes_are_put_in_by_hand_nobody_is_said_to_merge(at):
    github = repository((100, 1))
    for place, one in enumerate(github.nodes):
        one["mergedAt"] = one["mergedBy"] = None
        one["authorAssociation"] = "CONTRIBUTOR" if place % 2 else "NONE"
    found = health(at(github), "o/r")
    new = found["newcomers"]
    assert (new["merged"], new["merged_by_hand"], new["closed_unmerged"]) == (50, 50, 50)
    assert found["capacity"]["people_merging"] is None is found["capacity"]["merged"]
    text = render.health(found)
    assert "50 merged (50 of them by hand), 50 closed unmerged" in text
    assert "Changes are put in by hand here" in text
    assert "None" not in text


def test_newcomers_are_complete_although_little_is_read_in_full(at):
    github = repository((230, 12), newcomer_every=12)
    found = health(at(github), "o/r")
    # 208 days at 12 a day: 300 in full, and everything behind the first 50 listed at the same time.
    assert (github.full_pages, github.list_pages) == (6, 25)
    assert found["window"] == ["2026-06-23", "2026-12-20"]
    assert found["newcomers"]["first_pull_requests"] == 180
    assert (found["changes"], found["changes_checked"], found["note"]) == ([], True, None)
    # Who reviews is only known where everything was read: 300 pull requests are 25 days.
    assert found["capacity"]["since"] == "2026-11-25"
    slow = at(github, home="other")
    refresh_pulls(slow, "o/r", since="2026-05-25T00:00:00Z")
    everything = health(slow, "o/r")
    assert everything["newcomers"] | {"bots_left_out": None} == found["newcomers"]
    assert everything["capacity"]["since"] == "2026-09-21"


def test_an_author_unknown_to_search_is_counted_as_not_checked(at):
    github = repository((230, 12), newcomer_every=12)
    old = github.nodes[1000]
    github.nodes[1000] = {**old, "author": None}
    assert health(at(github), "o/r")["newcomers"]["not_checked"] == 1


def test_a_limit_shortens_the_window_and_says_so(at):
    github = repository((230, 40))
    found = health(at(github), "o/r", at_most=1000)
    assert (github.full_pages, github.list_pages) == (6, 10)
    # 1,000 at 40 a day reach back 25 days. The oldest one marks the edge and is not counted.
    assert found["window"] == ["2026-11-25", "2026-12-20"]
    assert found["newcomers"]["first_pull_requests"] == 999
    assert (found["changes"], found["changes_checked"]) == ([], False)
    assert "newest 1000 pull requests" in found["note"]
    text = render.health(found)
    assert found["note"] in text
    assert "No significant change" not in text
    assert f"since {found['capacity']['since']}" in text
    row = {"name": "R", "id": "r", "final_score": 0.5, "chance": 0.9, "basis": None, "archive_url": "",
           "topics": [], "similar_projects": [], "repository": "o/r", "repository_why": [], "other_repositories": [],
           "health": found, "against": [], "problems": []}  # fmt: skip
    data = {
        "profile": "",
        "recommended": [row],
        "also_checked": [],
        "test": [],
        "proposal_rule": None,
        "note": "",
    }
    assert found["note"] in render_strategy.recommend(data)


def test_a_quiet_repository_is_read_in_full(at):
    github = repository((230, 1))
    found = health(at(github), "o/r")
    assert (github.full_pages, github.list_pages) == (5, 2)
    assert (found["window"][0], found["capacity"]["since"]) == ("2026-06-23", "2026-09-21")
    assert found["note"] is None
    assert "No significant change" in render.health(found)


def test_a_short_window_is_kept_while_fresh_and_grows_on_request(at):
    github = repository((230, 12))
    trackr = at(github)
    first = health(trackr, "o/r", at_most=500)
    assert health(trackr, "o/r", at_most=300)["window"] == first["window"]
    assert (github.full_pages, github.list_pages) == (6, 5)
    # The pages read before come from the cache.
    assert health(trackr, "o/r", at_most=1000)["window"][0] == "2026-09-27"
    assert (github.full_pages, github.list_pages) == (6, 10)
    whole = health(trackr, "o/r")
    assert (whole["window"][0], whole["changes_checked"], whole["note"]) == ("2026-06-23", True, None)


def test_a_short_window_is_never_joined_to_an_older_one(at):
    health(at(repository((230, 12))), "o/r", at_most=500)
    trackr = at(repository((260, 12), until=LATER), LATER)
    found = health(trackr, "o/r", at_most=500)
    assert found["window"] == ["2026-12-08", "2027-01-19"]
    # Pull requests from the first reading are still stored, in the state they had then.
    assert found["newcomers"]["first_pull_requests"] == 499
    assert pulls_coverage(trackr.view, "o/r").since > "2026-12-08"


def test_an_update_keeps_the_whole_window(at):
    assert health(at(repository((230, 12), newcomer_every=12)), "o/r")["window"][0] == "2026-06-23"
    github = repository((30, 12), (230, 12), until=LATER, newcomer_every=12)
    found = health(at(github, LATER), "o/r")
    # 372 changed or new pull requests, read in full twice from page to page. Nothing is listed again.
    assert (github.full_pages, github.list_pages) == (16, 0)
    assert (found["window"][0], found["note"]) == ("2026-07-23", None)
    assert found["newcomers"]["first_pull_requests"] == 180
    # Those that were open at the first reading are merged now. The one left was opened on the last day.
    assert found["newcomers"]["still_open"] == 1
    assert found["capacity"]["since"] == "2026-11-25"


def test_a_very_large_update_becomes_a_new_reading(at):
    assert health(at(repository((230, 1))), "o/r")["note"] is None
    github = repository((30, 40), (230, 1), until=LATER)
    found = health(at(github, LATER), "o/r", at_most=1000)
    assert github.list_pages == 10
    assert "newest 1000" in found["note"]
    assert found["window"][0] == "2026-12-25"


def test_one_page_in_full_is_enough_for_newcomers_but_not_for_capacity(at):
    github = repository((230, 12), newcomer_every=12)
    trackr = at(github)
    quick = health(trackr, "o/r", in_full=50)
    assert github.full_pages == 1
    assert quick["capacity"]["since"] == "2026-12-15"
    usual = health(trackr, "o/r")
    # The first page comes from the cache.
    assert github.full_pages == 6
    assert usual["capacity"]["since"] == "2026-11-25"
    assert usual["newcomers"] == quick["newcomers"]
    assert health(trackr, "o/r", in_full=50)["capacity"] == usual["capacity"]
    refresh_pulls(trackr, "o/r", since="2026-06-01T00:00:00Z")
    assert pulls_coverage(trackr.view, "o/r").in_full is None


def test_a_label_never_rests_on_a_short_window_of_everything(at):
    trackr = at(repository((230, 12)))
    refresh_pulls(trackr, "o/r", since="2026-05-01T00:00:00Z", at_most=100)
    assert pulls_coverage(trackr.view, "o/r").looked_through == 100
    assert pulls_coverage(trackr.view, "o/r", "libc") is None


def test_the_heat_map_says_what_was_not_read(at):
    found = heatmap(at(repository((260, 24), newcomer_every=24)), ["o/r"])
    periods = found["rows"][0]["periods"]
    # 2,000 pull requests in full are 83 days, and 5,000 looked through are 208.
    assert [p["newcomers"] for p in periods] == [28] * 6
    assert [p["maintainers"] for p in periods] == [None, None, None, None, 1, 1]
    assert "28/?" in render.heatmap(found)
    assert "question mark" in found["note"]
    assert "question mark" not in heatmap(at(repository((260, 5)), home="quiet"), ["o/r"])["note"]


def test_a_repository_with_a_new_name_is_measured_under_it(at):
    """GitHub answers to the old name with the new one, but its search finds only the new one."""
    trackr = at(repository((230, 1)))
    found = health(trackr, "old/name")
    assert found["repository"] == "o/r"
    assert found["newcomers"]["first_pull_requests"] == 180
    assert present_name(trackr, "old/name") == "o/r"
    assert trackr.view.select("health", "repo:github.com/o/r")
    # The facts are known under both names, so nothing is asked again.
    assert trackr.view.select("repository", "repo:github.com/old/name")[0].value["name"] == "o/r"
    assert present_name(trackr, "never/read") == "never/read"


def test_the_reading_and_its_update_are_part_of_the_evidence(at):
    first = health(at(repository((230, 12), newcomer_every=12)), "o/r")
    trackr = at(repository((30, 12), (230, 12), until=LATER, newcomer_every=12), LATER)
    later, store = health(trackr, "o/r"), trackr.store
    read = [
        [e.id for i in f["evidence"] if (e := store.evidence(i)).predicate == "pulls_read"]
        for f in (first, later)
    ]
    assert (len(read[0]), len(read[1])) == (1, 2)
    assert read[1][0] == read[0][0]

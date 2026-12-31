"""Services for one contributor, over an invented archive and a scripted network."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from contextlib import closing

import pytest

from gsoc_trackr import render, render_strategy
from gsoc_trackr.cli import main
from gsoc_trackr.forecast import models
from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo import facts as facts_module
from gsoc_trackr.repo.names import repo_subject
from gsoc_trackr.services import (
    building,
    engineering,
    evidence,
    matching,
    organisations,
    planning,
    proposals,
    subprojects,
    watching,
)
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.sources.announcement import collect_announcement
from gsoc_trackr.sources.calendar import dates_for
from gsoc_trackr.strategy.proposal import SECTIONS
from synthetic import fill

ORGS = {
    "penguin": ("The Penguin Foundation", ["c++"], "Compiler vectorisation pass", "ice/compiler"),
    "walrus": ("Walrus Society", ["python"], "Photo gallery", "ice/gallery"),
}
PROFILE = json.dumps(
    {"languages": {"c++": 3}, "about": {"interests": "compiler vectorisation", "country": "Atlantis",
                                        "hours_per_week_now": 10, "hours_per_week_summer": 30, "github": "someone"}}
)  # fmt: skip
OWN = {"announced": []}
PUSHED = "2026-12-01T00:00:00Z"


def node(name):
    return {
        "nameWithOwner": name, "owner": {"__typename": "Organization"}, "parent": None, "description": "A thing",
        "repositoryTopics": {"nodes": []}, "primaryLanguage": {"name": "C++"}, "languages": {"edges": []},
        "stargazerCount": 5, "diskUsage": 10, "createdAt": "2020-01-01T00:00:00Z", "pushedAt": PUSHED,
        "isArchived": False, "licenseInfo": None, "pullRequests": {"totalCount": 1}, "issues": {"totalCount": 2},
    }  # fmt: skip


@pytest.fixture
def net():
    """Answers by address. Tests change ``pages``."""
    pages: dict[str, object] = {}

    def transport(method, url, headers, body, timeout):
        if url.endswith("/graphql"):
            asked = json.loads(body)
            variables = asked["variables"]
            if "type: DISCUSSION" in asked["query"]:
                nothing = {"issues": {"nodes": []}, "talks": {"nodes": []}}
                return RawResponse(200, {}, json.dumps({"data": pages.get("titles", nothing)}).encode())
            if "repositoryOwner" in asked["query"]:
                owned = [node(name) for name in pages.get("account", ())]
                page = {"pageInfo": {"hasNextPage": False}, "nodes": owned}
                data = {"repositoryOwner": {"repositories": page}}
                return RawResponse(200, {}, json.dumps({"data": data}).encode())
            if "search(" in asked["query"]:
                return RawResponse(200, {}, json.dumps({"data": pages["search"]}).encode())
            if "issue(number" in asked["query"]:
                data = {"repository": {"issue": pages.get("issue")}}
                return RawResponse(200, {}, json.dumps({"data": data}).encode())
            names = {k[1:]: f"{variables[k]}/{variables[f'n{k[1:]}']}" for k in variables if k[0] == "o"}
            pushed = pages.get("last push", {})
            found = {f"r{k}": node(n) | {"pushedAt": pushed.get(n, PUSHED)} for k, n in names.items()}
            return RawResponse(
                200, {}, json.dumps({"data": {"rateLimit": {"remaining": 4000}, **found}}).encode()
            )
        for part, page in pages.items():
            if part in url:
                text = page if isinstance(page, str) else json.dumps(page)
                return RawResponse(200, {"content-type": "text/html"}, text.encode())
        return RawResponse(404, {}, b"{}")

    client = Client(token="t0ken", transport=transport)  # noqa: S106
    client.pages = pages
    return client


@pytest.fixture
def trackr(tmp_path, monkeypatch, net):
    monkeypatch.setattr(models, "PENALTIES", (3.0,))
    monkeypatch.setattr(models, "HALF_LIVES", (6.0,))
    made = Trackr(tmp_path / "home", client=net, now="2026-12-26")
    store = made.store
    original = store.add_evidence

    def complete(**row):
        if row["predicate"] == "participated":
            org = row["subject"].removeprefix("org:")
            name, tags, *_ = ORGS.get(org, (org, []))
            row["value"] = {"name": name, "archive_key": org, "website": None, "ideas_url": None, "categories": [],
                            "tech_tags": tags, "topic_tags": [], **row["value"]}  # fmt: skip
        return original(**row)

    monkeypatch.setattr(store, "add_evidence", complete)
    source = fill(store, years=range(2009, 2027), pool=30)
    from synthetic import add_year

    for org, (_, tags, title, repo) in ORGS.items():
        for year in range(2016, 2027):
            add_year(store, source, f"org:{org}", year, 8)
            for i in range(2):
                store.add_evidence(
                    subject=f"org:{org}", predicate="project", valid_at=dates_for(year).projects_public,
                    observed_at="2026-12-25", source=source, dated_by="official_archive", method="t", confidence=1.0,
                    value={"year": year, "id": f"{org}{year}{i}", "title": f"{title} {i}", "summary": "",
                           "code_url": f"https://github.com/{repo}/pull/{i}", "tech_tags": tags, "topic_tags": []},
                )  # fmt: skip
    dates = [("org_announce_public", None, "2027-02-18"), ("contributor_proposals_open", None, "2027-03-15"),
             ("proposal_deadline", None, "2027-03-30"), ("project_work_start", None, "2027-05-24")]  # fmt: skip
    for size, end, last in (
        ("small", "07-26", "08-09"),
        ("medium", "08-23", "11-09"),
        ("large", "08-23", "11-08"),
    ):
        dates += [
            ("final_submission_deadline", size, f"2027-{end}"),
            ("project_completion", size, f"2027-{last}"),
        ]
    common = {"valid_at": "2026-12-25", "observed_at": "2026-12-25", "source": source, "dated_by": "observation",
              "method": "t", "confidence": 1.0, "subject": "programme:gsoc"}  # fmt: skip
    for name, size, day in dates:
        value = {"year": 2027, "name": name, "label": name, "at": f"{day}T18:00:00Z", "size": size}
        store.add_evidence(predicate="milestone", value=value, **common)
    stipend = {"year": 2027, "country": "Atlantis", "small": 900, "medium": 1800, "large": 3600}
    store.add_evidence(predicate="stipend", value=stipend, **common)
    yield made
    made.close()


def test_match_and_subprojects_name_their_evidence(trackr):
    found = matching.match_organisations(trackr, profile=PROFILE, limit=3)
    first = found["organisations"][0]
    assert first["id"] == "penguin"
    assert trackr.store.evidence(first["similar_projects"][0][2]).value["title"].startswith("Compiler")
    repos = subprojects.subprojects(trackr, "penguin")
    assert [(r["repo"], r["projects"]) for r in repos["repositories"]] == [("ice/compiler", 22)]
    assert "https://summerofcode.withgoogle.com/archive/2026/organizations/" in render_strategy.subprojects(
        repos
    )
    assert trackr.store.inputs_of(repos["evidence"])
    rows = trackr.store.count("evidence")
    assert subprojects.subprojects(trackr, "penguin") == repos
    assert trackr.store.count("evidence") == rows


def test_a_project_in_the_archive_has_its_own_page(trackr):
    project = trackr.view.select("project", "org:penguin")[0]
    found = evidence.lookup(trackr, project.id)
    year, key = project.value["year"], project.value["id"]
    assert found["page"] == f"https://summerofcode.withgoogle.com/archive/{year}/projects/{key}"
    shown = render.organisation(organisations.organisation(trackr, "penguin"))
    assert f"https://summerofcode.withgoogle.com/archive/2026/projects/{key[:-5]}20260" in shown
    page = "https://summerofcode.withgoogle.com/archive/2026/organizations/penguin"
    assert page in render.themes(organisations.themes(trackr, "penguin"))
    chance = organisations.forecast(trackr)["evidence"]
    assert evidence.lookup(trackr, chance)["page"] is None


def test_plan_moves_when_the_list_is_published(trackr, net):
    planning.target(trackr, "penguin", repo="ice/compiler", profile=PROFILE)
    planning.target(trackr, "walrus", preference=0.5, profile=PROFILE)
    before = planning.plan(trackr, profile=PROFILE)
    assert before["deadline"] == "2027-03-30"
    assert before["hours_left"] == 134
    assert before["targets"][0]["id"] == "penguin"
    assert "penguin" in before["if_not_accepted"]
    assert dict(map(tuple, before["if_not_accepted"]["penguin"])).keys() == {"walrus"}
    net.pages["api/program/2027/organizations"] = [
        {"slug": "walrus", "name": "Walrus Society", "website_url": "https://walrus.test"}
    ]
    assert collect_announcement(net, trackr.store, 2027)["organisations"] == 1
    later = Trackr(trackr.home, client=net, now="2100-01-01")
    after = planning.plan(later, profile=PROFILE, hours=50)
    assert {t["id"]: t["hours"] for t in after["targets"]} == {"walrus": 50, "penguin": 0}
    later.close()


def test_an_empty_list_is_not_an_announcement(trackr, net):
    net.pages["api/program/2027/organizations"] = []
    assert collect_announcement(net, trackr.store, 2027) is None
    assert planning.announced(trackr, "org:penguin") is None


def test_size_and_notes(trackr):
    found = planning.size(trackr, country="atlantis", hours=30)
    assert found["suggested"] == "large"
    assert found["source"] in render_strategy.size(found)
    with pytest.raises(TrackrError, match="no row for 'Atlantida'. Close: Atlantis"):
        planning.size(trackr, country="Atlantida", hours=30)
    assert planning.log_hours(trackr, "penguin", 2.5)["total_hours"] == 2.5
    assert planning.log_hours(trackr, "penguin", 1)["total_hours"] == 3.5
    with pytest.raises(TrackrError, match="more than 0"):
        planning.log_hours(trackr, "penguin", -1)
    # Personal notes never enter the evidence database, which people may share.
    assert not [s for s in trackr.view.subjects("target")]


def test_portfolio_shows_what_waits(trackr, net):
    from gsoc_trackr.services.portfolio import portfolio

    def pull(number, **more):
        base = {"number": number, "title": f"Change {number}", "url": f"https://github.com/ice/compiler/pull/{number}",
                "state": "OPEN", "createdAt": "2026-12-01T00:00:00Z", "mergedAt": None, "additions": 5, "deletions": 1,
                "isDraft": False, "repository": {"nameWithOwner": "ice/Compiler"},
                "reviews": {"nodes": []}, "comments": {"nodes": []}}  # fmt: skip
        return {**base, **more}

    own_words = {"nodes": [{"author": {"login": "Someone"}, "authorAssociation": "MEMBER",
                            "createdAt": "2026-12-02T00:00:00Z"}]}  # fmt: skip
    net.pages["search"] = {"search": {"pageInfo": {"hasNextPage": False}, "nodes": [
        pull(1, state="MERGED", mergedAt="2026-12-03T00:00:00Z"), pull(2, comments=own_words)]}}  # fmt: skip
    planning.target(trackr, "penguin", repo="ice/compiler", profile=PROFILE)
    [row] = portfolio(trackr, profile=PROFILE)["repositories"]
    assert (row["stage"], row["merged"], row["target"]) == ("merged", 1, "penguin")
    assert [(w["number"], w["days"]) for w in row["waiting"]] == [(2, 25.0)]


def test_proposal_questions_and_review(trackr, net, tmp_path):
    asked = proposals.proposal(trackr, "penguin")
    assert {q["section"] for q in asked["questions"]} == set(SECTIONS)
    net.pages["repos/ice/compiler/issues/3"] = {"state": "closed", "closed_at": "2026-12-01T00:00:00Z"}
    draft = tmp_path / "draft.md"
    draft.write_text(
        "# Plan for Walrus Society\nFix https://github.com/ice/compiler/issues/3\n", encoding="utf-8"
    )
    found = proposals.proposal(trackr, "penguin", draft=str(draft))
    texts = " ".join(p["text"] for p in found["problems"])
    assert "closed on 2026-12-01" in texts
    assert "names another organisation, Walrus Society" in texts
    with pytest.raises(TrackrError, match="no file"):
        proposals.proposal(trackr, draft=str(tmp_path / "missing.md"))


def test_page_watch_alerts_once(trackr, net):
    net.pages["ideas.test"] = "<p>Idea one</p>"
    watching.watch(trackr, "page", "https://ideas.test/list")
    watching.watch(trackr, "dates")
    assert watching.check(trackr)["new_alerts"] == 0
    net.pages["ideas.test"] = "<p>Idea one</p><p>Idea two about compilers</p>"
    later = Trackr(trackr.home, client=Client(token="t0ken", transport=net._transport), now="2027-03-20")  # noqa: S106
    found = watching.check(later)
    texts = [a["text"] for a in found["alerts"]]
    assert any("Idea two about compilers" in t for t in texts)
    assert any("proposal_deadline on 2027-03-30" in t for t in texts)
    assert watching.check(later)["new_alerts"] == 0
    watching.alerts(later, done=True)
    assert watching.alerts(later)["alerts"] == []
    watching.watch(later, "dates", remove=True)
    with pytest.raises(TrackrError, match="was not watched"):
        watching.watch(later, "dates", remove=True)
    later.close()


# Code


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    folder = tmp_path / "copy"
    files = {
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\n",
        "engine/run.cpp": "int a;\n" * 700 + "// TODO: handle overflow\n",
        "tests/run_test.cpp": '#include "other.h"\nTEST(A, DISABLED_Overflow) {}\n',
    }
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    run = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*run, "init", "-q"], cwd=folder, check=True)
    for i in range(6):
        with (folder / "engine/run.cpp").open("a") as file:
            file.write(f"int b{i};\n")
        subprocess.run([*run, "add", "."], cwd=folder, check=True)
        subprocess.run([*run, "commit", "-qm", str(i)], cwd=folder, check=True)
    monkeypatch.setattr(engineering, "checkout", lambda repo, where: folder)
    return folder


def test_structure_is_stored_and_the_checkout_removed(trackr, checkout):
    found = engineering.structure(trackr, "ice/compiler", allow_clone=True)
    assert found["prerequisites"]["build_systems"] == [["CMake", "CMakeLists.txt"]]
    assert found["source"].endswith(found["commit"])
    assert not checkout.exists()
    assert "@" not in json.dumps(found)  # author addresses are counted, never kept
    assert engineering.structure(trackr, "ice/compiler")["evidence"] == found["evidence"]
    leads = engineering.gaps(trackr, "ice/compiler")
    assert leads["disabled_tests"][0]["file"] == "tests/run_test.cpp"
    assert leads["busy_and_untested"][0]["path"] == "engine"
    assert leads["notes_in_active_code"][0]["examples"][0][2] == "TODO handle overflow"


def test_a_failed_clone_is_a_message_not_a_crash(trackr, monkeypatch):
    def refuse(repo, where):
        raise engineering.CheckoutError("Less than 4 GB free, so nothing was cloned.")

    monkeypatch.setattr(engineering, "checkout", refuse)
    with pytest.raises(TrackrError, match="ice/compiler was not read: Less than 4 GB"):
        engineering.structure(trackr, "ice/compiler", allow_clone=True)


class FakeBox:
    """Stands in for the sandbox. The real one has its own tests."""

    script: dict = {}

    def __init__(self, **_):
        self.ran = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def shell(self, text, *, stage="build", **_):
        from gsoc_trackr.engineering.sandbox import Outcome

        self.ran.append((stage, text))
        for part, (code, output) in self.script.items():
            if part in text:
                return Outcome((text,), stage, code, 60.0, output, None)
        return Outcome((text,), stage, 0, 60.0, "", None)


def test_build_counts_tests_and_needs_the_bug_twice(trackr, checkout, monkeypatch, tmp_path):
    commit = "a" * 40
    FakeBox.script = {"git clone": (0, f"{commit}\n"), "ctest": (8, "90% tests passed, 1 tests failed out of 10"),
                      "du -sm": (0, "120\n")}  # fmt: skip
    monkeypatch.setattr(building, "Sandbox", FakeBox)
    script = tmp_path / "bug.sh"
    script.write_text("./show-bug")
    found = building.build(trackr, "ice/compiler", issue=4, script=str(script))
    assert found["commit"] == commit
    assert found["tests"] == {"passed": 9, "failed": 1, "skipped": 0}
    assert found["bug"]["reproduced"]
    FakeBox.script |= {"show-bug": (1, "")}
    again = building.build(trackr, "ice/compiler", issue=4, script=str(script))
    assert not again["bug"]["reproduced"]
    assert again["bug"]["verdict"] == "not shown"
    # A script that cannot even start says nothing about the bug.
    FakeBox.script |= {"show-bug": (127, "not found")}
    broken = building.build(trackr, "ice/compiler", issue=4, script=str(script))
    assert broken["bug"]["verdict"] == "script broken"
    with pytest.raises(TrackrError, match="issue number"):
        building.build(trackr, "ice/compiler", script=str(script))


def test_a_failed_fetch_stops_there(trackr, checkout, monkeypatch):
    FakeBox.script = {"git clone": (128, "could not resolve host")}
    monkeypatch.setattr(building, "Sandbox", FakeBox)
    found = building.build(trackr, "ice/compiler")
    assert list(found["steps"]) == ["fetch"]
    assert found["tests"] is None


def test_feasibility_needs_an_open_issue(trackr, tmp_path):
    with pytest.raises(TrackrError, match="has no open issue 1"):
        building.feasibility(trackr, "ice/compiler", 1)
    with pytest.raises(TrackrError, match="GitHub only"):
        building.feasibility(trackr, "gitlab.com/ice/compiler", 1)
    with (
        closing(Trackr(tmp_path / "offline")) as offline,
        pytest.raises(TrackrError, match="Set GITHUB_TOKEN"),
    ):
        offline._token = None
        building.feasibility(offline, "ice/compiler", 1)


def test_cli_reaches_the_new_commands(trackr, capsys):
    home = ["--home", str(trackr.home)]
    assert main([*home, "profile"]) == 0
    assert "profile.toml" in capsys.readouterr().out
    assert main([*home, "match", "--limit", "2"]) == 0
    assert "takes part" in capsys.readouterr().out
    assert main([*home, "size", "--country", "Atlantis", "--hours", "30"]) == 0
    assert "Suggested: large" in capsys.readouterr().out
    assert main([*home, "watch", "dates"]) == 0
    assert main([*home, "proposal", "penguin"]) == 0
    assert "in your own words" in capsys.readouterr().out
    assert main([*home, "target", "penguin", "--preference", "0.9"]) == 0
    assert main([*home, "plan"]) == 0
    assert "2027-03-30" in capsys.readouterr().out


def test_repo_facts_parser_matches_the_fake():
    assert facts_module._facts(node("a/b")).name == "a/b"


def test_a_merge_before_the_first_comment_counts_as_the_answer():
    from gsoc_trackr.services.portfolio import _answered

    late = {"author": {"login": "boss"}, "authorAssociation": "MEMBER", "submittedAt": "2026-12-09T00:00:00Z"}
    pull = {"mergedAt": "2026-12-03T00:00:00Z", "reviews": {"nodes": [late]}, "comments": {"nodes": []}}
    assert _answered(pull, "someone") == "2026-12-03T00:00:00Z"
    assert _answered({**pull, "mergedAt": None}, "someone") == "2026-12-09T00:00:00Z"


def test_portfolio_does_not_guess_about_other_servers(trackr, net):
    from gsoc_trackr.services.portfolio import portfolio

    net.pages["search"] = {"search": {"pageInfo": {"hasNextPage": False}, "nodes": []}}
    planning.target(trackr, "penguin", repo="gitlab.com/ice/compiler", profile=PROFILE)
    [row] = portfolio(trackr, profile=PROFILE)["repositories"]
    assert row["stage"] == "not read"
    assert "gitlab.com" in row["next"]


@pytest.fixture
def measured(monkeypatch):
    """Measurements without a network. ``worse`` lists repositories with a falling merge rate."""
    state = {"worse": set(), "broken": set(), "stance": {}, "merged": {}, "tried": {}}

    def health(trackr, repo, at_most, in_full):
        if repo in state["broken"]:
            raise TrackrError("no answer")
        tried = state["tried"].get(repo, 40)
        rate = {"estimate": state["merged"].get(repo, 0.6)} if tried else None
        change = {"what": "newcomer merge rate fell", "since": "2026-10-01", "worse": True}
        new = {"first_pull_requests": tried, "merged_within_30_days": rate, "answered_within_7_days": rate}
        return {"newcomers": new, "window": ["2026-06-29", "2026-12-26"],
                "changes": [change] if repo in state["worse"] else []}  # fmt: skip

    def policy(trackr, repo, card=None):
        return {"topics": {"code": {"stance": state["stance"].get(repo, "not stated")}}}

    monkeypatch.setattr(matching.repositories, "health", health)
    monkeypatch.setattr(matching.repositories, "policy", policy)
    issue = {"number": 1, "availability": "free", "weak_points": [], "notes": []}
    found = {"issues": [issue], "scanned": 1, "assigned": 0}
    monkeypatch.setattr(matching.repositories, "opportunities", lambda *a, **k: found)
    return state


def test_recommendation_measures_before_it_recommends(trackr, measured):
    best = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=2)["recommended"][0]
    assert (best["id"], best["repository"], best["against"]) == ("penguin", "ice/compiler", [])
    measured["worse"].add("ice/compiler")
    measured["merged"]["ice/compiler"] = 0.1
    worse = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=2)
    row = next(r for r in [*worse["recommended"], *worse["also_checked"]] if r["id"] == "penguin")
    said = " ".join(row.get("against") or row["why_not"])
    assert "10% of newcomers" in said
    assert "newcomer merge rate fell since 2026-10-01" in said


def test_authors_who_could_not_be_checked_are_not_called_absent():
    def said(tried, unknown):
        new = {"first_pull_requests": tried, "merged_within_30_days": None, "not_checked": unknown}
        return matching._against_newcomers({"newcomers": new, "window": ["2026-06-29", "2026-12-26"]})

    assert said(0, 0)[0].startswith("nobody opened a first pull request there since 2026-06-29")
    assert said(0, 8) == [
        "no first pull request was found there since 2026-06-29, but the authors of 8 pull requests could not be"
        " checked, so it is not known how newcomers fare"
    ]
    assert said(0, 1)[0].count("the author of one pull request could not be checked") == 1
    assert said(2, 8) == [
        "only 2 first pull requests since 2026-06-29, and the authors of 8 pull requests could not be checked,"
        " which says little about how newcomers fare"
    ]


def test_a_few_newcomers_prove_little(trackr, measured):
    def result(tried, merged=1.0):
        measured["tried"]["ice/compiler"], measured["merged"]["ice/compiler"] = tried, merged
        [best] = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=1)["recommended"]
        return best["final_score"], best["against"]

    (none, said_none), (one, said_one), (three, said_three) = result(0), result(1), result(3)
    (many, said_many), (bad, said_bad) = result(200), result(200, 0.0)
    assert bad < none < one < three < many
    assert said_none == [
        "nobody opened a first pull request there since 2026-06-29, so it is not known how newcomers fare"
    ]
    assert said_one == [
        "only one first pull request since 2026-06-29, which says little about how newcomers fare"
    ]
    assert said_three[0].startswith("only 3 first pull requests since")
    assert said_many == []
    assert said_bad == ["none of newcomers' first pull requests were merged in 30 days"]


def test_a_repository_in_which_nobody_works_counts_a_fifth(trackr, measured, net):
    net.pages["last push"] = {"ice/compiler": "2023-03-05T00:00:00Z"}
    measured["tried"]["ice/compiler"] = 0
    [best] = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=1)["recommended"]
    assert best["against"][0] == "no change since 2023-03-05"
    awake, _ = matching._final({**best, "repository_alive": 1.0}, matching.profile_of(trackr, PROFILE))
    assert best["final_score"] == pytest.approx(0.2 * awake, abs=0.001)


def test_having_no_free_issue_counts_against_a_candidate(trackr, measured, monkeypatch):
    def none_free(trackr, repo, **options):
        return {"issues": [{"number": 1, "availability": "doubtful"}], "scanned": 40, "assigned": 38}

    monkeypatch.setattr(matching.repositories, "opportunities", none_free)
    found = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=30)
    assert found["recommended"][0]["against"] == [
        "none of the 40 open issues that were read is free, 38 have an assignee"
    ]
    other = next(r for r in found["also_checked"] if r["id"] == "walrus")
    assert "none of the 40" in other["why_not"][0]
    row = {"parts": {}, "chance": 1.0, "issues": {"issues": [], "scanned": 2, "assigned": 0}}
    _, against = matching._final(row, matching.profile_of(trackr, PROFILE))
    assert against == ["none of the 2 open issues that were read is free"]


def test_a_second_run_measures_the_same_organisations(trackr, measured):
    both = json.loads(PROFILE)
    both["languages"] = {"c++": 3, "python": 2}
    both["weights"] = {"languages": 1, "interests": 0, "room": 0, "newcomers": 10, "review": 0}
    both = json.dumps(both)

    def first(found):
        return found[0]["id"]

    assert first(matching.recommend(trackr, profile=both, limit=1, look_at=1)["recommended"]) == "penguin"
    nobody = {
        "first_pull_requests": 500,
        "merged_within_30_days": {"estimate": 0.0},
        "answered_within_7_days": None,
    }
    source = trackr.store.add_source(url="https://ice.test", kind="api", observed_at=trackr.now, body=b"{}")
    trackr.store.add_evidence(
        subject="repo:github.com/ice/compiler", predicate="health", value=nobody, valid_at=trackr.now,
        observed_at=trackr.now, source=source, dated_by="observation", method="t", confidence=1.0,
    )  # fmt: skip
    # What was measured moves it down in the list, but not out of the recommendation that measured it.
    assert first(matching.match_organisations(trackr, profile=both, limit=1)["organisations"]) == "walrus"
    assert first(matching.recommend(trackr, profile=both, limit=1, look_at=1)["recommended"]) == "penguin"


def test_candidates_are_measured_at_the_same_time_and_the_reader_hears_about_it(
    trackr, measured, monkeypatch
):
    meet, said = threading.Barrier(2, timeout=20), []
    health = matching.repositories.health

    def together(trackr, repo, **options):
        meet.wait()
        return health(trackr, repo, **options)

    monkeypatch.setattr(matching.repositories, "health", together)
    trackr.say = said.append
    found = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=30)
    assert found["not_finished"] == []
    count = 1 + len(found["also_checked"])
    assert said[0].startswith(f"measuring {count} organisations")
    assert [s.split(" measured")[0] for s in said[1:]] == [f"{i} of {count}" for i in range(1, count + 1)]


def test_an_answer_comes_in_time_even_if_a_measurement_does_not(trackr, measured, monkeypatch):
    never = threading.Event()
    health = matching.repositories.health

    def slow(trackr, repo, **options):
        if repo == "ice/gallery" or never.is_set():
            never.wait(60)
        return health(trackr, repo, **options)

    monkeypatch.setattr(matching.repositories, "health", slow)
    begun = time.monotonic()
    found = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=30, seconds=5)
    assert time.monotonic() - begun < 30
    assert found["recommended"][0]["id"] == "penguin"
    assert found["not_finished"] == ["Walrus Society"]
    text = render_strategy.recommend({**found, "recommended": []})
    assert "Not finished after 5 seconds: Walrus Society" in text
    assert "Run the same command again" in text
    never.set()


def test_without_any_measurement_the_quick_ranking_is_the_answer(trackr, measured, monkeypatch):
    never = threading.Event()
    monkeypatch.setattr(matching.repositories, "health", lambda *a, **k: never.wait(60))
    found = matching.recommend(trackr, profile=PROFILE, limit=1, look_at=2, seconds=0)
    best = found["recommended"][0]
    assert (best["id"], best["chance"] > 0.5) == ("penguin", True)
    assert "not measured yet" in render_strategy.recommend(found)
    never.set()


def test_a_ban_counts_only_for_people_who_let_ai_write_code(trackr, measured):
    measured["stance"]["ice/compiler"] = "banned"
    about = {**json.loads(PROFILE)["about"], "uses_ai": "writes_code"}
    writes = json.dumps({**json.loads(PROFILE), "about": about})
    helper = matching.recommend(trackr, profile=PROFILE, limit=30, look_at=30)["recommended"]
    author = matching.recommend(trackr, profile=writes, limit=30, look_at=30)["recommended"]
    score = {k: next(r["final_score"] for r in rows if r["id"] == "penguin")
             for k, rows in {"helper": helper, "author": author}.items()}  # fmt: skip
    assert score["author"] == pytest.approx(0.2 * score["helper"], abs=0.002)


def test_one_failing_candidate_does_not_stop_the_others(trackr, measured, monkeypatch):
    original = matching.linked_repositories

    def flaky(trackr, card):
        if card.id == "penguin":
            raise FetchError("server is down")
        return original(trackr, card)

    monkeypatch.setattr(matching, "linked_repositories", flaky)
    rows = matching.recommend(trackr, profile=PROFILE, limit=30, look_at=30)["recommended"]
    failed = next(r for r in rows if r["id"] == "penguin")
    assert any("server is down" in p for p in failed["problems"])
    assert rows.index(failed) > rows.index(next(r for r in rows if r["id"] == "walrus"))


def scripted_health(monkeypatch, state):
    def health(trackr, repo):
        return {"newcomers": {"median_days_to_answer": 3.0}, "changes": state["changes"], "evidence": [1],
                "changes_checked": state.get("checked", True), "note": state.get("note")}  # fmt: skip

    def rules(trackr, repo, pages=(), refresh=False):
        quotes = [{"quote": "No AI.", "evidence": 1}]
        return {"topics": {"code": {"stance": state["stance"], "quotes": quotes},
                           "disclosure": {"stance": "not stated", "quotes": []}}}  # fmt: skip

    monkeypatch.setattr(planning.repositories, "health", health)
    monkeypatch.setattr(planning.repositories, "policy", rules)


FELL = {"what": "newcomers merged fell", "worse": True, "since": "2026-11-01", "seen": 1, "expected": 9.0}


def test_advice_counts_your_own_waiting_pull_request(trackr, net, monkeypatch):
    waiting = {"number": 2, "title": "t", "url": "u", "state": "OPEN", "createdAt": "2026-12-01T00:00:00Z",
               "mergedAt": None, "additions": 5, "deletions": 1, "isDraft": False,
               "repository": {"nameWithOwner": "ice/Compiler"}, "reviews": {"nodes": []}, "comments": {"nodes": []}}  # fmt: skip
    net.pages["search"] = {"search": {"pageInfo": {"hasNextPage": False}, "nodes": [waiting]}}
    scripted_health(monkeypatch, {"changes": [], "stance": "not stated"})
    planning.target(trackr, "penguin", repo="ice/compiler", profile=PROFILE)
    [row] = planning.advice(trackr, profile=PROFILE)["targets"]
    assert row["advice"] == "hedge"
    assert "waited 25 days" in row["reasons"][0]["text"]
    net.pages["search"]["search"]["nodes"] = []
    tomorrow = Trackr(
        trackr.home, client=net, now="2026-12-27"
    )  # a new day asks again instead of using the cache
    [row] = planning.advice(tomorrow, profile=PROFILE)["targets"]
    assert row["advice"] == "keep"
    tomorrow.close()


def test_repository_watch_alerts_on_new_changes_and_new_rules(trackr, monkeypatch):
    state = {"changes": [], "stance": "not stated"}
    scripted_health(monkeypatch, state)
    watching.watch(trackr, "repo", "ice/compiler")
    assert watching.check(trackr)["new_alerts"] == 0
    state |= {"changes": [FELL], "stance": "banned"}
    texts = [a["text"] for a in watching.check(trackr)["alerts"]]
    assert any("newcomers merged fell since 2026-11-01: 1 seen, 9.0 expected" in t for t in texts)
    assert any('code changed from not stated to banned: "No AI."' in t for t in texts)
    assert watching.check(trackr)["new_alerts"] == 0


def test_repository_watch_says_once_that_changes_cannot_be_seen(trackr, monkeypatch):
    scripted_health(
        monkeypatch, {"changes": [], "stance": "not stated", "checked": False, "note": "Too many."}
    )
    watching.watch(trackr, "repo", "ice/compiler")
    [alert] = watching.check(trackr)["alerts"]
    assert "changes are not watched here. Too many." in alert["text"]
    assert watching.check(trackr)["new_alerts"] == 0


def test_issue_watch_alerts_on_new_free_issues_only(trackr, monkeypatch):
    def issue(number, score=9.0, state="free"):
        return {"number": number, "title": f"Issue {number}", "url": "u", "score": score, "availability": state,
                "evidence": 1}  # fmt: skip

    shown = [issue(1)]
    monkeypatch.setattr(watching.repositories, "opportunities", lambda *a, **k: {"issues": shown})
    watching.watch(trackr, "issues", "ice/compiler", interests="compilers")
    assert watching.check(trackr)["new_alerts"] == 0
    shown += [issue(2), issue(3, score=0.1), issue(4, state="claimed")]
    texts = [a["text"] for a in watching.check(trackr)["alerts"]]
    assert [t for t in texts if "Issue 2" in t]
    assert not [t for t in texts if "Issue 3" in t or "Issue 4" in t]


def test_organisation_watch_alerts_when_the_list_is_out(trackr, net):
    watching.watch(trackr, "org", "penguin")
    watching.watch(trackr, "org", "walrus")
    assert watching.check(trackr)["new_alerts"] == 0
    net.pages["api/program/2027/organizations"] = [
        {"slug": "walrus", "name": "Walrus Society", "website_url": "https://walrus.test"}
    ]
    later = Trackr(trackr.home, client=Client(token="t0ken", transport=net._transport), now="2100-01-01")  # noqa: S106
    said = {a["subject"]: a["text"] for a in watching.check(later)["alerts"]}
    assert said == {"penguin": "is NOT on the published list", "walrus": "is on the published list"}
    later.close()


def test_a_pathway_quotes_the_limits_on_ai_where_they_apply(trackr, monkeypatch):
    def rule(stance, *quotes):
        said = [{"stance": s, "quote": q, "url": "https://ice.test/ai", "evidence": 1} for s, q in quotes]
        return {"stance": stance, "quotes": said}

    topics = {
        "code": rule("restricted", ("banned", "No AI in the core."), ("restricted", "Understand it first.")),
        "pull_request_text": rule("banned", ("banned", "Your own words, please.")),
        "proposal": rule("banned", ("banned", "No generated proposals.")),
        "newcomer_issues": rule("allowed", ("allowed", "Use what you like.")),
        "disclosure": rule("required", ("required", f"Name the model{' and more' * 60}.")),
    }
    monkeypatch.setattr(planning.repositories, "policy", lambda *a, **k: {"topics": topics})
    _, first, _, proposal = planning.path(trackr, "gitlab.com/ice/compiler", profile=PROFILE)["stages"]
    assert [i for i in first["items"] if i.startswith("Rule")] == [
        'Rule, code: restricted: "Understand it first." https://ice.test/ai',
        'Rule, pull request text: banned: "Your own words, please." https://ice.test/ai',
        f'Rule, disclosure: required: "Name the model{" and more" * 42} and …" https://ice.test/ai',
    ]
    assert 'Rule, proposal: banned: "No generated proposals." https://ice.test/ai' in proposal["items"]


def test_a_structure_from_an_earlier_reader_is_not_used(trackr, monkeypatch):
    scripted_health(monkeypatch, {"changes": [], "stance": "not stated"})
    value = {"prerequisites": {"build": [["make", "ci.yml:3"]]}}

    def store(method):
        at = trackr.now
        with trackr.store.transaction():
            source = trackr.store.add_source(
                url="https://ice.test", kind="git_commit", observed_at=at, body=b"{}"
            )
            trackr.store.add_evidence(
                subject=repo_subject("gitlab.com/ice/compiler"), predicate="structure", value=value, valid_at=at,
                observed_at=at, source=source, dated_by="observation", method=method, confidence=1.0,
            )  # fmt: skip
        found = planning.path(trackr, "gitlab.com/ice/compiler", profile=PROFILE)
        return found["stages"][0]["items"], found["not_read_yet"]

    items, missing = store("structure/1")
    assert "Build: make (ci.yml:3)" not in items
    assert "structure" in missing
    items, missing = store(engineering.METHOD)
    assert "Build: make (ci.yml:3)" in items
    assert "structure" not in missing


def test_a_pathway_for_a_gitlab_project_leaves_issues_out(trackr, monkeypatch):
    scripted_health(monkeypatch, {"changes": [], "stance": "not stated"})
    found = planning.path(trackr, "gitlab.com/ice/compiler", profile=PROFILE)
    assert found["stages"]
    assert "issues" in found["not_read_yet"]
    with pytest.raises(TrackrError, match=r"gsoc-trackr talk https://gitlab\.com/ice/compiler"):
        planning.repositories.opportunities(trackr, "gitlab.com/ice/compiler")

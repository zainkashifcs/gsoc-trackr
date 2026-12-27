"""What past projects say about an organisation's repositories. All names are invented."""

from __future__ import annotations

import pytest

from gsoc_trackr.services.choosing import _options, names_it, on_a_gitlab, title_uses
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.strategy.matching import PastProject
from test_choosing import facts

# In how many organisations' titles a word occurs.
USES = {
    "snowlog": 1,
    "glacierdb": 1,
    "polar": 1,
    "listenice": 1,
    "portal": 9,
    "linux": 30,
    "snow": 1,
    "ice": 1,
}


def past(title, link=None, year=2026):
    return PastProject(f"{title} {year}", year, title, "", (), 1, link)


@pytest.mark.parametrize(
    ("title", "repo", "clear"),
    [
        ("Historic data for snowlog", "ice/snowlog", 2),
        ("Snow Log: a new reader", "ice/snow-log", 2),
        ("Faster queries in GlacierDB", "ice/polar-glacierdb", 1),
        ("ListenIce: weekly mails", "ice/listenice-server", 1),
        # "polar" is the name of the whole project here, and "glacierdb" that of this part.
        ("Polar: an overview page", "ice/polar-glacierdb", 0),
        ("A portal for students", "ice/ice-web-portal", 0),
        ("A driver for Linux", "ice/linux", 0),
        ("Snow in Go", "ice/snow-go-samples", 0),
        ("A faster start of Glacier", "glacier/theme-glacier", 0),
    ],
)
def test_how_clearly_a_title_names_a_repository(title, repo, clear):
    assert names_it(title, repo, {**USES, "glacier": 1}) == clear


def test_words_are_counted_once_for_each_organisation(tmp_path):
    trackr = Trackr(tmp_path, now="2026-12-27T00:00:00Z")
    source = trackr.store.add_source(url="https://g.test", kind="t", observed_at="2026-12-01", body=b"g")
    for org, title in (("ice", "GlacierDB reader"), ("ice", "GlacierDB again"), ("fire", "A faster reader")):
        trackr.store.add_evidence(
            subject=f"org:{org}", predicate="project", value={"title": title}, valid_at="2026-01-01",
            observed_at="2026-12-01", source=source, dated_by="official_archive", method="t/1", confidence=1.0,
        )  # fmt: skip
    found = title_uses(trackr)
    assert (found["glacierdb"], found["reader"], found["faster"]) == (1, 2, 1)


def test_projects_that_end_in_a_blog_count_by_their_title_and_none_counts_twice():
    linked = {
        "repositories": [
            {"repo": "ice/snowlog", "projects": 1, "latest": 2023, "examples": [["Snowlog reader", 2023, 7]]}
        ]
    }
    projects = [
        past("Snowlog reader", "https://github.com/student/snowlog/pull/3", 2023),
        past("Snowlog: storage", "https://gist.github.com/student/abc", 2025),
        past("Snowlog: alerts", "https://blog.example/final", 2026),
        past("Another tool", "https://blog.example/other", 2026),
    ]
    both = [facts("ice/snowlog"), facts("ice/other")]
    log, other = _options(both, linked, {"ice/other": 2}, projects, projects[2:3], USES)
    assert (log.used, log.latest, log.similar) == (3, 2026, True)
    assert log.titles == ("Snowlog reader", "Snowlog: storage", "Snowlog: alerts")
    assert (other.used, other.latest, other.named, other.similar) == (0, 0, 2, False)


def test_a_title_counts_for_the_repository_it_names_most_clearly():
    some = [facts("ice/listenice-server", stars=900), facts("ice/listenice-android", stars=20)]
    projects = [past("ListenIce: weekly mails"), past("A dark theme for ListenIce Android")]
    server, android = _options(some, {"repositories": []}, {}, projects, (), USES)
    assert (server.titles, android.titles) == (
        ("ListenIce: weekly mails",),
        ("A dark theme for ListenIce Android",),
    )


GITLAB = "https://code.videolan.org"


def test_work_on_a_gitlab_server_is_found_from_the_links_of_past_projects():
    projects = [
        past("One", f"{GITLAB}/ice/player/-/merge_requests/4"),
        past("Two", f"{GITLAB}/ice/player/-/merge_requests/9"),
        past("Three", f"{GITLAB}/student/player/-/tree/work"),
        past("Four", f"{GITLAB}/student/gsoc-2026-report"),
        past("Five", f"{GITLAB}/-/snippets/12"),
        past("Six", "https://github.com/student/final-report"),
    ]
    found = on_a_gitlab(projects, {"repositories": []})
    assert (found.server, found.repo, found.links, found.worked_on) == (
        "code.videolan.org", "code.videolan.org/ice/player", 3, 3,
    )  # fmt: skip
    [only_reports] = [on_a_gitlab(projects[3:5], {"repositories": []})]
    assert (only_reports.server, only_reports.repo) == ("code.videolan.org", None)


def test_an_organisation_that_moved_is_looked_for_at_its_new_place():
    linked = {"repositories": [{"repo": "ice/engine"}]}
    old = [past(str(n), f"https://gitlab.com/ice/engine-{n}", 2022) for n in range(5)]
    new = past("New", "https://github.com/student/engine/pull/1")
    assert on_a_gitlab(old, linked).server == "gitlab.com"
    assert on_a_gitlab([*old, new], linked) is None


def test_work_spread_over_a_server_names_no_repository():
    links = [f"https://gitlab.gnome.org/ICE/{name}/-/merge_requests/1" for name in ("a", "b", "c", "d")]
    found = on_a_gitlab([past(link, link) for link in links], {"repositories": []})
    assert (found.server, found.repo, found.links) == ("gitlab.gnome.org", None, 4)


def test_an_organisation_on_github_with_one_link_elsewhere_stays_on_github():
    linked = {"repositories": [{"repo": "ice/engine"}]}
    projects = [
        past("One", "https://github.com/student/engine/pull/1"),
        past("Two", "https://gitlab.com/student/engine-tests"),
    ]
    assert on_a_gitlab(projects, linked) is None
    assert on_a_gitlab([], linked) is None
    # Links from long ago do not count.
    assert on_a_gitlab([past("Old", "https://gitlab.com/ice/engine", 2015)], {"repositories": []}) is None

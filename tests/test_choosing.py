"""Which repository of an organisation fits one person. All names are invented."""

from __future__ import annotations

import pytest

from gsoc_trackr.repo.facts import RepoFacts
from gsoc_trackr.repo.names import is_paperwork
from gsoc_trackr.strategy.choosing import Option, choose
from gsoc_trackr.strategy.profile import Profile

NOW = "2026-12-27T00:00:00Z"
WHO = Profile(languages={"python": 1}, interests="education, web")


def facts(name, language="Python", description="", **more):
    given = {
        "owner_kind": "Organization", "parent": None, "topics": (), "stars": 10, "disk_kb": 1,
        "languages": {language: 100} if language else {}, "created_at": "2020-01-01T00:00:00Z",
        "pushed_at": "2026-12-20T00:00:00Z", "archived": False, "licence": None, "open_pulls": 3, "open_issues": 9,
    } | more  # fmt: skip
    return RepoFacts(name=name, description=description, language=language, **given)


def option(
    name, language="Python", description="", *, used=0, named=0, titles=(), similar=False, latest=2026, **more
):
    return Option(facts(name, language, description, **more), used, latest, named, tuple(titles), similar)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("ice/gsoc", True), ("ice/GSoC2027", True), ("ice/google-summer-of-code", True), ("ice/mentoring", True),
        ("ice/.github", True), ("ice/ice.github.io", True), ("ice/community", True), ("ice/compiler", False),
        ("ice/summer-of-ice", True),
        ("ice/social", False), ("ice/mentor-matching-app", False), ("ice/summer-school", False),
    ],
)  # fmt: skip
def test_repositories_that_only_organise_the_programme(name, expected):
    assert is_paperwork(name) is expected


def test_a_language_the_person_knows_beats_a_popular_repository():
    best, *_ = choose(
        [option("ice/engine", "Rust", stars=9000, used=2), option("ice/lessons", used=1)], WHO, NOW
    )
    assert best.repo == "ice/lessons"
    assert best.reasons == ("1 past project worked on it", "mostly Python, which you know")
    assert best.against == ()


def test_the_main_language_counts_more_than_a_few_scripts():
    mixed = option("ice/engine", "Rust", used=3, named=3, languages={"Rust": 80, "Python": 20})
    best, second = choose([mixed, option("ice/lessons", used=1, named=1)], WHO, NOW)
    assert (best.repo, best.language) == ("ice/lessons", 1.0)
    assert (second.language, second.against) == (0.4, ("mostly Rust, which your profile does not list",))
    assert "partly in a language you know" in second.reasons


def test_the_stronger_language_wins_for_somebody_with_two():
    who = Profile(languages={"c++": 3, "python": 1})
    best, second = choose([option("ice/scripts", used=1), option("ice/engine", "C++", used=1)], who, NOW)
    assert (best.repo, second.language) == ("ice/engine", pytest.approx(1 / 3, abs=0.01))


def test_a_foreign_language_is_named_if_nothing_else_is_there():
    [only] = choose([option("ice/engine", "Rust", used=2)], WHO, NOW)
    assert only.against == ("mostly Rust, which your profile does not list",)


def test_the_ideas_page_and_the_interests_count():
    many = [
        option("ice/tools", used=1),
        option("ice/school", description="Education on the web", named=6, titles=["Lessons for education"]),
    ]
    best, other = choose(many, WHO, NOW)
    assert best.repo == "ice/school"
    assert "linked 6 times on its ideas page" in best.reasons
    assert "close to your interests" in best.reasons
    assert other.worth < best.worth


def test_work_of_recent_years_counts_more_than_old_work():
    best, other = choose(
        [option("ice/a", used=2, latest=2014), option("ice/b", used=2, latest=2026)], WHO, NOW
    )
    assert best.repo == "ice/b"
    assert other.reasons[0] == "2 past projects worked on it, the last in 2014"


def test_present_ideas_count_more_than_one_old_project_near_the_interests():
    old = option("ice/a", used=1, latest=2016, description="education web")
    best, other = choose([old, option("ice/b", used=0, named=11)], WHO, NOW)
    assert (best.repo, other.repo) == ("ice/b", "ice/a")


def test_a_similar_project_points_to_its_repository():
    best, _ = choose([option("ice/a", used=3), option("ice/b", used=3, similar=True)], WHO, NOW)
    assert best.repo == "ice/b"
    assert "a past project like your interests worked on it" in best.reasons


def test_archived_paper_and_sleeping_repositories():
    found = choose(
        [
            option("ice/old", used=9, archived=True),
            option("ice/gsoc", named=20),
            option("ice/website", named=5),
            option("ice/asleep", used=9, pushed_at="2021-01-01T00:00:00Z"),
            option("ice/awake", used=2),
            option("ice/quiet", used=1, pushed_at="2026-08-01T00:00:00Z"),
        ],
        WHO,
        NOW,
    )
    assert [(c.repo, c.alive) for c in found] == [("ice/awake", 1), ("ice/quiet", 0.6), ("ice/asleep", 0.2)]
    assert [c.against for c in found] == [
        (),
        ("no change since 2026-08-01",),
        ("no change since 2021-01-01",),
    ]
    # A website that past projects worked on is real work.
    assert [c.repo for c in choose([option("ice/website", used=3)], WHO, NOW)] == ["ice/website"]


def test_someone_elses_library_needs_more_than_one_link():
    found = choose([option("other/lib", named=1), option("ice/a", named=1)], WHO, NOW, account="ice")
    assert [c.repo for c in found] == ["ice/a"]


def test_exercises_of_applicants_are_no_place_to_work():
    exercise = option("someone/ice-test", named=4, owner_kind="User", stars=0)
    tool = option("maintainer/ice-tool", named=4, owner_kind="User", stars=30)
    found = choose([exercise, tool, option("ice/a", named=1)], WHO, NOW, account="ice")
    assert {c.repo for c in found} == {"maintainer/ice-tool", "ice/a"}


def test_many_signs_of_wanted_work_beat_one_link_to_something_near_the_interests():
    near = option("other/school", named=1, description="education web")
    best, other = choose([near, option("ice/engine", used=4)], WHO, NOW)
    assert (best.repo, other.repo) == ("ice/engine", "other/school")


def test_the_interests_decide_between_two_that_are_both_wanted():
    school = option("ice/school", used=3, description="education web")
    best, _ = choose([option("ice/engine", used=10), school], WHO, NOW)
    assert best.repo == "ice/school"


def test_an_account_without_code_does_not_count_against_the_others():
    linked = [option("other/plots", named=11), option("ice/gsoc", named=20)]
    [umbrella] = choose(linked, WHO, NOW, account="ice")
    plots, _ = choose([*linked, option("ice/small", named=1)], WHO, NOW, account="ice")
    assert umbrella.worth > plots.worth


def test_a_linked_library_of_somebody_else_counts_less_than_own_work():
    library = option("other/web-library", named=2, description="education web")
    found = choose([library, option("ice/a", named=2, used=1)], WHO, NOW, account="ice")
    assert [c.repo for c in found] == ["ice/a", "other/web-library"]


def test_languages_are_named_as_people_name_them():
    who = Profile(languages={"c++": 2, "python": 1})
    mixed = option("ice/compiler", "LLVM", languages={"LLVM": 60, "C++": 40})
    [compiler] = choose([mixed], who, NOW, account="ice")
    [notes] = choose([option("ice/models", "Jupyter Notebook")], who, NOW, account="ice")
    assert compiler.reasons == ("mostly C++, which you know",)
    assert notes.reasons == ("mostly Python, which you know",)


def test_a_copy_that_takes_no_pull_requests_says_so():
    copy = option("ice/player", used=9, takes_pulls=False, description="Copy of https://git.ice.test/player.")
    best, other = choose([copy, option("ice/tools", used=1)], WHO, NOW)
    assert (best.repo, other.repo) == ("ice/tools", "ice/player")
    assert other.against == (
        "it takes no pull requests on GitHub, so read in its guide where changes go."
        ' It says: "Copy of https://git.ice.test/player."',
    )


def test_without_languages_in_the_profile_none_is_held_against_a_repository():
    [only] = choose([option("ice/engine", "Rust", used=2)], Profile(interests="web"), NOW)
    assert only.against == ()

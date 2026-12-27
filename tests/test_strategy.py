"""Matching, time, switching, project size, pathways and proposal checks on invented people and organisations."""

from __future__ import annotations

import itertools
import json
from datetime import date

import pytest

from gsoc_trackr.repo.signals import Signal
from gsoc_trackr.services.repositories import changes
from gsoc_trackr.strategy import workload
from gsoc_trackr.strategy.allocation import (
    ASSUMPTIONS,
    STEP_HOURS,
    Target,
    allocate,
    stable_share,
    under_each_assumption,
)
from gsoc_trackr.strategy.matching import Candidate, PastProject, match
from gsoc_trackr.strategy.pathway import pathway
from gsoc_trackr.strategy.profile import TEMPLATE, Profile, ProfileError, languages_of, load_profile
from gsoc_trackr.strategy.proposal import Facts, outline, review
from gsoc_trackr.strategy.switching import advise


def past(i, title, tags, year=2026):
    return PastProject(f"p{i}", year, title, "", tuple(tags), i)


def org(name, chance, projects, last=5, about="", **measured):
    return Candidate(name, chance, (), about, tuple(projects), last, **measured)


# Profile


def test_profile_template_is_valid(tmp_path):
    path = tmp_path / "profile.toml"
    path.write_text(TEMPLATE, encoding="utf-8")
    who = load_profile(path)
    assert who.languages == {"python": 2, "c++": 1}
    assert "compilers" in who.interests


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"languages": {"python": 9}}, "1, 2 or 3"),
        ({"languages": 5}, "languages"),
        ({"about": {"hours_per_week_now": 200}}, "from 0 to 80"),
        ({"about": {"project_size": "huge"}}, "one of"),
        ({"experience": "wizard"}, "one of"),
        ({"about": 3}, "about"),
    ],
)
def test_wrong_values_in_a_profile_are_named(change, message):
    with pytest.raises(ProfileError, match=message):
        load_profile(json.dumps(change))


def test_entries_without_a_use_are_listed_and_the_rest_is_read():
    given = {
        "languages": {"python": 2, "klingon": 2},
        "about": {"intrests": "x", "country": "Peru"},
        "weights": {"luck": 1},
        "timezone": "UTC-5",
    }
    who = load_profile(json.dumps(given))
    assert (who.languages, who.country) == ({"python": 2}, "Peru")
    assert who.not_used == ("intrests", "klingon", "luck", "timezone")
    assert "Not used: intrests, klingon, luck, timezone" in who.read_back


def test_a_profile_may_be_flat_and_say_things_in_other_words():
    given = {
        "languages": ["C++", "Python"],
        "interests": ["compilers", "numerics"],
        "experience": "Advanced",
        "hours_per_week": 12,
        "project_size_hours": 350,
    }
    who = load_profile(json.dumps(given))
    assert who.languages == {"c++": 3, "python": 3}
    assert who.interests == "compilers, numerics"
    assert (who.hours_per_week_now, who.hours_per_week_summer) == (12, 12)
    assert (who.project_size, who.experience, who.not_used) == ("large", "advanced", ())
    levels = load_profile('{"languages": {"rust": "learning", "go": "comfortable"}}')
    assert levels.languages == {"rust": 1, "go": 2}
    assert load_profile('{"about": {"project_size": "175 hours"}}').project_size == "medium"


def test_a_size_that_contradicts_itself_is_listed():
    who = load_profile('{"about": {"project_size": "medium", "project_hours": 350}}')
    assert (who.project_size, who.not_used) == ("medium", ("project_hours",))


@pytest.mark.parametrize(
    ("languages", "meant"), [({"python": 1}, "beginner"), ({"python": 2}, "intermediate"), ({}, "beginner")]
)
def test_experience_follows_from_the_languages_if_it_is_not_given(languages, meant):
    assert load_profile(json.dumps({"languages": languages})).experience == meant


def test_a_profile_file_may_be_json(tmp_path):
    path = tmp_path / "me.json"
    path.write_text('{"languages": {"python": 1}}', encoding="utf-8")
    assert load_profile(path).languages == {"python": 1}
    assert load_profile(str(path)).experience == "beginner"
    path.write_text('{"languages": ', encoding="utf-8")
    with pytest.raises(ProfileError, match="cannot be read"):
        load_profile(path)


def test_frameworks_count_for_their_language():
    assert languages_of(["Django", "Node.js", "C/C++", "blockchain"]) == {"python", "javascript", "c", "c++"}


# Matching


def test_match_prefers_shared_language_and_topic():
    who = Profile(languages={"c++": 3}, interests="compiler vectorisation")
    good = org("org:good", 0.9, [past(1, "Compiler vectorisation pass", ["c++"])])
    wrong_language = org("org:lang", 0.9, [past(2, "Compiler vectorisation pass", ["haskell"])])
    wrong_topic = org("org:topic", 0.9, [past(3, "Photo gallery", ["c++"])])
    unlikely = org("org:rare", 0.3, [past(4, "Compiler vectorisation pass", ["c++"])])
    found = match([wrong_topic, unlikely, wrong_language, good], who)
    assert found[0].org == "org:good"
    assert found[0].shared_languages == ("c++",)
    assert found[0].similar[0].evidence == 1
    assert {m.org: m.parts["interests"] for m in found}["org:topic"] == 0.0


def test_the_topics_an_organisation_names_itself_count_like_one_more_project():
    who = Profile(languages={"python": 2}, interests="geospatial maps")
    plain = [past(1, "Faster joins", ["python"])]
    named = org("org:atlas", 0.5, plain, about="Atlas, mapping and geospatial data")
    first, second = match([org("org:other", 0.9, plain), named], who)
    assert (first.org, first.parts["interests"], first.similar) == ("org:atlas", 1.0, ())
    assert second.parts["interests"] == 0.0
    worked_on = [past(i, "Geospatial maps", ["python"]) for i in (2, 3, 4)]
    assert match([named, org("org:done", 0.5, worked_on)], who)[0].org == "org:done"


def test_unmeasured_parts_are_unknown_and_do_not_count_as_zero():
    who = Profile(languages={"python": 3})
    unknown, slow = match([org("org:a", 0.5, [past(1, "x", ["python"])]),
                           org("org:b", 0.5, [past(2, "x", ["python"])], newcomers=0.05)], who)  # fmt: skip
    assert (unknown.org, slow.org) == ("org:a", "org:b")
    assert unknown.parts["newcomers"] is None
    assert unknown.parts["interests"] is None  # the profile names none


# Time


def brute(targets, hours, curve, limit):
    """Every split on the same grid, straight from the definition."""
    slots, best = int(hours // STEP_HOURS), 0.0
    for split in itertools.product(range(slots + 1), repeat=len(targets)):
        if sum(split) > slots or sum(s > 0 for s in split) > limit:
            continue
        value, left = 0.0, 1.0
        for t, s in sorted(zip(targets, split, strict=True), key=lambda x: -x[0].preference):
            p = t.chance * curve.after(s * STEP_HOURS, t)
            value += left * p * t.preference
            left *= 1 - p
        best = max(best, value)
    return best


def test_allocation_is_the_true_optimum():
    targets = [Target("a", 0.95, 0.8, 1.0), Target("b", 0.7, 0.9, 0.8, crowding=4), Target("c", 0.9, 0.4, 0.6),
               Target("d", 0.5, 0.5, 0.5)]  # fmt: skip
    for curve, limit in itertools.product(ASSUMPTIONS.values(), (1, 2, 3)):
        plan = allocate(targets, 45, curve, proposals=limit)
        assert plan.value == pytest.approx(brute(targets, 45, curve, limit))
        assert sum(h for _, h in plan.hours) <= 45
        assert sum(h > 0 for _, h in plan.hours) <= limit


def test_an_organisation_that_cannot_take_part_gets_no_time():
    plan = allocate([Target("gone", 0.0, 1.0), Target("there", 1.0, 0.5)], 40)
    assert dict(plan.hours) == {"there": 40, "gone": 0}


def test_share_range_covers_the_standard_answer():
    targets = [Target("a", 0.95, 0.8, 1.0), Target("b", 0.9, 0.7, 0.7)]
    plans = under_each_assumption(targets, 100)
    low, high = stable_share(plans, "a")
    assert low <= dict(plans["standard"].hours)["a"] / 100 <= high
    assert high <= 1


# Switching


def test_advice_levels():
    before = {"chance": 0.9, "ai_code": "allowed", "score": 0.5}
    assert advise("x", before, before).level == "keep"
    assert advise("x", before, {**before, "chance": 0.6}).level == "hedge"
    assert advise("x", before, {**before, "announced": False}).level == "switch"
    # Once the list is out, the old forecast no longer matters.
    assert advise("x", before, {**before, "announced": True, "chance": 0.1}).level == "keep"
    banned = {**before, "ai_code": "banned"}
    assert advise("x", before, banned, uses_ai="none").level == "hedge"
    assert advise("x", before, banned, uses_ai="writes_code").level == "switch"
    # Rows as the detector really makes them, not as this test imagines them.
    [down, up] = changes(
        Signal("merged", way, "2026-11-29T00:00:00Z", "2026-11-01T00:00:00Z", 0, 6.2, 0.001, 9, 30, 12, ())
        for way in ("fell", "rose")
    )
    assert advise("x", before, {**before, "changes": [down]}).level == "hedge"
    assert advise("x", before, {**before, "changes": [up]}).level == "keep"
    many = {**before, "changes": [down], "waiting_days": 30, "usual_days": 5, "chance": 0.5}
    assert advise("x", before, many).level == "switch"
    assert advise("x", before, before, others=[("y", 0.7)]).reasons[0].text.startswith("y now scores")


# Project size

DATES = [
    {"name": "project_work_start", "size": None, "at": "2027-05-24T18:00:00Z"},
    {"name": "final_submission_deadline", "size": "small", "at": "2027-07-26T18:00:00Z"},
    {"name": "project_completion", "size": "small", "at": "2027-08-09T18:00:00Z"},
    {"name": "final_submission_deadline", "size": "medium", "at": "2027-08-23T18:00:00Z"},
    {"name": "project_completion", "size": "medium", "at": "2027-11-09T18:00:00Z"},
    {"name": "final_submission_deadline", "size": "large", "at": "2027-08-23T18:00:00Z"},
    {"name": "project_completion", "size": "large", "at": "2027-11-08T18:00:00Z"},
]
STIPEND = {"small": 900, "medium": 1800, "large": 3600}


def test_size_follows_the_hours():
    windows = workload.windows(DATES)
    full = workload.options(STIPEND, windows, hours_per_week=35)
    assert [o.verdict for o in full] == ["fits", "fits", "fits"]
    assert workload.best(full).size == "large"
    assert workload.best(full, "medium").size == "medium"
    part = workload.options(STIPEND, windows, hours_per_week=20)
    assert [o.verdict for o in part] == ["fits", "fits", "needs an extension"]
    late = workload.options(STIPEND, windows, hours_per_week=20, available_from=date(2027, 7, 20))
    assert [o.verdict for o in late] == ["does not fit", "needs an extension", "does not fit"]
    assert workload.best(workload.options(STIPEND, windows, hours_per_week=0)) is None


# Pathway


def test_pathway_is_dated_and_backed_by_the_code():
    structure = {
        "languages": {"Rust": 900, "Python": 100},
        "external": [["tokio", 4]],
        "components": [
            {"path": "core", "lines": 60_000, "test_lines": 10, "used_by": 5, "authors": 9},
            {"path": "codec", "lines": 900, "test_lines": 300, "used_by": 3, "authors": 4},
        ],
        "prerequisites": {
            "toolchain": [["Rust", ">=1.80", "Cargo.toml"]],
            "build": [["cargo build", "ci.yml:9"]],
        },
    }
    issue = {
        "number": 7,
        "title": "Slow decode",
        "url": "https://github.com/a/b/issues/7",
        "weak_points": ["old"],
    }
    stages = pathway(today=date(2026, 12, 26), deadline=date(2027, 3, 30), proposals_open=date(2027, 3, 15),
                     hours_per_week=10, known={"python": 3}, structure=structure, first_issues=[], real_issues=[issue],
                     days_to_merge=9.0,
                     rules={"first change": ["No AI text."], "proposal": ["No AI proposal."]})  # fmt: skip
    assert [s.start for s in stages[1:]] == [s.end for s in stages[:-1]]
    assert stages[-1].end == date(2027, 3, 30)
    set_up, first, real, proposal = (" ".join(s.items) for s in stages)
    assert "Install Rust >=1.80 (Cargo.toml)" in set_up
    assert "Learn Rust" in set_up
    assert "Python" not in set_up
    assert "Read codec first" in first
    assert "2027-03-12" in first
    assert "No AI text." in first
    assert "No AI proposal." in proposal
    assert "#7 Slow decode https://github.com/a/b/issues/7 (against it: old)" in real
    for unread, said in ((None, "have not been read yet"), ({}, "No build instructions were found")):
        [first, *_] = pathway(today=date(2026, 12, 26), deadline=date(2027, 3, 30), proposals_open=None,
                              hours_per_week=10, known={}, structure=unread, first_issues=[], real_issues=[],
                              days_to_merge=None)  # fmt: skip
        assert said in first.items[0]
    with pytest.raises(ValueError, match="has passed"):
        pathway(today=date(2027, 4, 1), deadline=date(2027, 3, 30), proposals_open=None, hours_per_week=1, known={},
                structure=None, first_issues=[], real_issues=[], days_to_merge=None)  # fmt: skip


# Proposals

FACTS = Facts(
    year=2027,
    work_start=date(2027, 5, 24),
    ends={s: (w.standard_end, w.last_end) for s, w in workload.windows(DATES).items()},
    hours={"small": 90, "medium": 175, "large": 350},
    names=("Penguin Foundation",),
    other_names=("Walrus Society",),
)
SOUND = """# Faster index for the Penguin Foundation
## Summary
Lookups are slow, see https://github.com/p/q/issues/3.
## Design
Replace the list in `index.c` with a tree.
## Deliverables
A merged tree and its documentation.
## Timeline
I have 32 hours a week. This is a large project of 350 hours.
- 24 May 2027 to June 20: tree
- 21 June to 23 August: switch callers, one spare week
## Tests
Unit tests and a benchmark.
## Risks
Memory use may grow. I will cut the iterator first.
## Merged contributions
https://github.com/p/q/pull/9
## About me
I wrote a small database.
## Availability
Away 1 to 5 July.
"""


def test_a_sound_proposal_passes():
    assert review(SOUND, FACTS) == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("350 hours", "300 hours", "300 hours is not a project size"),
        ("a large project", "a medium project", "says medium"),
        ("32 hours a week", "10 hours a week", "needs 350"),
        ("23 August", "20 December", "after the last possible end"),
        ("23 August", "1 October", "ask for an extension"),
        ("24 May 2027", "24 May 2026", "programme is 2027"),
        ("21 June", "31 June", "does not exist"),
        ("## Timeline", "## Extras", "No section on timeline"),
        ("Penguin Foundation", "Walrus Society", "another organisation"),
        ("one spare week", "", "no spare time"),
        ("A merged tree", "TODO", "Unfinished text"),
        ("Lookups are slow", "GSoC 2026: lookups are slow", "programme of 2026"),
    ],
)
def test_each_fault_is_found(old, new, expected):
    assert old in SOUND
    problems = review(SOUND.replace(old, new), FACTS)
    assert any(expected in p.text for p in problems), problems


def test_trackr_asks_and_never_writes():
    assert all(q["question"].rstrip().endswith((".", "?")) for q in outline())
    faults = review("I am passionate and will leverage cutting-edge tools.", FACTS)
    assert all(p.severity in ("must fix", "should fix", "check") for p in faults)
    assert any("Empty words" in p.text for p in faults)

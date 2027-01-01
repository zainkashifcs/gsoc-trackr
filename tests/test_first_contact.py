"""When to write to a project, what it asks for first, and which form it wants for a proposal."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from gsoc_trackr import render_strategy
from gsoc_trackr.repo.contact import Window, contact_window, when_to_write
from gsoc_trackr.repo.issues import Comment, Issue, availability
from gsoc_trackr.repo.links import Place, _single_ideas, application_guides, links
from gsoc_trackr.repo.opportunities import rank
from gsoc_trackr.repo.passages import markdown_passages
from gsoc_trackr.repo.policy import read_policy
from gsoc_trackr.services.repositories import _rules_before_reasons

OFFICIAL = {"2027-02-18", "2027-03-15", "2027-03-30"}
FEB, MARCH = date(2027, 2, 18), date(2027, 3, 15)


@pytest.mark.parametrize(
    ("sentence", "window"),
    [
        ("Please avoid having the first contact with the mentors before February 18 or after March 15!", (FEB, MARCH)),
        ("Do not contact mentors before 18 February 2027.", (FEB, None)),
        ("Please wait until Feb. 18th before you write to us.", (FEB, None)),
        ("You may contact mentors only after the 18th of February.", (FEB, None)),
        ("Contact the mentors from February 18 to March 15.", (FEB, MARCH)),
        ("Mentors answer questions between 2027-02-18 and 2027-03-15.", (FEB, MARCH)),
        ("Please don't e-mail mentors after March 15.", (None, MARCH)),
        # An old page without a year, a page about another year, and a sentence without a date.
        ("Do not contact mentors before February 26.", None),
        ("Do not contact mentors before 18 February 2026.", None),
        ("Do not contact mentors before the organisations are announced.", None),
        ("Do not contact mentors before February 31.", None),
    ],
)  # fmt: skip
def test_dates_for_the_first_contact(sentence, window):
    assert contact_window(sentence, 2027, OFFICIAL) == (Window(*window) if window else None)


def test_a_window_in_words():
    assert when_to_write({"from": "2027-02-18", "to": "2027-03-15"}).endswith(
        "only from 2027-02-18 to 2027-03-15"
    )
    assert (
        when_to_write({"from": "2027-02-18", "to": None}) == "Do not write to the mentors before 2027-02-18"
    )
    assert when_to_write({"from": None, "to": "2027-03-15"}) == "Do not write to the mentors after 2027-03-15"


def asks_first(sentence):
    return "entry_task" in {f.topic for f in read_policy(markdown_passages(f"# GSoC\n\n{sentence}\n"))}


@pytest.mark.parametrize(
    "sentence",
    [
        "Before emailing project mentors, please do at least one project Test and post a link to your solution.",
        "All candidates will have to pass pre-selection evaluation tests prepared by mentors.",
        "Applicants must have at least one merged pull request to be considered.",
        "To apply you need to complete a coding challenge.",
        "A small patch is required with every application: at least one contribution must be accepted.",
    ],
)
def test_a_task_before_applying_is_found(sentence):
    assert asks_first(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Your code should pass all tests before a mentor looks at it.",
        "Contributors must write unit tests during the coding period.",
        "Mentors must review at least two proposals.",
        "We expect accepted contributors to send a pull request every week.",
        "The project adds tests for the parser.",
        "Please open an issue before opening a pull request.",
    ],
)
def test_other_sentences_on_tests_and_tasks_are_left_alone(sentence):
    assert not asks_first(sentence)


def test_the_form_for_proposals_is_found_among_the_links():
    page = """
See our [application guide](https://ice.test/guide) and the
[proposal template](https://docs.google.com/document/d/1), or Google's
[contributor guide](https://google.github.io/gsocguides/student/). We also have a [blog](https://ice.test/blog).
"""
    assert application_guides("https://ice.test/gsoc", page) == [
        ("proposal template", "https://docs.google.com/document/d/1"),
        ("application guide", "https://ice.test/guide"),
    ]


def test_every_page_in_a_wiki_for_gsoc_is_about_one_idea_unless_its_name_says_otherwise():
    wiki = "https://github.com/ice/gsoc2027/wiki"
    page = f"[Faster plots]({wiki}/Faster-plots) and [how to apply]({wiki}/Application-guide)"
    place = Place(frozenset({"github.com/ice"}), gsoc=frozenset({f"{wiki}/Ideas"}))
    assert _single_ideas(f"{wiki}/Ideas", links(f"{wiki}/Ideas", page), place) == {f"{wiki}/Faster-plots"}


NOW = "2026-12-26T00:00:00Z"
ISSUE = Issue("a/b", 1, "Crash in the parser", "Steps to reproduce: run `x`. Expected: no crash.", "2026-11-01T00:00:00Z",
              "2026-12-20T00:00:00Z", "zed", False, False, (), (), 0, None, 0, (), ())  # fmt: skip


def test_a_stranger_who_wrote_lately_is_mentioned_and_the_issue_comes_later():
    looks = Comment(
        "2026-12-20T00:00:00Z", "ann", False, "The fault is in `parse()`, there are two ways to go."
    )
    busy = replace(ISSUE, number=2, comments=(looks,), comment_count=1, reactions=30)
    assert availability(busy, NOW).notes == ("somebody who may be working on it wrote in it on 2026-12-20",)
    for quiet in (
        replace(looks, by="zed"),
        replace(looks, maintainer=True),
        replace(looks, at="2026-10-01T00:00:00Z"),
    ):
        assert availability(replace(busy, comments=(quiet,)), NOW).notes == ()
    assert [o.issue.number for o in rank([(busy, 1, NOW), (ISSUE, 2, NOW)], NOW)] == [1, 2]


def test_the_reasons_of_a_policy_do_not_stand_for_its_rules():
    why = {
        "topic": "code",
        "url": "https://ice.test/ai",
        "heading": "Motivation",
        "quote": "Reviews take long.",
    }
    what = {**why, "heading": "Policy", "quote": "Test what you send."}
    other = {**why, "url": "https://ice.test/guide"}
    assert _rules_before_reasons([why, what, other]) == [what, other]


def rule(stance, quote=None, **more):
    said = (
        [{"quote": quote, "url": "https://ice.test/ai", "under": "", "stance": stance, **more}]
        if quote
        else []
    )
    return {"stance": stance if quote else "not stated", "quotes": said}


def test_rules_are_printed_once_and_the_silent_topics_in_one_line():
    window = {"from": "2027-02-18", "to": None}
    topics = {
        "code": rule("banned", "No AI."), "pull_request_text": rule(""), "disclosure": rule(""), "proposal": rule(""),
        "early_contact": rule("not judged", "Not before February 18.", window=window), "entry_task": rule(""),
    }  # fmt: skip
    assert render_strategy._rules(topics) == [
        'Rule on AI-made code, banned: "No AI." https://ice.test/ai',
        'Rule on contact (experimental, read source): "Not before February 18." https://ice.test/ai',
        "No rule found on: pull request text, disclosing AI use, AI in proposals, a task before applying",
    ]
    judged = {**topics, "early_contact": rule("restricted", "Not before February 18.", window=window)}
    assert "Do not write to the mentors before 2027-02-18." in render_strategy._rules(judged)[1]


def test_only_issues_without_doubts_are_shown_if_there_are_any():
    def found(number, **more):
        return {"number": number, "availability": "free", "weak_points": [], "notes": [], **more}

    clear, silent, asked = found(1), found(2, weak_points=["old"]), found(3, availability="asked")
    assert render_strategy._worth_showing([clear, silent, found(4), found(5)]) == [clear, found(4)]
    assert render_strategy._worth_showing([silent, asked]) == [silent]
    assert render_strategy._worth_showing([]) == []

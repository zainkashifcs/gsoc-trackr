"""What a thread on an issue says about whether work is left. The sentences are invented after real ones."""

from __future__ import annotations

from dataclasses import replace

import pytest

from gsoc_trackr.repo.issues import LinkedPull, availability, last_comment
from gsoc_trackr.repo.opportunities import BEGINNER_WEIGHTS, parts_of, rank
from gsoc_trackr.repo.thread import INTENDS, plain, says_done, says_no, still_open, waits_for
from test_issues import NOW, PLAIN, said


@pytest.mark.parametrize(
    "text",
    [
        "This looks fixed on master: `level` is declared before it is used.",
        "The arrow no longer overlaps the title. It was probably fixed by #12. Could this be closed?",
        "this one looks done, the file was removed in june. ok to close.",
        "The original problem has been resolved, so I believe this issue can be closed.",
        "Fixed in #1234.",
        "Addressed in https://github.com/a/b/pull/9 but untested",
        "I tried it on Linux but can’t reproduce.",
        "Possible duplicate of #53",
        "It works fine now with 3.7.",
        "I think this is **fixed** now.",
        "This was superseded by #77",
        "For me it is solved now in the most recent version.",
        "I think this is wontfix at least from my perspective.",
        "Not really any news, I'll close this and it can be reopened if desired.",
        "Let's close this for now.",
        "We will close it as stale.",
    ],
)
def test_comments_that_say_an_issue_may_be_done(text):
    assert says_done(text)


@pytest.mark.parametrize(
    "text",
    [
        "This is done to keep the parser fast.",
        "It can be done with a small change in the lexer.",
        "This can be closed once #12 merges.",
        "How is this implemented in the compiler?",
        "Is this fixed yet?",
        "The server should close the connection here.",
        "To close this issue, I suggest a longer example in the manual.",
        "I have implemented it in my branch and will open a pull request.",
        "Is there a workaround that works now?",
        "> This looks fixed\n\nNo, it fails for me as well.",
        "This is not fixed yet.",
        "The list of excluded files is no longer needed.",
        "By using a filter we ensure that the loop is done over a unique set.",
        "I'll leave this open, so that we can close it when the work is complete.",
        "We can close it once the parser lands.",
        "Please assign this to me.",
        "I'll close my PR and open a better one.",
        "I will close this pull request for now.",
        "We'll close it once the parser lands.",
    ],
)
def test_comments_that_do_not(text):
    assert says_done(text) is None


@pytest.mark.parametrize(
    "text",
    ["It still happens with 3.7.", "Reopening, the fix was reverted.", "This does not seem to be fixed yet."],
)
def test_comments_that_say_work_is_left(text):
    assert still_open(text)


@pytest.mark.parametrize(
    "text",
    [
        "I'll close this and it can be reopened if desired.",
        "Feel free to reopen this.",
        "Please reopen if it still fails for you.".replace("still ", ""),
        "Reopen this when there is a small example.",
    ],
)
def test_an_offer_to_reopen_does_not(text):
    assert not still_open(text)


@pytest.mark.parametrize(
    "text",
    [
        "I don't think this is a bug.",
        "This is not really an issue, the option does what it says.",
        "It works as designed.",
        "That is intentional.",
        "We won't fix this in 3.x.",
        "I don't want to add another option.",
        "This is expected behaviour.",
        "I'd say it is out of scope.",
        "Too much explanation for an unlikely and unimportant problem",
        "It's not that important.",
        "That is not worth the effort.",
    ],
)
def test_a_maintainer_sees_no_fault_or_turns_it_down(text):
    assert says_no(text) == text
    assert availability(replace(PLAIN, comments=(said(text, maintainer=True),)), NOW).state == "doubtful"
    # Anybody else may think so without deciding it.
    assert availability(replace(PLAIN, comments=(said(text),)), NOW).state == "free"


@pytest.mark.parametrize(
    "text",
    [
        "There is no issue for this yet.",
        "Is this not a bug?",
        "If this is not a bug, I'd like to know why.",
        "No problem with that.",
        "This is not an issue with the parser, it is the lexer.",
        "We expected a different result.",
        "It is not important which file you change.",
    ],
)
def test_words_that_only_look_like_a_no(text):
    assert says_no(text) is None


def test_a_no_is_lifted_by_a_later_word_of_the_staff():
    no, again = said("This is not a bug.", maintainer=True), said("It still happens, sorry.", maintainer=True)
    assert availability(replace(PLAIN, comments=(no, again)), NOW).state == "free"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("I'll investigate this week", True),
        ("I am going to write a test for it", True),
        ("I plan to look into it", True),
        ("I hope to get started on Monday", True),
        ("I'll add that I saw it too", False),
        ("I will be on holiday", False),
        ("I use this every day", False),
    ],
)
def test_words_of_somebody_who_is_about_to_start(text, found):
    assert bool(INTENDS.search(text)) is found


def test_an_issue_that_may_be_done_is_doubtful_until_somebody_sees_it_again():
    done = said("This looks fixed on master.", "2026-12-20")
    found = availability(replace(PLAIN, comments=(done,)), NOW)
    assert found.state == "doubtful"
    assert found.reasons == (
        'a comment of 2026-12-20 says that it may be done: "This looks fixed on master."',
    )
    again = said("It still happens for me.", "2026-12-22")
    assert availability(replace(PLAIN, comments=(done, again)), NOW).state == "free"
    # An open pull request says more than a comment.
    pull = LinkedPull("a/b", 7, "OPEN", NOW, "x")
    assert availability(replace(PLAIN, comments=(done,), pulls=(pull,)), NOW).state == "taken"


def test_earlier_attempts_and_old_claims_are_mentioned():
    pulls = (LinkedPull("a/b", 7, "CLOSED", NOW, "x"), LinkedPull("a/b", 9, "CLOSED", NOW, "y"))
    old = said("Can I work on this?", "2026-03-01")
    found = availability(replace(PLAIN, comments=(old,), pulls=pulls), NOW)
    assert found.state == "free"
    assert found.notes == (
        "asked for on 2026-03-01, nothing followed in this thread",
        "earlier pull requests for it were closed without a merge: #7, #9",
    )


@pytest.mark.parametrize(
    ("title", "body", "comments", "quote"),
    [
        ("Build the map [Blocked by #33]", "", (), "Build the map [Blocked by #33]"),
        ("Map", "Once #5 is merged, this is one line.", (), "Once #5 is merged, this is one line."),
        ("Map", "", (said("This depends on the parser in #5.", maintainer=True),), "This depends on the parser in #5."),
        ("Map", "", (said("I am blocked by my exams."),), None),
        ("Requests are blocked by the firewall", "", (), None),
        ("Map", "The thread blocks on the lock.", (), None),
        (
            "Map", "", (said("I will keep this issue open as a tracking issue until the server supports it."),),
            "I will keep this issue open as a tracking issue until the server supports it.",
        ),
    ],
)  # fmt: skip
def test_issues_that_wait_for_other_work(title, body, comments, quote):
    issue = replace(PLAIN, title=title, body=body, comments=comments)
    assert waits_for(issue.title, issue.body, [(c.maintainer, c.text) for c in comments]) == quote
    noted = [n for n in availability(issue, NOW).notes if n.startswith("may wait")]
    assert noted == ([f'may wait for other work: "{quote}"'] if quote else [])
    assert parts_of(issue, NOW)["undecided"] == (0.5 if quote else 0)


@pytest.mark.parametrize(
    ("title", "undecided"),
    [
        ("Tracking issue for the new parser", 1), ("[RFC] A new parser", 1), ("Better axis limits?", 1),
        ("Discussion: use of the cache", 1), ("Crash in the question player", 0), ("Fix the epic menu", 0),
    ],
)  # fmt: skip
def test_titles_that_ask_or_collect(title, undecided):
    assert parts_of(replace(PLAIN, title=title), NOW)["undecided"] == undecided


def test_a_comment_in_html_is_read_like_any_other():
    text = "<html>\n<body>\n<p><span>I looked into it (</span><code>a1b2</code><span>).</span></p><p>I'd like to work on this.</p>"
    found = availability(replace(PLAIN, comments=(said(text, "2026-12-20"),)), NOW)
    assert (found.state, found.reasons) == ("asked", ("somebody asked for it on 2026-12-20",))
    shown = last_comment(replace(PLAIN, comments=(said(text),)))
    assert shown["text"] == "I looked into it (a1b2). I'd like to work on this."
    assert (
        plain("std::vector<int> and List<T> and Map<K, V> stay")
        == "std::vector<int> and List<T> and Map<K, V> stay"
    )


def test_the_last_comment_is_shown_without_names():
    comments = (
        said("First"),
        said("Thanks @someone-else!\n\n```\ncode\n```\n> quoted\nWe want `x` here.", maintainer=True),
    )
    shown = last_comment(replace(PLAIN, comments=(*comments, said("/assign"))))
    assert shown == {"at": "2026-12-10", "by_maintainer": True, "text": "Thanks @…! We want `x` here."}
    assert last_comment(PLAIN) is None


def test_free_issues_come_before_doubtful_ones():
    doubtful = replace(
        PLAIN, number=4, labels=("bug",), reactions=9, body="Steps to reproduce\n" + "x" * 1200,
        comments=(said("I think this can be closed.", maintainer=True),),
    )  # fmt: skip
    ranked = rank([(doubtful, 1, NOW), (PLAIN, 2, NOW)], NOW)
    assert [(o.issue.number, o.availability.state) for o in ranked] == [(1, "free"), (4, "doubtful")]


def test_a_beginner_gets_clear_small_issues_first():
    easy = replace(
        PLAIN,
        number=3,
        title="Wrong label",
        labels=("good first issue",),
        body="Steps to reproduce\n```\nx\n```",
    )
    deep = replace(PLAIN, number=2, title="Slow join", labels=("performance",), body="x" * 1200)
    both = [(easy, 1, NOW), (deep, 2, NOW)]
    assert rank(both, NOW, weights=BEGINNER_WEIGHTS)[0].issue.number == 3
    assert rank(both, NOW)[0].issue.number == 2

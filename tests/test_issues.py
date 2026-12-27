from __future__ import annotations

import json
from dataclasses import replace

import pytest

from gsoc_trackr import render
from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.issues import (
    Comment,
    Issue,
    LinkedPull,
    availability,
    collect_issue,
    collect_issues,
    load_issues,
    parse_issue,
)
from gsoc_trackr.repo.opportunities import BEGINNER_WEIGHTS, DEFAULT_WEIGHTS, parts_of, points, rank
from gsoc_trackr.services import repositories
from gsoc_trackr.services.context import Trackr

NOW = "2026-12-26T00:00:00Z"
PLAIN = Issue("a/b", 1, "Crash in parser", "", "2026-11-01T00:00:00Z", "2026-12-20T00:00:00Z", "zed", False, False,
              (), (), 0, None, 0, (), ())  # fmt: skip


def said(text, day="2026-12-10", maintainer=False, by="someone"):
    return Comment(f"{day}T00:00:00Z", by, maintainer, text)


@pytest.mark.parametrize(
    ("comments", "state"),
    [
        ([], "free"),
        ([said("I'll work on this")], "taken"),
        ([said("Can I work on this?")], "asked"),
        ([said("Can I work on this?"), said("Sure, go ahead", maintainer=True)], "taken"),
        ([said("I'll work on this", "2026-05-01")], "free"),
        ([said("> I'll work on this\n\nAny news?")], "free"),
        ([said("> Can somebody look at this?\n\nI'll work on this")], "taken"),
        ([said("I am working on it"), said("Sorry, I can't continue, up for grabs again")], "free"),
        ([said("This works on Linux, fails on macOS")], "free"),
        ([said("/assign")], "taken"),
    ],
)
def test_claims(comments, state):
    assert availability(replace(PLAIN, comments=tuple(comments)), NOW).state == state


def by(who, text):
    return said(text, by=who)


def staff(text):
    return said(text, by="boss", maintainer=True)


@pytest.mark.parametrize(
    ("comments", "state"),
    [
        # Whoever gives up gives up their own claim.
        ([by("ann", "I'll work on this"), by("bob", "I am no longer working on this")], "taken"),
        ([by("ann", "I'll work on this"), by("ann", "I can't continue, sorry")], "free"),
        ([by("ann", "I'll work on this"), staff("Unassigned, there was no answer.")], "free"),
        ([by("ann", "Can I work on this?"), by("bob", "Can I take it?"), staff("Go ahead @ann")], "taken"),
        ([by("ann", "Can I take it?"), staff("Feel free to take it!")], "taken"),
        ([by("ann", "Can I take it?"), staff("Unassigning. Anybody else, feel free to take it.")], "free"),
        ([by("ann", "I'll take this"), staff("No answer, so this is free to take.")], "free"),
        ([by("ann", "Is Tom no longer working on this? Can I take it?")], "asked"),
        ([by("ann", "I'll open another issue for the docs")], "free"),
        ([by("ann", "I'll take the issue")], "taken"),
        ([by("ann", "I'm planning to do the code part myself")], "asked"),
        ([by("ann", "Let me look into the lexer first")], "asked"),
    ],
)
def test_claims_belong_to_the_person_who_made_them(comments, state):
    assert availability(replace(PLAIN, comments=tuple(comments)), NOW).state == state


@pytest.mark.parametrize(
    ("comments", "state"),
    [
        ([by("amy", "I'm working on it"), by("bob", "Can I take it?"), staff("Unassigning @bob.")], "taken"),
        ([by("amy", "I'm working on it"), staff("@bob no answer for weeks. Unassigning.")], "taken"),
        ([by("amy", "I'm working on it"), staff("Unassigning @Amy, no answer for weeks.")], "free"),
        ([by("amy", "I'll fix this"), staff("@amy no news, so I'm unassigning you.")], "free"),
        ([by("amy", "I'll fix this"), by("bob", "Can I help?"), staff("Unassigning @amy and @bob.")], "free"),
        (
            [by("amy", "Can I work on this?"), staff("Go ahead @bob"), by("amy", "Sorry, I can't continue")],
            "taken",
        ),
        (
            [
                by("amy", "Can I take it?"),
                staff("@bob feel free to open a PR"),
                by("amy", "I can't continue"),
            ],
            "asked",
        ),
        ([by("amy", "Can I take it?"), staff("Unassigning @bob, @amy feel free to take it.")], "taken"),
        ([by("amy", "Can I take it?"), staff("I unassigned @bob and assigned it to @amy.")], "taken"),
        ([by("bob", "I'll fix this"), staff("Unassigning @bob, I'll take this one.")], "taken"),
        (
            [by("bob", "I'll fix this"), by("amy", "Is @bob no longer working on this? I'll take it then.")],
            "taken",
        ),
        ([by("amy", "I'm working on it, is that fine?"), staff("Sure, feel free to take it!")], "taken"),
        # What a maintainer cannot do themselves, may do later or only asks changes nothing.
        ([by("amy", "I'll fix this"), staff("I won't be able to review it before Monday.")], "taken"),
        (
            [by("amy", "I'll fix this"), staff("@amy I'll unassign you in a week if nothing happens.")],
            "taken",
        ),
        ([by("amy", "I'll fix this"), staff("@amy please unassign yourself if you lost interest.")], "taken"),
        ([by("amy", "I'll fix this"), staff("Should I unassign @amy?")], "taken"),
        ([staff("I'll fix this"), staff("I can't work on it after all.")], "free"),
        ([staff("@amy please comment if you are still working on it.")], "free"),
        (
            [staff("By picking up an issue you promise to read the guide. Thanks for taking the time!")],
            "free",
        ),
        (
            [by("amy", "Can I take it?"), staff("It will be assigned to you when you have read the guide.")],
            "asked",
        ),
        ([by("amy", "Can I take it?"), staff("Shall we go ahead with the simple way?")], "asked"),
        ([staff("/assign @amy")], "taken"),
        ([staff("/assign @amy"), staff("/unassign @amy")], "free"),
        ([staff("Taking this one")], "taken"),
        (
            [
                by("amy", "Can you assign me?"),
                staff("@amy before it can be assigned to you, tell us your plan."),
            ],
            "asked",
        ),
        # Questions and wishes are no claims, and a word about the state of the issue gives nothing up.
        ([by("amy", "Is anyone working on this?")], "asked"),
        ([by("amy", "I'd like to help if nobody is working on this")], "asked"),
        ([by("amy", "I'd like to work on this. I see that it is currently unassigned.")], "asked"),
        ([by("amy", "I'd like to work on this. The assignee is no longer working on it.")], "asked"),
        ([by("amy", "I'm working on this, as @bob is no longer working on it.")], "taken"),
        ([by("amy", "I'll fix this"), by("amy", "The first idea can't work on Windows.")], "taken"),
        ([by("amy", "I'll go ahead and open a PR")], "taken"),
        ([by("amy", "The server is up even when the page that is hosted on it was deleted.")], "free"),
        ([by("amy", "Happy to work on it")], "taken"),
        # Somebody steps back for another person.
        ([by("amy", "I'll fix this"), by("amy", "@bob it's all yours")], "asked"),
        (
            [by("amy", "I'll fix this"), by("amy", "@bob feel free to take it. I'll look at another issue.")],
            "asked",
        ),
        ([by("amy", "I'll fix this"), by("amy", "I can't continue. I'll write down what I found.")], "free"),
    ],
)
def test_a_word_about_one_person_changes_nothing_for_another(comments, state):
    assert availability(replace(PLAIN, comments=tuple(comments)), NOW).state == state


@pytest.mark.parametrize(
    ("comments", "state"),
    [
        # Many projects give contributors a role, so a person with one may ask as well.
        ([staff("I am new here and would like to work on this if it is open.")], "asked"),
        ([staff("Anybody who would like to work on this can ask here.")], "free"),
        ([staff("Hi, I would like to work on this if it is open.")], "asked"),
        ([staff("All 160 tests passed. Can I open a PR?")], "asked"),
        ([staff("I'm interested in working on this one.")], "asked"),
        ([staff("Can we fix this before the release?")], "free"),
        ([staff("Can I have the full log?")], "free"),
        ([staff("Is anyone interested in working on this?")], "free"),
        ([staff("Is this still open?")], "free"),
        ([by("amy", "I'd like to investigate this issue.")], "asked"),
        ([by("amy", "Would you be open to me taking this issue?")], "asked"),
        ([by("amy", "Would the maintainers be open to a PR for this?")], "asked"),
        ([by("amy", "I'd be happy to open a PR once this is assigned.")], "asked"),
        ([by("amy", "Happy to submit a PR whenever the team is open to reviewing it.")], "asked"),
        ([by("amy", "Happy to send more logs if that helps.")], "free"),
        ([by("amy", "I'm interested in working on this.")], "asked"),
        ([by("amy", "It seems that nobody is working on this.")], "free"),
        ([by("amy", "Somebody is working on this in another thread.")], "taken"),
        ([by("amy", "I'm working on this"), by("amy", "I'm not working on this any more.")], "free"),
        # A bot that agrees assigns the person, so a command alone is a request.
        ([by("amy", "@zulipbot claim")], "asked"),
        ([staff("@zulipbot claim")], "asked"),
        ([by("amy", "@rustbot claim"), by("amy", "@rustbot release-assignment")], "free"),
        (
            [by("amy", "@zulipbot claim"), staff("@amy You have been unassigned, no updates for 14 days.")],
            "free",
        ),
        (
            [
                by("amy", "@zulipbot claim"),
                staff("@amy You have attempted to claim an issue without a label."),
            ],
            "doubtful",
        ),
    ],
)
def test_who_asks_for_an_issue(comments, state):
    assert availability(replace(PLAIN, comments=tuple(comments)), NOW).state == state


@pytest.mark.parametrize(
    "words",
    [
        'You have attempted to claim an issue without the label "help wanted".',
        "We are not accepting core changes from first-time contributors.",
        "Please don't open a pull request for this yet.",
        "This is not a good first issue, it needs a design first.",
        "We're not looking for contributions here at the moment.",
    ],
)
def test_an_issue_that_the_project_does_not_offer_is_doubtful(words):
    found = availability(replace(PLAIN, comments=(staff(words),)), NOW)
    assert found.state == "doubtful" and words.rstrip(".") in found.reasons[0]
    # A visitor cannot say it for the project, and a later go-ahead ends it.
    assert availability(replace(PLAIN, comments=(by("amy", words),)), NOW).state == "free"
    later = replace(PLAIN, comments=(staff(words), by("amy", "Can I take it?"), staff("@amy go ahead")))
    assert availability(later, NOW).state == "taken"


def test_a_refusal_for_want_of_a_label_ends_when_the_label_is_given():
    refused = replace(
        PLAIN, comments=(staff('You have attempted to claim an issue without the label "help wanted".'),)
    )
    assert availability(refused, NOW).state == "doubtful"
    assert availability(replace(refused, labels=("bug", "Help Wanted")), NOW).state == "free"


@pytest.mark.parametrize(
    "words",
    [
        "Please don't open a pull request without a test.",
        "Please do not claim more than one issue at a time.",
        "If this is not a good first issue for you, ask for another one.",
        "We are accepting contributions for this.",
    ],
)
def test_a_general_rule_does_not_make_an_issue_doubtful(words):
    assert availability(replace(PLAIN, comments=(staff(words),)), NOW).state == "free"


def test_a_maintainer_agrees_with_the_person_they_name():
    asked = (by("ann", "Can I work on this?"), by("bob", "Can I take it?"), staff("Go ahead @ann"))
    given_up = replace(PLAIN, comments=(*asked, by("ann", "Sorry, I can't continue")))
    assert availability(given_up, NOW).state == "asked"


def test_what_was_not_read_of_a_long_thread_makes_it_doubtful():
    long = replace(PLAIN, comment_count=80, comments=(said("Thanks"),), comments_from="2026-12-10T00:00:00Z")
    found = availability(long, NOW)
    assert found.state == "doubtful"
    assert found.reasons == (
        "it has 80 comments, of which only the newest were read, back to 2026-12-10, so an earlier claim may be"
        " missing here",
    )
    # What is missing is older than any claim that still counts.
    assert availability(replace(long, comments_from="2026-08-01T00:00:00Z"), NOW).state == "free"
    links = availability(replace(PLAIN, links_missing=3), NOW)
    assert (links.state, links.reasons[0][:41]) == ("doubtful", "3 earlier links to it were not read, and ")


def test_links_and_assignees():
    linked = replace(PLAIN, pulls=(LinkedPull("a/b", 7, "OPEN", NOW, "x"),))
    assert availability(linked, NOW).reasons == ("open pull request a/b#7",)
    closed = replace(PLAIN, pulls=(LinkedPull("a/b", 7, "CLOSED", NOW, "x"),))
    assert availability(closed, NOW).state == "free"
    assert availability(replace(PLAIN, assignees=("y",)), NOW).state == "taken"


DEEP = replace(
    PLAIN, number=2, title="Vectorised join is slow for strings", labels=("performance",), reactions=9,
    body="Steps to reproduce\n```\nrun\n```\nsee src/exec/join.cpp and src/exec/hash.cpp\n" + "x" * 900,
    comments=(said("Agreed, we want this", maintainer=True),),
)  # fmt: skip
EASY = replace(PLAIN, number=3, title="Fix typo", labels=("good first issue",))


def test_an_issue_in_which_nobody_wrote_for_years_comes_after_a_plainer_one():
    # A label was added last week, but the last person wrote in 2021.
    old = replace(DEEP, number=4, created_at="2021-01-01T00:00:00Z", comments=(said("Thanks", "2021-08-24"),))
    recent = replace(DEEP, number=5, comments=(), reactions=0)
    assert [o.issue.number for o in rank([(old, 1, NOW), (recent, 2, NOW)], NOW)] == [5, 4]
    asked_again = replace(old, comments=(*old.comments, said("Still happens with 3.2", "2026-10-01")))
    assert [o.issue.number for o in rank([(asked_again, 1, NOW), (recent, 2, NOW)], NOW)] == [4, 5]


def test_what_lowers_the_score_is_not_called_a_strong_point():
    parts = {"clear_problem": 1.0, "still_alive": 0.6, "demand": 0.2, "dormant": 1.0, "beginner_crowd": 1.0}
    assert points(parts, DEFAULT_WEIGHTS) == (
        ["clear problem", "active lately"], ["nobody wrote in it for two years", "has a beginner label"],
    )  # fmt: skip
    strong, weak = points(parts, BEGINNER_WEIGHTS)
    assert ("has a beginner label" in strong, weak) == (True, ["nobody wrote in it for two years"])


def test_an_issue_that_only_is_recent_may_be_a_notice():
    notice = replace(PLAIN, title="The invitation to our chat has expired", labels=(), body="Please fix.")
    [found] = rank([(notice, 1, NOW)], NOW)
    assert points(found.parts, DEFAULT_WEIGHTS) == (
        ["active lately"], ["nothing in it shows that it is work on the code"],
    )  # fmt: skip


def test_substantial_issue_outranks_beginner_label():
    ranked = rank([(PLAIN, 1, NOW), (DEEP, 2, NOW), (EASY, 3, NOW)], NOW)
    assert [o.issue.number for o in ranked] == [2, 1, 3]
    assert (ranked[0].kind, ranked[-1].kind) == ("engineering", "beginner")
    assert all(0 <= v <= 1 for o in ranked for v in o.parts.values())


def test_interests_and_weights_change_the_order():
    issues = [(DEEP, 1, NOW), (replace(DEEP, number=5, title="Typo in unicode docs"), 2, NOW)]
    assert rank(issues, NOW, interests="unicode")[0].issue.number == 5
    with pytest.raises(ValueError, match="typo"):
        rank(issues, NOW, weights={"typo": 1})


def test_taken_issues_are_hidden_unless_asked_for():
    taken = replace(DEEP, assignees=("y",))
    assert rank([(taken, 1, NOW)], NOW) == []
    assert rank([(taken, 1, NOW)], NOW, include_taken=True)[0].availability.state == "taken"


def test_paths_are_counted():
    assert parts_of(DEEP, NOW)["code_pointers"] == 1.0


def node(title="Crash", number=4, assignees=()):
    return {
        "number": number, "title": title, "body": None, "createdAt": "2026-01-01T00:00:00Z",
        "updatedAt": "2026-01-02T00:00:00Z", "locked": False, "authorAssociation": "NONE", "author": None,
        "assignees": {"nodes": [{"login": name} for name in assignees]}, "labels": {"nodes": [{"name": "bug"}]},
        "reactions": {"totalCount": 0}, "milestone": None,
        "comments": {"totalCount": 1, "nodes": [{"createdAt": "2026-01-02T00:00:00Z", "body": "hi",
            "authorAssociation": "MEMBER", "author": {"__typename": "User", "login": "m"}}]},
        "timelineItems": {"filteredCount": 2, "nodes": [{"source": {"__typename": "PullRequest", "number": 9, "state": "OPEN",
            "createdAt": "2026-01-02T00:00:00Z", "updatedAt": "2026-01-02T00:00:00Z",
            "repository": {"nameWithOwner": "a/b"}, "author": {"login": "q"}}}, {}]},
    }  # fmt: skip


def test_the_parts_of_a_thread_that_did_not_fit_are_counted():
    shown = node()
    shown["comments"]["totalCount"] = 30
    shown["timelineItems"]["filteredCount"] = 27
    whole, cut = parse_issue("a/b", node()), parse_issue("a/b", shown)
    assert (whole.comments_from, whole.links_missing) == (None, 0)
    assert (cut.comments_from, cut.links_missing) == ("2026-01-02T00:00:00Z", 25)


def page_of(nodes, more=False):
    page = {"totalCount": 9, "pageInfo": {"hasNextPage": more, "endCursor": "x"}, "nodes": nodes}
    return RawResponse(200, {}, json.dumps({"data": {"repository": {"issues": page}}}).encode())


def test_a_list_without_a_free_issue_says_why(tmp_path):
    def transport(method, url, headers, body, timeout):
        return page_of([node(number=1, assignees=["m"]), node(number=2)], more=True)

    trackr = Trackr(tmp_path, client=Client(token="t0ken", transport=transport))
    found = repositories.opportunities(trackr, "a/b", scan=2)
    assert (found["issues"], found["scanned"], found["assigned"], found["older_left_out"]) == ([], 2, 1, True)
    first = render.opportunities(found).splitlines()[0]
    assert first.startswith("a/b: the 2 latest active open issues, read at ")
    assert first.endswith("(2 taken). 1 of them has an assignee.")


def test_issues_are_stored_and_the_latest_state_wins(store):
    titles = iter(["old", "new"])
    clock = iter([1.0e9, 1.1e9, 1.2e9, 1.3e9, 1.4e9, 1.5e9])

    def transport(method, url, headers, body, timeout):
        return page_of([node(next(titles))])

    client = Client(token="t0ken", transport=transport, clock=lambda: next(clock))
    collect_issues(client, store, "a/b", max_age=0)
    collect_issues(client, store, "a/b", max_age=0)
    [(issue, _, _)] = load_issues(store.as_of("2100-01-01"), "A/b")
    assert issue.title == "new"
    assert issue.comments[0].maintainer
    assert availability(issue, NOW).state == "taken"


def reader(*answers):
    """A client that gives these lists of issues one after the other, a day apart."""
    given, clock = iter(answers), iter(1.0e9 + 86400 * n for n in range(99))

    def transport(method, url, headers, body, timeout):
        asked = json.loads(body)["variables"]
        if "number" in asked:
            one = {"data": {"repository": {"issue": next(given)}}}
            return RawResponse(200, {}, json.dumps(one).encode())
        return page_of(next(given))

    return Client(token="t0ken", transport=transport, clock=lambda: next(clock))


def test_an_issue_that_was_closed_is_gone_at_the_next_reading(store):
    client = reader([node("one", 1), node("two", 2)], [node("two", 2)], [])
    numbers = []
    for _ in range(3):
        read = collect_issues(client, store, "a/b", max_age=0)
        known = load_issues(store.as_of("2100-01-01"), "a/b")
        assert [(i.number, row) for i, row, _ in read] == [(i.number, row) for i, row, _ in known]
        numbers.append([i.number for i, _, _ in known])
    assert numbers == [[1, 2], [2], []]


def test_one_issue_is_read_as_it_is_now(store):
    client = reader({"state": "OPEN", **node("one", 1)}, {"state": "CLOSED", **node("one", 1)}, None)
    found = [collect_issue(client, store, "a/b", 1, max_age=0) for _ in range(3)]
    assert found[0][0].title == "one"
    assert store.evidence(found[0][1]).value["number"] == 1
    assert found[1:] == [None, None]
    # It says nothing about the others, so it is no reading of the repository.
    assert load_issues(store.as_of("2100-01-01"), "a/b") == []

"""Merge requests on GitLab, from invented replies."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from gsoc_trackr import render
from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse, WriteRefusedError
from gsoc_trackr.repo.github import load_pulls, pulls_coverage
from gsoc_trackr.repo.gitlab import facts_of
from gsoc_trackr.repo.names import commit_url, elsewhere, repo_subject, repo_url
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.repositories import health, policy
from gsoc_trackr.timeutil import parse_utc

REPO = "gitlab.com/group/sub/tool"


def user(name, bot=False):
    return {"username": name, "bot": bot}


def note(name, body, at, system=False):
    return {"createdAt": at, "system": system, "body": body, "author": user(name)}


def request(number, author, *notes, created="2026-12-01T00:00:00Z", merged=None, closed=None, merger=None):
    return {"iid": str(number), "createdAt": created, "mergedAt": merged, "closedAt": closed, "draft": False,
            "author": user(author), "mergeUser": user(merger) if merger else None, "labels": {"nodes": []},
            "notes": {"nodes": list(notes)}}  # fmt: skip


REQUESTS = [
    request(9, "new", note("new", "changed the description", "2026-12-01T00:01:00Z", True),
            note("passer", "nice", "2026-12-01T01:00:00Z"), note("boss", "please test", "2026-12-02T00:00:00Z")),
    request(8, "old", merged="2026-12-03T00:00:00Z", merger="boss"),
    request(7, "gone", note("boss", "closed", "2026-12-04T00:00:00Z", True), closed="2026-12-04T00:00:00Z"),
    request(6, "group_1_bot_x"),
]  # fmt: skip
FIRST = {"new": 9, "old": 2, "gone": 7}


def gitlab(method, url, headers, body, timeout):
    assert method == "GET"
    assert "Authorization" not in headers
    asked = parse_qs(urlsplit(url).query)
    query, variables = asked["query"][0], json.loads(asked["variables"][0])
    assert variables["path"] == "group/sub/tool"
    done = {"hasNextPage": False, "endCursor": None}
    if "projectMembers" in query:
        members = [("boss", 40), ("guest", 10), ("passer", 20)]
        nodes = [{"accessLevel": {"integerValue": n}, "user": user(name)} for name, n in members]
        found = {"projectMembers": {"pageInfo": done, "nodes": nodes}}
    elif "createdAfter" in query:
        half = 2 if variables["cursor"] is None else None
        nodes = REQUESTS[:2] if half else REQUESTS[2:]
        page = {"hasNextPage": bool(half), "endCursor": "next"}
        found = {"mergeRequests": {"pageInfo": page, "nodes": nodes}}
    elif "authorUsername" in query:
        names = [part.split('"')[1] for part in query.split("authorUsername: ")[1:]]
        found = {f"a{i}": {"nodes": [{"iid": str(FIRST[n])}]} for i, n in enumerate(names)}
    else:
        found = {"fullPath": "group/sub/tool", "openMergeRequestsCount": 5}
    return RawResponse(200, {}, json.dumps({"data": {"project": found}}).encode())


def test_names_elsewhere():
    assert elsewhere("a/b") is None
    assert elsewhere("https://github.com/a/b") is None
    assert elsewhere("https://gitlab.com/group/sub/tool/-/merge_requests/3") == (
        "gitlab.com",
        "group/sub/tool",
    )
    assert repo_subject("https://GitLab.com/Group/sub/tool") == f"repo:{REPO}"
    assert repo_subject("A/b") == "repo:github.com/a/b"


def test_addresses_refuse_anything_but_a_plain_name():
    assert repo_url("a/b") == "https://github.com/a/b"
    assert repo_url(REPO) == f"https://{REPO}"
    assert commit_url("a/b", "abc") == "https://github.com/a/b/tree/abc"
    assert commit_url(REPO, "abc") == f"https://{REPO}/-/tree/abc"
    for bad in ("a/b; rm -rf x", "a/b c", "$(id)/b", "a", "gitlab.com/a/b;id", "file:///etc/passwd"):
        with pytest.raises(ValueError, match="expected owner/name"):
            repo_url(bad)


def test_newcomers_on_gitlab(tmp_path):
    now = "2026-12-20T00:00:00Z"
    client = Client(transport=gitlab, token="secret", clock=lambda: parse_utc(now).timestamp())  # noqa: S106
    trackr = Trackr(tmp_path, client=client, now=now)
    found = health(trackr, f"https://{REPO}")
    group = found["newcomers"]
    assert found["repository"] == REPO
    assert (group["first_pull_requests"], group["merged"], group["closed_unmerged"]) == (2, 0, 1)
    assert group["answered_by_maintainer"] == 2
    assert group["bots_left_out"] == 1
    assert found["capacity"]["open_now"] == 5
    pulls = {p.number: p for p in load_pulls(trackr.view, REPO)[0]}
    assert pulls[9].first_response(maintainer_only=True).by == "boss"
    assert pulls[9].first_response(maintainer_only=False).by == "passer"
    assert pulls[8].first_by_author is False
    assert pulls_coverage(trackr.view, REPO)[0] < "2026-06-01"


def test_a_project_without_newcomers_can_be_measured(tmp_path):
    """The reading itself is the evidence that there were none."""

    def quiet(method, url, headers, body, timeout):
        found = {"fullPath": "group/sub/tool", "openMergeRequestsCount": 0}
        nothing = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
        for part in ("mergeRequests", "projectMembers"):
            if f"{part}(" in parse_qs(urlsplit(url).query)["query"][0]:
                found = {part: nothing}
        return RawResponse(200, {}, json.dumps({"data": {"project": found}}).encode())

    now = "2026-12-20T00:00:00Z"
    client = Client(transport=quiet, clock=lambda: parse_utc(now).timestamp())
    trackr = Trackr(tmp_path, client=client, now=now)
    found = health(trackr, REPO)
    assert found["newcomers"]["first_pull_requests"] == 0
    [read] = [trackr.store.evidence(i) for i in found["evidence"]]
    assert read.predicate == "pulls_read"


def test_graphql_over_get_must_be_a_query():
    client = Client(transport=gitlab)
    for query in ("mutation%20%7B%20x%20%7D", "", "query%20%7Ba%7D&query=mutation%7Bx%7D"):
        with pytest.raises(WriteRefusedError):
            client.get(f"https://gitlab.com/api/graphql?query={query}")


def test_policy_of_a_gitlab_project(tmp_path):
    def files(method, url, headers, body, timeout):
        if "/-/raw/" in url:
            return RawResponse(
                200, {}, b"# Rules\n\nYou must disclose any use of AI tools in your merge request.\n"
            )
        if "/commits" in url:
            return RawResponse(200, {}, b'[{"committed_date": "2026-05-01T10:00:00.000+02:00"}]')
        if "/tree" in url:
            tree = [{"path": "CONTRIBUTING.md", "type": "blob"}, {"path": "src", "type": "tree"}]
            return RawResponse(200, {}, json.dumps(tree).encode())
        return RawResponse(404, {}, b"")

    trackr = Trackr(tmp_path, client=Client(transport=files))
    found = policy(trackr, REPO)
    [quote] = found["topics"]["disclosure"]["quotes"]
    assert quote["url"] == f"https://{REPO}/-/blob/HEAD/CONTRIBUTING.md"
    assert (quote["since"], quote["dated_by"]) == ("2026-05-01", "git")
    # A long page can hold the rules of many projects, so the heading is shown with the authoritative permalink.
    assert quote["under"] == "Rules"
    link = quote.get("permalink") or quote["url"]
    assert f'{link} under "Rules" (2026-05-01, git)' in render.policy(found)


def test_sentences_on_early_contact_are_quoted_without_a_label(tmp_path):
    rules = (
        b"# GSoC\n\nInterested students are welcome to contact the mentors early.\n\n"
        b"Do not contact the mentors before organisations are announced.\n"
    )

    def files(method, url, headers, body, timeout):
        if "/-/raw/" in url:
            return RawResponse(200, {}, rules)
        if "/commits" in url:
            return RawResponse(200, {}, b"[]")
        if "/tree" in url:
            return RawResponse(200, {}, json.dumps([{"path": "docs/gsoc.md", "type": "blob"}]).encode())
        return RawResponse(404, {}, b"")

    found = policy(Trackr(tmp_path, client=Client(transport=files)), REPO)
    contact = found["topics"]["early_contact"]
    assert contact["stance"] == "banned"
    # The sentence that asks people to wait comes first.
    assert [q["quote"][:14] for q in contact["quotes"]] == ["Do not contact", "Interested stu"]
    assert [q["stance"] for q in contact["quotes"]] == ["banned", "allowed"]
    [line] = [x for x in render.policy(found).splitlines() if x.startswith("early contact")]
    assert line == "early contact: banned"


def test_facts_of_a_copy_are_those_of_the_original():
    about = {
        "description": "A player", "topics": ["media"], "star_count": 53, "created_at": "2016-01-01T00:00:00.000Z",
        "last_activity_at": "2026-12-20T10:00:00.000+01:00", "archived": False, "open_issues_count": 7,
        "default_branch": "master",
    }  # fmt: skip

    def server(method, url, headers, body, timeout):
        path = url.split("/projects/")[1]
        copy = {**about, "star_count": 0, "forked_from_project": {"path_with_namespace": "group/tool"}}
        replies = {
            "student%2Ftool": copy,
            "group%2Ftool": about,
            "group%2Ftool/languages": {"QML": 3.5, "C": 58.9},
        }
        return RawResponse(200, {}, json.dumps(replies[path]).encode())

    found = facts_of(Client(transport=server), "gitlab.com/student/tool")
    assert (found.name, found.language, found.stars, found.branch) == (
        "gitlab.com/group/tool",
        "C",
        53,
        "master",
    )
    assert found.pushed_at == "2026-12-20T09:00:00Z"

"""Project to repository mapping on invented organisations."""

from __future__ import annotations

import json
import random

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.facts import RepoFacts, fetch_repositories, repo_in_link, with_roots
from gsoc_trackr.repo.mapping import Link, Mapper, Project, in_test_set, true_links
from gsoc_trackr.text import Corpus, cosine, words


def facts(name, description="", language="Python", stars=10, owner_kind="Organization", parent=None):
    return RepoFacts(name, owner_kind, parent, description, (), language, {}, stars, 1, "2020-01-01", None,
                     False, "MIT")  # fmt: skip


@pytest.mark.parametrize(
    ("url", "repo"),
    [
        ("https://github.com/a/b/pull/3", "a/b"),
        ("https://www.github.com/a/b.git", "a/b"),
        ("https://github.com/a/b/commits?author=x", "a/b"),
        ("https://github.com/orgs/a/projects/5", None),
        ("https://github.com/a", None),
        ("https://github.com/open-source/sponsors", None),
        ("https://gist.github.com/a/123", None),
        ("https://github.com.evil.test/a/b", None),
        ("https://github.com/a/b%22%20x", None),
        (None, None),
    ],
)
def test_repo_in_link(url, repo):
    assert repo_in_link(url) == repo


def test_words_split_names():
    assert {"postgis", "raster", "libfuzzer", "fuzzer"} <= set(words("PostGIS_raster libFuzzer"))
    assert words("the use of") == []
    corpus = Corpus(["alpha beta", "alpha gamma"])
    assert cosine(corpus.vector("beta"), corpus.vector("beta")) == pytest.approx(1)
    assert corpus.idf("beta") > corpus.idf("alpha")


def test_links_are_cleaned():
    p = [Project(str(i), "org:a", 2024, "t", "", ()) for i in range(5)]
    roots = {
        "me/fork": facts("Up/Stream"),
        "me/report": facts("me/report", owner_kind="User"),
        "dev/tool": facts("dev/tool", owner_kind="User"),
        "gone/gone": None,
    }
    names = ["me/fork", "me/report", "Dev/Tool", "dev/tool", "gone/gone"]
    links, dropped = true_links(zip(p, names, strict=True), roots)
    assert [link.repo for link in links] == ["up/stream", "dev/tool", "dev/tool"]
    assert dropped == {"repository no longer public": 1, "personal repository linked once": 1}


@pytest.fixture
def umbrella():
    topics = {"router": "packet routing daemon", "editor": "text editor plugins", "viewer": "image viewer"}
    repos = [facts(f"umb/{name}", text) for name, text in topics.items()]
    rng = random.Random(5)
    links = []
    for i in range(60):
        name = rng.choice(["router", "router", "editor", "viewer"])
        title = f"Better {name}" if rng.random() < 0.5 else "Rework of internals"
        project = Project(f"p{i}", "org:umb", 2024, title, topics[name], ())
        links.append(Link(project, f"umb/{name}"))
    return Mapper({"org:umb": links}, {"org:umb": repos})


def test_baselines(umbrella):
    project = Project("new", "org:umb", 2025, "Faster editor", "", ())
    assert umbrella.most_linked(project)[0] == "umb/router"
    assert umbrella.named_in_title(project)[0] == "umb/editor"
    assert umbrella.named_in_title(Project("x", "org:umb", 2025, "Other", "", ()))[0] == "umb/router"


def test_fitted_model_reads_the_summary(umbrella):
    mapper = umbrella.fit()
    guesses = mapper.rank(Project("new", "org:umb", 2025, "Rework", "a new image viewer mode", ()))
    assert guesses[0].repo == "umb/viewer"
    assert sum(g.probability for g in guesses) == pytest.approx(1)
    assert guesses[0].reasons
    assert mapper.rank(Project("x", "org:unknown", 2025, "T", "", ())) == []


def test_a_project_never_sees_its_own_link(umbrella):
    first = umbrella.links["org:umb"][0]
    others = umbrella._other_links(first.project)
    assert len(others) == 59
    assert first not in others


def test_split_is_about_a_quarter():
    share = sum(in_test_set(str(i)) for i in range(4000)) / 4000
    assert 0.22 < share < 0.28


def _node(name, parent=None):
    owner = name.split("/")[0]
    return {
        "nameWithOwner": name, "isFork": bool(parent), "isArchived": False, "description": None,
        "homepageUrl": None, "stargazerCount": 1, "diskUsage": 5, "createdAt": "2020-01-01T00:00:00Z",
        "pushedAt": None, "hasDiscussionsEnabled": False, "hasIssuesEnabled": True, "primaryLanguage": None,
        "licenseInfo": None, "owner": {"__typename": "User", "login": owner},
        "parent": {"nameWithOwner": parent} if parent else None, "languages": {"edges": []},
        "repositoryTopics": {"nodes": []}, "pullRequests": {"totalCount": 0}, "issues": {"totalCount": 0},
    }  # fmt: skip


def test_forks_are_followed_to_the_root():
    graph = {"a/x": _node("a/x", "b/x"), "b/x": _node("b/x", "c/x"), "c/x": _node("c/x")}

    def transport(method, url, headers, body, timeout):
        variables = json.loads(body)["variables"]
        names = [f"{variables[f'o{i}']}/{variables[f'n{i}']}" for i in range(len(variables) // 2)]
        errors = [{"type": "NOT_FOUND", "message": "no"} for n in names if n not in graph]
        data = {f"r{i}": graph.get(n) for i, n in enumerate(names)}
        return RawResponse(200, {}, json.dumps({"data": data, "errors": errors}).encode())

    client = Client(token="t0ken", transport=transport)  # noqa: S106
    assert fetch_repositories(client, ["none/none"]) == {"none/none": None}
    roots = with_roots(client, ["A/x", "none/none"])
    assert roots["a/x"].name == "c/x"
    assert roots["none/none"] is None

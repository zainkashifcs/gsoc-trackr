"""Project to repository mapping on invented organisations."""

from __future__ import annotations

import json
import random
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.facts import RepoFacts, fetch_repositories, repo_in_link, with_roots
from gsoc_trackr.repo.mapping import Link, Mapper, Project, in_test_set, true_links
from gsoc_trackr.services import subprojects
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


@pytest.mark.parametrize("slug", ["libRaster", "pyRaster", "rust-raster", "go_raster", "ras_ter"])
def test_discovery_from_an_umbrella_alias_and_explicit_clues(slug):
    mapper = Mapper({}, {"org:elsewhere": [facts(f"maps/{slug}")]})
    query = Project(
        "q",
        "org:new",
        2025,
        "Faster raster",
        "Work on Team/Widget",
        (),
        website="https://github.com/Example/Engine",
        ideas_url="https://github.com/abc/new-ideas",
    )
    found = {f.name.lower() for f in mapper.candidate_repos(query)}
    assert {f"maps/{slug.lower()}", "team/widget", "example/engine", "abc/new-ideas"} <= found


def test_calibration_is_held_out_and_tracks_missing_targets(umbrella):
    model = umbrella.fit()
    p = Project("q", "org:umb", 2025, "Editor", "text editor plugins", ())
    with pytest.raises(ValueError, match="held out"):
        model.calibrate(umbrella.links["org:umb"])
    assert model.rank(p)[0].status == "experimental"
    model.calibration = model.calibrate([Link(p, "other/absent")])
    first = model.rank(p)[0]
    assert first.confidence == pytest.approx(1 / 3)
    assert first.status == "uncertain"
    model.calibration = {i: 0.9 for i in range(5)}
    assert model.rank(p)[0].status == "confident"
    model.weights = tuple(0 for _ in model.weights)
    assert model.rank(p)[0].status == "uncertain"  # tied
    solo = Mapper({}, {"org:umb": [facts("only/one")]}, model.weights, model.calibration)
    assert solo.rank(p)[0].status == "uncertain"  # conditional probability 1 is insufficient


def test_temporal_fit_cannot_see_target_links_future_metadata_or_other_test_queries():
    harness = runpy.run_path(str(Path(__file__).parents[1] / "evaluations/mapping-2026-12/eval_mapping.py"))
    history = [
        (Project(str(i), "org:a", 2023, name, "", ()), f"old/{name}")
        for i, name in enumerate(("router", "editor", "router"))
    ]
    query = Project("q", "org:a", 2024, "Improve routing", "", ())
    future = Project("later", "org:a", 2025, "Some work", "", ())
    train = harness["temporal_model"]
    original = train(history, {}, 2024)
    poisoned = train(
        [*history, (query, "new/secret"), (future, "new/future")],
        {("org:a", 2024): ("https://github.com/new/secret", None)},
        2024,
    )
    assert original.weights == poisoned.weights
    assert original.rank(query) == poisoned.rank(query)
    assert {g.repo for g in poisoned.rank(query)} == {"old/editor", "old/router"}
    assert all(not f.stars and not f.description for f in poisoned.candidate_repos(query))


def test_unlinked_projects_do_not_contribute_to_verified_counts(monkeypatch):
    card = SimpleNamespace(id="example", name="Example", website=None, ideas_url=None)
    project = SimpleNamespace(
        id="q", title="Example/Editor", summary="", tags=(), evidence=10, year=2026, code_url=None
    )
    monkeypatch.setattr(subprojects, "find", lambda *_: card)
    monkeypatch.setattr(subprojects, "archive_page", lambda _: None)
    monkeypatch.setattr(subprojects, "linked_repositories", lambda *_: {"repositories": [], "linked": 0})
    monkeypatch.setattr(subprojects, "past_projects", lambda *_: [project])
    result = subprojects.subprojects(None, "example")
    assert result["experimental"] and "uncertain" in result["note"]
    assert result["unlinked"][0]["status"] == "experimental"
    assert result["unlinked"][0]["candidates"][0]["repo"] == "example/editor"
    assert result["linked"] == result["total"] == 0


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

"""The benchmark helpers themselves. Synthetic data only."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from gsoc_trackr.forecast.history import INCUMBENT
from gsoc_trackr.sources.calendar import forecast_as_of
from synthetic import add_year, fill

BENCHMARKS = Path(__file__).parents[1] / "benchmarks"


def load(relative):
    path = BENCHMARKS / relative
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def known(store):
    fill(store)
    replays = load("replays.py")
    return replays, replays.read(store.as_of(forecast_as_of(2018)))


def test_published_formulas(known):
    replays, _ = known
    every = (2013, 2014, 2015, 2016, 2017)
    assert replays.c1_score(every, {2017: 25}, 2017) == pytest.approx(0.85)
    assert replays.c1_score((2017,), {2017: 0}, 2017) == pytest.approx(0.08 + 0.15)
    # The archive starts in 2009, so an organisation cannot be blamed for missing 2008.
    assert replays.c1_score((2009, 2010), {}, 2010) == pytest.approx(0.4 + 0.15)
    assert replays.c4_score(every, {2016: 5, 2017: 5}, 2017) == pytest.approx(45 + 17.5)
    assert replays.c4_score((2015,), {}, 2017) == 10
    assert replays.c5_score(every, {}, 2017) == 1
    assert replays.c5_score((2012, 2014, 2017), {}, 2017) == pytest.approx((2 + 5) / 15)


@pytest.mark.parametrize("name", ["C1", "C3", "C4", "C4x", "C5", "C6"])
def test_replays_cover_every_incumbent_and_see_no_later_year(known, store, name):
    replays, before = known
    forecaster, _ = replays.REPLAYS[name]
    result = forecaster(before, 2018)
    chances = {f.org: f.probability for f in result.forecasts if f.stratum == INCUMBENT}
    last = before.history.attended(2017)
    if name == "C4":
        assert set(chances) == {
            o.org
            for o in before.history.orgs
            if o.org in last and len({*range(2013, 2018)} & {*o.years}) >= 3
        }
    else:
        assert set(chances) == last
    assert all(0 < p < 1 for p in chances.values())
    source = store.add_source(url="https://f.test", kind="t", observed_at="2026-12-25", body=b"f")
    for i in range(60):
        add_year(store, source, f"org:o{i:03d}", 2018, 99)
    again = replays.read(store.as_of(forecast_as_of(2018)))
    assert forecaster(again, 2018) == result


def test_boosted_replay_runs_when_scikit_learn_is_there(known):
    pytest.importorskip("sklearn")
    replays, before = known
    result = replays.REPLAYS["C2b"][0](before, 2018)
    assert before.history.attended(2017) <= {f.org for f in result.forecasts}


@pytest.mark.parametrize(
    "text",
    [
        "I'd like to work on this",
        "Hi, can I take this issue?",
        "I am working on it, PR soon",
        "/assign",
        "Could you assign this to me?",
        "I will pick this up tomorrow",
        "Is it okay if I work on this?",
        "@someone go ahead, it is yours",
        "take",
    ],
)
def test_claims_are_recognised(text):
    assert load("check_issue.py").CLAIM.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "This still happens on 3.2",
        "The patch works on Linux",
        "We should document the flag",
        "When I try this on Linux, it crashes.",
        "We handle UTF-8 in parser.py already.",
        "Could someone take a look at this bug?",
        "I will not take this",
        "```\nI will take this\n```",
        "<!-- I will take this -->",
    ],
)
def test_other_comments_are_not_claims(text):
    module = load("check_issue.py")
    assert not module.CLAIM.search(module.said(text))


def test_issue_check_reads_state_links_and_claims(monkeypatch):
    module = load("check_issue.py")
    now = datetime(2026, 12, 26, tzinfo=UTC)
    issue = {"title": "T", "state": "open", "locked": False, "assignees": []}
    pull = {"pull_request": {}, "state": "open", "html_url": "https://x/pull/9"}
    link = {"event": "cross-referenced", "source": {"issue": pull}}

    def comment(day, body, name):
        return {"created_at": f"{day}T00:00:00Z", "body": body, "html_url": f"https://x/{name}", "user": {}}

    comments = [
        comment("2026-12-01", "I'll take this", "c1"),
        comment("2026-01-01", "I'll take this", "c2"),
        comment("2026-12-02", "> I'll take this\nno", "c3"),
    ]

    def get(path):
        body = path.split("?")[0]
        return (
            [link] if body.endswith("/timeline") else comments if body.endswith("/comments") else issue
        ), {}

    monkeypatch.setattr(module, "get", get)
    result = module.check("a/b#1", now)
    assert result["reasons"] == ["open pull request https://x/pull/9", "claimed in https://x/c1"]
    comments.append(comment("2026-12-03", "I do not have time to work on this anymore.", "c4"))
    assert module.check("a/b#1", now)["reasons"] == ["open pull request https://x/pull/9"]
    link |= {"event": "connected", "source": None}
    assert module.check("a/b#1", now)["reasons"] == ["a pull request is linked to it"]
    issue["assignees"] = [{}]
    assert module.check("a/b#1", now)["reasons"] == ["assigned"]
    assert not module.check("nonsense", now)["free"]


def test_the_issue_check_waits_for_the_quota(monkeypatch):
    import io
    import urllib.error

    module = load("check_issue.py")
    limit = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "100"}
    replies = [urllib.error.HTTPError("u", 403, "", limit, None), io.BytesIO(b"[1]")]
    replies[1].headers = {}
    waited = []

    def open_url(request, timeout):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(module.urllib.request, "urlopen", open_url)
    monkeypatch.setattr(module.time, "time", lambda: 40.0)
    monkeypatch.setattr(module.time, "sleep", waited.append)
    assert module.get("/x")[0] == [1]
    assert waited == [65.0]
    replies.append(urllib.error.HTTPError("u", 404, "", {}, None))
    with pytest.raises(urllib.error.HTTPError):
        module.get("/x")


def test_the_forecast_run_scores_everything_and_keeps_every_result(store, tmp_path, monkeypatch):
    from gsoc_trackr.forecast import models

    monkeypatch.setattr(models, "PENALTIES", (3.0,))
    monkeypatch.setattr(models, "HALF_LIVES", (6.0,))
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    fill(store, years=range(2009, 2024))
    runner = load("run_forecast.py")
    everything = store.as_of("2100-01-01")
    same = {org: org for org in everything.subjects("participated")}
    archive = {t: runner.Past(store.as_of(forecast_as_of(t)), everything, same) for t in (2021, 2022, 2023)}
    found = runner.evaluate(archive, ("C1", "C6"))
    assert set(found["tools"]) == {"C1", "C6"}
    assert found["hold_out"][INCUMBENT]["years"] == [2022, 2023]
    assert set(found["tools"]["C1"]) == {INCUMBENT}
    assert set(found["tools"]["C6"]) == {INCUMBENT, "dormant", "all"}
    ours = found["strata"][INCUMBENT]["models"][runner.TRACKR]
    order, chances = found["tools"]["C1"][INCUMBENT], found["tools"]["C6"][INCUMBENT]
    assert (order["judged_by"], chances["judged_by"]) == ("auc", "brier")
    assert order["brier"]["radar"] == chances["brier"]["radar"] == pytest.approx(ours["brier"])
    assert order["share_of_organisations_covered"] == [1, 1, 1]
    gap = order["auc"]["radar"] - order["auc"]["other"]
    assert order["auc_difference"]["mean"] == pytest.approx(-gap)
    assert order["claim_rule_met"] == (order["auc_difference"]["high"] < 0 and gap >= 0.01)
    assert {"mean", "low", "high", "truth", "inside"} <= set(found["retention_range"][0])
    monkeypatch.setattr(runner.ledger, "RESULTS", tmp_path)
    assert runner.looks_before() == 0
    runner.ledger.record("themes", {"x": 1}, note="other", targets=[2022])
    path = runner.ledger.record("forecast", {"x": 1}, note="first", targets=[2022])
    assert path.exists()
    assert runner.looks_before() == 1


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    path = BENCHMARKS.parent / "tools" / "freeze.py"
    spec = importlib.util.spec_from_file_location("freeze_copy", path)
    freeze = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(freeze)
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    (tmp_path / "benchmarks" / "a.md").write_text("one")
    (tmp_path / "benchmarks" / "results" / "r.json").write_text("{}")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setattr(freeze, "ROOT", tmp_path)
    monkeypatch.setattr(freeze, "FREEZE", tmp_path / "benchmarks" / "FREEZE.json")
    monkeypatch.setattr(freeze, "AMENDMENTS", tmp_path / "benchmarks" / "AMENDMENTS.md")
    assert freeze.main(["write"]) == 0
    return freeze, tmp_path / "benchmarks"


def test_a_change_needs_an_amendment_for_that_file(frozen):
    freeze, folder = frozen
    assert freeze.main(["write"]) == 2
    assert freeze.main(["check"]) == 0
    old = freeze.digest(folder / "a.md")
    (folder / "a.md").write_text("two")
    (folder / "new.py").write_text("x = 1")
    assert set(freeze.unexplained()) == {"benchmarks/a.md", "benchmarks/new.py"}
    # A hash alone explains nothing, and neither does an entry for another file.
    new = freeze.digest(folder / "a.md")
    line = f"AMEND 2026-12-27 benchmarks/b.md {old} -> {new} | seen: none | reason: typo\n"
    (folder / "AMENDMENTS.md").write_text(f"{new}\n{line}")
    assert freeze.main(["check"]) == 1
    assert freeze.main(["amend", "--seen", " ", "--reason", "typo"]) == 2
    assert freeze.main(["amend", "--seen", "forecast v1", "--reason", "typo | more"]) == 0
    assert freeze.main(["check"]) == 0
    assert freeze.amended() == ["benchmarks/a.md", "benchmarks/new.py"]
    (folder / "a.md").write_text("three")
    (folder / "new.py").unlink()
    assert freeze.unexplained()["benchmarks/new.py"][1] == freeze.ABSENT
    assert freeze.main(["amend", "--seen", "all", "--reason", "gone"]) == 0
    assert freeze.main(["check"]) == 0


def test_results_are_not_frozen_and_the_package_is(frozen):
    freeze, folder = frozen
    (folder / "results" / "r.json").write_text("{1}")
    assert freeze.main(["check"]) == 0
    spec = importlib.util.spec_from_file_location("freeze_real", BENCHMARKS.parent / "tools" / "freeze.py")
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    files = real.covered()
    package = {f"src/gsoc_trackr/{p.relative_to(BENCHMARKS.parent / 'src' / 'gsoc_trackr').as_posix()}"
               for p in (BENCHMARKS.parent / "src" / "gsoc_trackr").rglob("*.py")}  # fmt: skip
    assert package <= files.keys()
    assert {
        "uv.lock",
        "benchmarks/PROTOCOL.md",
        "tools/freeze.py",
        "src/gsoc_trackr/data/skill/SKILL.md",
    } <= files.keys()

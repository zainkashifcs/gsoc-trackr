"""The runners for mapping and repository measurements, on invented data."""

from __future__ import annotations

import importlib.util
import json
import sys
import urllib.error
from pathlib import Path

import pytest

from gsoc_trackr.repo.facts import RepoFacts
from gsoc_trackr.repo.mapping import Mapper, Project, in_test_set
from gsoc_trackr.repo.model import PullRequest, Response
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.sources.archive import RawPage, build_year, import_years

BENCHMARKS = Path(__file__).parents[1] / "benchmarks"


def load(name, monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    spec = importlib.util.spec_from_file_location(name.removesuffix(".py"), BENCHMARKS / name)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def facts(name, owner_kind="Organization"):
    return RepoFacts(name, owner_kind, None, "", (), "C", {}, 1, 1, "2020-01-01", None, False, None)


def test_mapping_never_shows_a_hidden_link(monkeypatch):
    runner = load("run_mapping.py", monkeypatch)
    ids = [f"p{i}" for i in range(80)]
    hidden_ids = {i for i in ids if in_test_set(i)}
    assert 5 < len(hidden_ids) < 40
    names = ["acme/engine", "acme/parser"]
    pairs = [
        (Project(i, "org:a", 2024, f"work on {names[n % 2][5:]}", "", ()), names[n % 2])
        for n, i in enumerate(ids)
    ]
    # A personal repository that only one known project links to must not become a candidate
    # because a hidden project also links to it.
    shown, secret = next(i for i in ids if i not in hidden_ids), next(iter(hidden_ids))
    pairs += [(Project(i, "org:b", 2024, "t", "", ()), "dev/tool") for i in (f"{shown}", f"{secret}")]
    roots = {n: facts(n) for n in names} | {"dev/tool": facts("dev/tool", "User")}
    known, hidden, _ = runner.split(pairs, roots)
    assert not {link.project.id for link in known} & hidden_ids
    assert "dev/tool" not in {link.repo for link in known}
    assert "dev/tool" in {link.repo for link in hidden}

    chosen = runner.candidates_for(known, roots, {"acme": [facts("acme/extra")]})
    assert [f.name for f in chosen["org:a"]] == ["acme/engine", "acme/extra", "acme/parser"]
    links = {"org:a": [link for link in known if link.project.org == "org:a"]}
    rows = runner.score(Mapper(links, chosen).fit(), hidden)
    result = runner.summarise(rows)
    assert result["top1"]["M1"] > 0.8
    assert result["not_among_candidates"] == pytest.approx(1 / len(rows))
    assert result["top1_gain_over_M1"]["low"] <= result["top1_gain_over_M1"]["mean"] + 1e-9
    assert not result["claim_rule_met"]


def test_the_interval_follows_organisations_not_projects(monkeypatch):
    runner = load("run_mapping.py", monkeypatch)

    def row(org, ours, theirs):
        return {"org": org, "top1": {"radar": ours, "M1": theirs}}

    one_big_winner = [row("a", True, False)] * 50 + [row(o, False, False) for o in "bcdef"]
    assert runner.interval(one_big_winner, "M1")[0] == 0
    all_win = [row(o, True, False) for o in "abcdef"]
    assert runner.interval(all_win, "M1") == [1, 1]


def archived(home, years):
    """An archive in which every organisation has one project a year. Each year: slug to its topics and the project."""

    def page(year, kind, data):
        address = f"https://archive.test/{year}/{kind}"
        return RawPage(address, json.dumps(data).encode(), "2026-12-25T00:00:00Z")

    trackr = Trackr(home)
    built = []
    for year, orgs in years.items():
        rows = [
            {"slug": s, "name": s, "website_url": f"https://{s}.org", "topic_tags": t}
            for s, (t, _, _) in orgs.items()
        ]
        work = [
            {"id": f"{s}{year}", "organization_slug": s, "title": title, "topic_tags": tags}
            for s, (_, title, tags) in orgs.items()
        ]
        built.append(build_year(year, page(year, "orgs", rows), page(year, "projects", work)))
    import_years(trackr.store, built, overrides={})
    trackr.close()


def test_interests_are_matched_with_what_was_known_the_year_before(monkeypatch, tmp_path):
    runner = load("run_interests.py", monkeypatch)
    before = {
        "atlas": (["maps"], "Faster joins", ["database"]),
        "lab": (["chemistry"], "Molecule viewer", ["chemistry"]),
    }
    after = {
        "atlas": (["spreadsheets"], "Tiles", ["maps"]),
        "lab": (["maps"], "Molecule maps", []),
        "new": (["maps"], "Globe", ["maps"]),
    }
    archived(tmp_path, {2023: before, 2024: after})
    known = {c.org: c for c in runner.organisations(tmp_path, 2024)}
    assert {org: c.description for org, c in known.items()} == {
        "org:atlas": "atlas maps",
        "org:lab": "lab chemistry",
    }
    assert [p.title for p in known["org:atlas"].projects] == ["Faster joins"]
    [row], left_out = runner.score(tmp_path, 2024)
    # No project of the year before was about maps, so by projects alone both share the first two places.
    assert row["places"] == {"radar": 1, "projects": 1.5, "topics": 1}
    assert left_out == {
        "organisations to choose from": 2,
        "projects of organisations without recent projects": 1,
        "projects without topics": 1,
    }


def test_the_gain_for_interests_follows_organisations(monkeypatch):
    runner = load("run_interests.py", monkeypatch)
    assert [runner.place({"a": 0.2, "b": 0.1, "c": 0.1, "d": 0.0}, org) for org in "abcd"] == [1, 2.5, 2.5, 4]

    def row(org, trackr, other):
        return {"org": org, "places": {"radar": trackr, "projects": other, "topics": other}}

    one_big_winner = [row("a", 1, 9)] * 50 + [row(o, 9, 9) for o in "bcdef"]
    assert runner.interval(one_big_winner, "projects")["low"] == 0
    assert not runner.summarise(one_big_winner)["claim_rule_met"]
    found = runner.summarise([row(o, 5, 6) for o in "abcdef"])
    assert found["gain_in_the_first_five"]["topics"] == {"mean": 1, "low": 1, "high": 1}
    assert found["among_the_first"]["10"] == {"radar": 1, "projects": 1, "topics": 1}
    assert found["claim_rule_met"]


def test_repository_runner_compares_with_a_reference(monkeypatch):
    runner = load("run_repositories.py", monkeypatch)

    def pull(number, day, first=True):
        answer = (Response(f"{day}T05:00:00Z", "m", "merge", True),)
        return PullRequest(number, f"u{number}", False, f"{day}T00:00:00Z", f"{day}T05:00:00Z", f"{day}T05:00:00Z",
                           False, "CONTRIBUTOR", "m", answer, first)  # fmt: skip

    pulls = [pull(1, "2026-05-31"), pull(2, "2026-06-01"), pull(3, "2026-12-19"), pull(4, "2026-12-20"),
             pull(5, "2026-08-01", first=False)]  # fmt: skip
    found = runner.measure(pulls, "2026-12-26T00:00:00Z")
    assert found["group"]["numbers"] == [2, 3]
    reference = {"numbers": [2], "size": 1, "merged": 2, "closed_unmerged": 0, "still_open": 0,
                 "answered_by_maintainer": 2}  # fmt: skip
    result = runner.against(found["group"], reference)
    assert result["only_radar"] == [3]
    assert not result["agree"]["size"]
    assert result["agree"]["merged"]
    alert = {"seen_at": "2026-11-07T00:00:00Z", "direction": "fell"}
    assert runner.positive_case({"lfortran/lfortran": {"alerts": [alert]}})["passed"]
    better = {**alert, "direction": "rose"}
    for alerts in ([], [better]):
        assert not runner.positive_case({"lfortran/lfortran": {"alerts": alerts}})["passed"]


def test_the_founding_runner_keeps_first_later_and_staff_apart(monkeypatch):
    runner = load("run_founding.py", monkeypatch)

    def pull(number, first, association="CONTRIBUTOR", merged=True):
        at = "2026-08-01T05:00:00Z" if merged else None
        answer = (Response(at, "m", "merge", True),) if merged else ()
        return PullRequest(number, f"u{number}", False, "2026-08-01T00:00:00Z", at, at, False, association,
                           "m" if merged else None, answer, first)  # fmt: skip

    pulls = [
        pull(1, True),
        pull(2, True, merged=False),
        pull(3, False),
        pull(4, False, "MEMBER"),
        pull(5, None),
    ]
    window = {"since": "2026-06-01", "until": "2026-12-20", "seen_at": "2026-12-26"}
    first = runner.describe(runner.newcomer_report(pulls, **window))
    assert (first["numbers"], first["merged"], first["still_open"]) == ([1, 2], 1, 1)
    assert first["median_hours_to_answer"] == 5
    assert runner.describe(runner.newcomer_report(runner.later_ones(pulls), **window))["numbers"] == [3]
    assert len({rank for rank, *_ in runner.SHORTLIST}) + len(runner.LEFT_OUT) == 15


def test_claims_against_tools_use_the_hold_out_years_only(monkeypatch):
    runner = load("claims_forecast.py", monkeypatch)

    def found(measure, ours, theirs):
        rows = [
            {"year": year, "radar": {measure: a}, "other": {measure: b}}
            for year, a, b in zip(range(2017, 2027), ours, theirs, strict=True)
        ]
        return {"judged_by": measure, "yearly": rows, "brier_difference": {"years": len(rows)}}

    # Better in the first five years only, so there is nothing to claim.
    early = runner.on_hold_out(found("brier", [0.1] * 5 + [0.2] * 5, [0.2] * 10))
    assert (early["years"], early["claim_rule_met"]) == ([2022, 2023, 2024, 2025, 2026], False)
    late = found("brier", [0.3] * 5 + [0.15, 0.16, 0.15, 0.16, 0.15], [0.2] * 10)
    assert runner.on_hold_out(late)["claim_rule_met"]
    # A larger area is better, a smaller Brier score is better.
    order = runner.on_hold_out(found("auc", [0.6] * 5 + [0.8, 0.81, 0.8, 0.81, 0.8], [0.7] * 10))
    assert order["claim_rule_met"]
    assert not order["worse_by_the_same_rule"]
    lost = runner.on_hold_out(found("auc", [0.7] * 10, [0.6] * 5 + [0.8, 0.81, 0.8, 0.81, 0.8]))
    assert lost["worse_by_the_same_rule"]
    late["brier_difference"]["years"] = 9
    with pytest.raises(ValueError, match="no chances"):
        runner.on_hold_out(late)


def test_nothing_runs_before_the_freeze(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    ledger = load("ledger.py", monkeypatch)
    monkeypatch.setattr(ledger.freeze, "FREEZE", tmp_path / "none.json")
    with pytest.raises(SystemExit, match="not frozen"):
        ledger.refuse_unless_frozen()


def test_a_changed_or_missing_run_stops_the_evaluation(monkeypatch, tmp_path):
    ledger = load("ledger.py", monkeypatch)
    monkeypatch.setattr(ledger, "RESULTS", tmp_path / "results")
    batch = tmp_path / "batch"
    for name in ("claude-A0-R1-1", "claude-A3-R1-1", "claude-A3-R1-1.set-aside-1"):
        (batch / name).mkdir(parents=True)
        (batch / name / "run.json").write_text(name)
    for name in ("claude-A0-R1-1", "claude-A3-R1-1"):
        digest = ledger.freeze.digest(batch / name / "run.json")
        ledger.note("agent-run", batch="batch", run=name, sha256=digest)
    assert len(ledger.runs_as_logged(batch)) == 2
    (batch / "claude-A3-R1-1" / "run.json").write_text("better")
    with pytest.raises(SystemExit, match="claude-A3-R1-1"):
        ledger.runs_as_logged(batch)
    (batch / "claude-A3-R1-1" / "run.json").unlink()
    with pytest.raises(SystemExit, match="claude-A3-R1-1"):
        ledger.runs_as_logged(batch)


def http_error(code):
    return urllib.error.HTTPError("u", code, "", {}, None)


def raises(problem):
    def reader(url):
        raise problem

    return reader


def answer(stance, *quotes):
    return {"stance": stance, "quotes": [{"quote": q, "url": "https://x.org/r"} for q in quotes]}


def test_policy_score_punishes_invented_quotations(monkeypatch):
    runner = load("run_policy.py", monkeypatch)
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    page = "# Rules\n\nYou **may** use [AI tools](https://x.org) for\ncode, but say so &amp; sign."
    monkeypatch.setattr(runner, "read_address", lambda url: page)
    assert runner.quoted_there("You may use AI tools for code, but say so & sign.", "https://x.org/r", {})
    assert runner.quoted_there("AI is banned.", "https://x.org/r", {}) is False
    assert runner.quoted_there("may use AI tool", "https://x.org/r", {}) is False

    ours = {t: answer("not stated") for t in runner.TOPICS}
    ours |= {"code": answer("allowed", "You may use AI tools"), "proposal": answer("banned", "AI is banned.")}
    key = {t: {"label": "not stated"} for t in runner.TOPICS} | {"code": {"label": "allowed"}}
    result = runner.compare(ours, key, {})
    assert (result["agree"], result["errors"]) == (4, 3)
    assert runner.total({"LLVM": result, "CGAL": result}, ("CGAL",))["questions"] == 5
    # The right label without any quotation behind it is a guess.
    assert not runner.compare({**ours, "code": answer("allowed")}, key, {})["topics"]["code"]["agree"]


@pytest.mark.parametrize(
    ("problem", "expected"),
    [(http_error(404), False), (http_error(503), None), (OSError(), None), (ValueError(), False)],
)
def test_a_page_that_does_not_exist_is_an_invented_source(monkeypatch, problem, expected):
    runner = load("run_policy.py", monkeypatch)
    monkeypatch.setattr(runner, "read_address", raises(problem))
    waited = []
    assert runner.read("https://x.org/r", waited.append) is expected
    assert len(waited) == (expected is None)
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    key = {t: {"label": "not stated"} for t in runner.TOPICS} | {"code": {"label": "allowed"}}
    ours = {t: answer("not stated") for t in runner.TOPICS} | {"code": answer("allowed", "You may use AI")}
    found = runner.compare(ours, key, {"https://x.org/r": expected})
    assert found["errors"] == (3 if expected is False else 1)
    assert bool(found["topics"]["code"]["address_not_reached"]) == (expected is None)


def test_a_key_with_gaps_is_refused(monkeypatch):
    runner = load("run_policy.py", monkeypatch)
    entry = {"label": "mentioned", "quote": "q", "url": "u"}
    key = {name: dict.fromkeys(runner.TOPICS, entry) for name in runner.PROJECTS}
    runner.check_key(key)
    for bad in ({"label": "mentioned without a rule"}, {"label": "allowed", "quote": ""}, {}):
        with pytest.raises(SystemExit, match="HPX, code"):
            runner.check_key({**key, "HPX": {**key["HPX"], "code": bad}})
    with pytest.raises(SystemExit, match="disclosure"):
        runner.check_key({**key, "HPX": {**key["HPX"], "disclosure": {**entry, "label": "banned"}}})


def test_other_policy_tools_are_read_in_their_own_form(monkeypatch):
    runner = load("run_policy.py", monkeypatch)
    rivals = runner.policy_rivals
    rule = "Contributors must say in the pull request which parts were written by a model"
    raw = {"policies": [{"kind": "ai", "text": rule, "source": "AGENTS.md"}, {"kind": "assignment"}]}
    told = rivals.git_into_gsoc(json.dumps(raw), "gitlab.com/a/b")
    assert told["quotes"] == [{"quote": rule, "url": "https://gitlab.com/a/b/-/blob/HEAD/AGENTS.md"}]
    scan = {"stance": "neutral", "evidence": []}
    entry = {"stance": "disclose-required", "quote": "A summary.", "quoteKind": "summary", "sourceUrl": "u"}
    listed = {"scan": scan, "recorded": {"status": "found", "entry": entry}}
    labels = rivals.ahmad_punch(json.dumps(listed), "a/b")
    assert labels["labels"] == {"code": ("allowed", "mentioned"), "disclosure": ("required",)}
    unlisted = rivals.ahmad_punch(json.dumps({**listed, "recorded": {"status": "not-listed"}}), "a/b")
    assert unlisted["labels"] == {"code": ("not stated",), "disclosure": ("not stated",)}

    key = {t: {"label": "not stated", "quote": ""} for t in runner.TOPICS}
    key |= {"disclosure": {"label": "required", "quote": f"Please note. {rule}."}}
    assert runner.passages(told, key) == {"disclosure": True}
    assert runner.passages({"files": [{"path": "x", "text": f"Rules\n{rule}!"}]}, key) == {"disclosure": True}
    assert runner.passages(labels, key) == {"disclosure": False}
    monkeypatch.setattr(runner, "read_address", lambda url: f"... {rule} ...")
    row = runner.judge_rival({**labels, "quotes": told["quotes"], "characters": 80}, key, {})
    assert row["labels"]["disclosure"]["agree"] and not row["labels"]["code"]["agree"]
    assert row["not_at_the_address"] == []
    failed = runner.judge_rival({"error": "exit 1"}, key, {})
    summary = runner.shown({"A": row, "B": failed})
    assert (summary["passages_shown"], summary["rules_in_the_key"]) == (1, 2)
    assert summary["projects_failed"] == ["B"]


def test_a_failed_policy_tool_is_reported_and_not_dropped(monkeypatch):
    runner = load("run_policy.py", monkeypatch)
    rivals = runner.policy_rivals
    tool = rivals.TOOLS["anandkaranubc/git-into-gsoc"]
    places = {"home": "gitlab.com/a/b", "github": "a/b"}
    monkeypatch.setattr(rivals, "in_box", lambda w, c, s: (0, 'note\n{"policies": []} rest'))
    assert rivals.ask(tool, places)["repository"] == "gitlab.com/a/b"
    monkeypatch.setattr(rivals, "in_box", lambda w, c, s: (1, "no quota"))
    assert "exit 1" in rivals.ask(tool, places)["error"]
    with pytest.raises(ValueError, match="address"):
        rivals.ask(tool, {"home": "a/b; rm", "github": "a/b"})


def test_speed_needs_ranges_that_do_not_overlap(monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS / "agents"))
    runner = load("run_speed.py", monkeypatch)
    rows = [{"operation": "x", "cache": "warm", "arm": arm, "exit": 0, "seconds": s}
            for arm, times in {"A3": (1, 2), "A1": (3, 4), "A2": (2, 5)}.items() for s in times]  # fmt: skip
    rows.append({"operation": "x", "cache": "warm", "arm": "A1", "exit": 1, "seconds": 0})
    found = runner.summarise(rows)["x"]["warm"]
    assert found["A1"]["verdict"] == "Radar faster"
    assert found["A1"]["failed"] == 1
    assert found["A2"]["verdict"] == "no clear difference"
    assert "--match zulip" in runner.PLAN["operations"]["participation history"]["A2"]
    assert {"A1", "A3"} <= set.intersection(*(set(c) for c in runner.PLAN["operations"].values()))


def test_operations_can_be_left_out_of_the_speed_test_by_name(monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS / "agents"))
    runner = load("run_speed.py", monkeypatch)
    everything = runner.without([])
    fewer = runner.without(["issue search in one repository"])
    assert everything.keys() - fewer.keys() == {"issue search in one repository"}
    with pytest.raises(SystemExit, match="no operation called typo"):
        runner.without(["typo"])


def test_the_other_tools_rate_is_held_against_both_readings(monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS / "agents"))
    runner = load("run_rival_rates.py", monkeypatch)
    reference = {"size": 10, "merged": 4, "closed_unmerged": 1, "still_open": 5}
    found = runner.errors({"their_merge_rate": 70.0, "true_first_timers": 6}, reference)
    assert found["absolute_error"] == pytest.approx({"of_all_opened": 0.3, "of_all_closed": 0.1})
    assert runner.errors(None, reference)["absolute_error"] == {"of_all_opened": None, "of_all_closed": None}
    report = {"repo": "a/b", "window": {}, "first_timers": {"their_merge_rate": 50.0}}
    monkeypatch.setattr(
        runner, "in_box", lambda w, c, s: (0, f"searching...\n{json.dumps(report, indent=2)}\ndone")
    )
    assert runner.census("a/b")["first_timers"] == {"their_merge_rate": 50.0}
    monkeypatch.setattr(runner, "in_box", lambda w, c, s: (1, "quota"))
    assert runner.census("a/b")["error"] == "exit 1"

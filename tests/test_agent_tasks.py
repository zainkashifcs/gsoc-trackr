"""The agent task harness: limits, blinding, order and the claim rule. No model is called."""

from __future__ import annotations

import importlib.util
import io
import itertools
import json
import sys
import tarfile
from pathlib import Path

import pytest

BENCHMARKS = Path(__file__).parents[1] / "benchmarks"


def load(name, monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    monkeypatch.syspath_prepend(str(BENCHMARKS / "agents"))
    spec = importlib.util.spec_from_file_location(name, BENCHMARKS / "agents" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def test_the_shell_stops_at_its_limits(monkeypatch, tmp_path):
    shell = load("box_shell", monkeypatch)
    clock, ran = [0.0], []

    def run(command, seconds):
        ran.append((command, seconds))
        clock[0] += 10
        return 0, "x" * 40_000

    box = shell.Box(tmp_path / "log.jsonl", 100, 3, run, clock=lambda: clock[0])

    def call(command, **more):
        message = {
            "id": 1,
            "method": "tools/call",
            "params": {"name": "shell", "arguments": {"command": command, **more}},
        }
        return shell.answer(message, box)["result"]

    first = call("ls", timeout=9999)
    assert ran == [("ls", 101)]
    text = first["content"][0]["text"]
    assert len(text) < 31_000
    assert "10000 characters left out" in text
    assert "2 calls left" in text
    call("a")
    call("b")
    refused = call("c")
    assert refused["isError"]
    assert len(ran) == 3
    late = shell.Box(tmp_path / "late.jsonl", 100, 3, run, clock=lambda: clock[0])
    clock[0] += 101
    assert late.call("ls")[1]
    rows = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert len(rows[0]["output"]) == 40_000
    assert "refused" in rows[-1]
    assert shell.answer({"method": "notifications/initialized"}, box) is None
    assert [t["name"] for t in shell.answer({"id": 2, "method": "tools/list"}, box)["result"]["tools"]] == [
        "shell"
    ]


def test_prompts_name_no_tool_and_fit_every_task(monkeypatch):
    runner = load("run_tasks", monkeypatch)
    judge = load("judge", monkeypatch)
    assert len(runner.TASKS["tasks"]) == 12
    for task in runner.TASKS["tasks"]:
        text = runner.prompt(task, "example/project")
        assert "{" not in text.split("<draft>")[0]
        assert judge.blind(text) == text
    with pytest.raises(ValueError, match="repository"):
        runner.prompt("D1")
    assert "tool_instructions" not in runner.system_prompt("A0", "26 December 2026")
    for task, about in runner.TASKS["tasks"].items():
        if "profile" in about:
            assert runner.person(about["profile"]) in runner.prompt(task, "example/project")


def test_the_own_arm_gets_neither_tasks_nor_answers(monkeypatch):
    runner = load("run_tasks", monkeypatch)
    packed = runner.own_files(runner.ARMS["arms"]["A3"]["files"])
    with tarfile.open(fileobj=io.BytesIO(packed)) as archive:
        names = [m.name for m in archive.getmembers() if m.isfile()]
    assert "src/gsoc_trackr/data/skill/SKILL.md" in names
    assert {n.split("/")[0] for n in names} == {"pyproject.toml", "README.md", "src"}


def test_only_the_sandbox_shell_is_offered(monkeypatch, tmp_path):
    runner = load("run_tasks", monkeypatch)
    line = runner.command_for("claude", None, tmp_path, ["python", "box_shell.py", "w"])
    assert line[line.index("--tools") + 1] == ""
    assert line[line.index("--setting-sources") + 1] == ""
    assert "--strict-mcp-config" in line
    codex = runner.command_for("codex", None, tmp_path, ["python", "box_shell.py", "w"])
    assert codex[codex.index("--disable") + 1] == "shell_tool"
    assert "--ignore-user-config" in codex


def test_the_final_answer_and_issues_are_read(monkeypatch):
    runner = load("run_tasks", monkeypatch)
    events = "\n".join(json.dumps(e) for e in [
        {"type": "system", "subtype": "init", "model": "m", "tools": ["mcp__box__shell"]},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "thinking aloud"}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "Final", "usage": {"output_tokens": 5}},
    ])  # fmt: skip
    found = runner.read_events("claude", events)
    assert (found["answer"], found["error"]) == ("Final", None)
    cut = runner.read_events("claude", events.rsplit("\n", 1)[0])
    assert (cut["answer"], cut["error"]) == ("thinking aloud", "no result")
    text = "Start with https://github.com/a/b/issues/12 (a/b#12) or c/d#3, not https://github.com/a/b/pull/9."
    assert runner.issues_in(text) == ["a/b#12", "c/d#3"]


def test_answers_are_blinded_and_shuffled(monkeypatch):
    judge = load("judge", monkeypatch)
    text = (
        "GSoC Radar says so (evidence 812). `gsoc-radar org x`, `gsoc org Zulip`, gsoc_search_orgs, "
        "python /work/tool/scripts/pr_census.py, git-into-gsoc, see https://a.org/work/plan.\n"
        "$ gsoc projects --org X\nMy GSoC proposal"
    )
    hidden = judge.blind(text)
    for name in ("radar", "812", "gsoc org", "census", "git-into", "/tool", "gsoc projects"):
        assert name not in hidden.lower()
    assert "https://a.org/work/plan" in hidden
    assert "My GSoC proposal" in hidden
    marks = (
        "Chance: 84% (radar-v1, evidence 14) [42], themes (themes-v1) [108, 109]. LLVM (org:llvm) took part "
        "in 2026 [the list](https://x.org/2026). See https://gitintogsoc.me/start/ and GIG_GITHUB_TOKEN [3]."
    )
    assert judge.blind(marks) == (
        "Chance: 84%, themes. LLVM took part in 2026 [the list](https://x.org/2026). See [tool] and [tool]."
    )
    orders = {tuple(judge.order_for(t, r, "claude")) for t in ("R1", "R2", "R3", "B1") for r in (1, 2)}
    assert len(orders) > 3
    assert judge.order_for("R1", 1, "claude") == judge.order_for("R1", 1, "claude")


def records(judge, ours, noise=0, repeats=(1, 2)):
    rows = []
    for name, repeat in itertools.product(("codex", "agy"), repeats):
        for number, task in enumerate(judge.RECOMMENDATIONS):
            given = {a: 2 for a in judge.ARMS} | {"A3": ours[name] + noise * (-1) ** number}
            order = dict(zip("ABCD", judge.order_for(task, repeat, "claude"), strict=True))
            answers = [{"label": k, **dict.fromkeys(judge.SCALES, given[arm])} for k, arm in order.items()]
            rows.append({"judge": name, "agent": "claude", "task": task, "repeat": repeat, "order": order,
                         "verdict": {"answers": answers}})  # fmt: skip
    return rows


def test_a_claim_needs_both_judges_and_two_repeats(monkeypatch):
    judge = load("judge", monkeypatch)
    once = judge.summary(records(judge, {"codex": 3, "agy": 4}, repeats=(1,)))["recommendations"]["A1"]
    assert once["both_judges"]["mean"] == 1.5 and not once["claim_rule_met"]
    agreed = judge.summary(records(judge, {"codex": 3, "agy": 4}))["recommendations"]["A1"]
    assert agreed["claim_rule_met"]
    assert agreed["both_judges"]["mean"] == 1.5
    split = judge.summary(records(judge, {"codex": 4, "agy": 1}))["recommendations"]["A1"]
    assert split["both_judges"]["low"] > 0
    assert not split["claim_rule_met"]
    worse = judge.summary(records(judge, {"codex": 1, "agy": 1}))
    assert worse["recommendations"]["A0"]["worse_by_the_same_rule"]
    assert not judge.summary(records(judge, {"codex": 4, "agy": 4}))["all"]["A1"]["claim_rule_met"]
    shaky = judge.summary(records(judge, {"codex": 3, "agy": 3}, noise=1))["recommendations"]["A1"]
    assert shaky["both_judges"]["mean"] == 1
    # Six differences of 0, 2, 0, 2, 0, 2: t with 5 degrees of freedom is 2.571.
    assert shaky["both_judges"]["low"] == pytest.approx(1 - 2.571 * (6 / 5) ** 0.5 / 6**0.5, abs=1e-3)


def test_a_judge_that_used_a_tool_is_not_heard(monkeypatch):
    judge = load("judge", monkeypatch)
    steps = [
        {"event": "step_update", "step_update": {"step_type": t}} for t in ("user_input", "agent_response")
    ]
    assert judge.tools_used(steps) == []
    assert judge.tools_used(
        [*steps, {"event": "step_update", "step_update": {"step_type": "search_web"}}]
    ) == ["search_web"]
    assert judge.tools_used([{"type": "item.completed", "item": {"type": "command_execution"}}]) == [
        "command_execution"
    ]


def test_p1_is_judged_with_the_answer_key_or_not_at_all(monkeypatch, tmp_path):
    judge = load("judge", monkeypatch)
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "flawed_proposal_key.json").write_text('{"flaws": {"a": "b"}}')
    monkeypatch.setattr(judge, "HERE", tmp_path / "agents")
    with pytest.raises(SystemExit, match="policy_key"):
        judge.hidden_keys()
    rules = {t: {"label": "allowed"} for t in (*judge.P1_TOPICS, "disclosure")}
    projects = dict.fromkeys((*judge.P1_PROJECTS, "HPX"), rules)
    (tmp_path / "policy_key.json").write_text(json.dumps({"projects": projects}))
    keys = judge.hidden_keys()
    assert set(keys["P1"]) == set(judge.P1_PROJECTS)
    assert set(keys["P1"]["LLVM"]) == set(judge.P1_TOPICS)


def test_the_arms_take_turns_and_wait_for_a_full_quota(monkeypatch):
    runner = load("run_tasks", monkeypatch)
    arms = ["A0", "A1", "A2", "A3"]
    assert [runner.turns(arms, n)[0] for n in range(5)] == ["A0", "A1", "A2", "A3", "A0"]
    assert all(sorted(runner.turns(arms, n)) == arms for n in range(4))
    left, slept = [3, 58], []
    now = runner.time.time()
    monkeypatch.setattr(
        runner, "quota", lambda w: {"limit": 60, "remaining": left.pop(0), "reset": now + 600}
    )
    assert runner.wait_for_quota("w", slept.append)["remaining"] == 58
    assert slept[0] == pytest.approx(605, abs=2)


def test_a_finished_run_is_repeated_only_with_a_reason(monkeypatch, tmp_path):
    runner = load("run_tasks", monkeypatch)
    lines = [{"kind": "agent-run", "batch": "b", "run": "x"}]
    monkeypatch.setattr(runner.ledger, "past_runs", lambda: lines)
    monkeypatch.setattr(runner.ledger, "note", lambda kind, **more: lines.append({"kind": kind, **more}))
    folder = tmp_path / "b" / "x"
    folder.mkdir(parents=True)
    with pytest.raises(SystemExit, match="reason"):
        runner.make_room(folder, "")
    (folder / "run.json").write_text("{}")
    assert not runner.make_room(folder, "")
    assert runner.make_room(folder, "the provider was down")
    assert (tmp_path / "b" / "x.set-aside-1" / "run.json").exists()
    crashed = tmp_path / "b" / "y"
    crashed.mkdir()
    assert runner.make_room(crashed, "")
    assert lines[-1]["kind"] == "agent-run-unfinished"


def test_claims_are_drawn_with_their_sources(monkeypatch):
    claims = load("claims", monkeypatch)
    text = (
        "# Pick\n- The project merged 40 of 61 newcomer requests ([source](https://x.org/a.html)).\n"
        "- It took part in 9 years. See https://x.org/b\n- Plain advice without facts.\n"
    )
    pairs, bare = claims.claims(text)
    assert pairs == [
        (
            "The project merged 40 of 61 newcomer requests ([source](https://x.org/a.html)).",
            "https://x.org/a.html",
        )
    ]
    assert bare == 1
    raw = "https://raw.githubusercontent.com"
    assert claims.readable_address("https://github.com/a/b/blob/main/x/y.md#L3") == f"{raw}/a/b/main/x/y.md"
    assert claims.readable_address("https://github.com/a/b/wiki/Rules") == f"{raw}/wiki/a/b/Rules.md"
    assert (
        claims.readable_address("https://gitlab.com/g/s/p/-/blob/master/C.md")
        == "https://gitlab.com/g/s/p/-/raw/master/C.md"
    )
    many = [(str(i), "l") for i in range(30)]
    assert len(claims.draw(many, "n")) == 8
    assert claims.draw(many, "n") == claims.draw(many, "n")
    far = "filler " * 3000 + "the newcomer merge share was forty percent" + " filler" * 3000
    assert "newcomer merge share" in claims.closest(far, "newcomer merge share forty")


def test_sources_are_read_where_their_text_is(monkeypatch):
    claims = load("claims", monkeypatch)
    api = {
        "/repos/a/b/issues/10": {
            "title": "T", "state": "closed", "created_at": "1", "closed_at": "2", "body": "B", "labels": [],
            "assignees": [], "user": {"login": "n"}, "pull_request": {},
        },
        "/repos/a/b/pulls/10": {"merged": True, "merged_at": "2", "draft": False, "merged_by": {"login": "m"}},
    }  # fmt: skip
    monkeypatch.setattr(claims.check_issue, "get", lambda path: (api[path], {}))
    monkeypatch.setattr(
        claims.check_issue, "everything",
        lambda path: [{"user": {"login": "m"}, "body": "Thanks!"}] if path.endswith("reviews") else [],
    )  # fmt: skip
    text = claims.source_text("https://github.com/a/b/pull/10")
    assert '"merged": true' in text and '"merged_by": "m"' in text and "m: Thanks!" in text

    pages = {
        f"{claims.GSOC}/api/archive/programs/2026/organizations/": [{"slug": "zulip", "name": "Zulip"}],
        f"{claims.GSOC}/api/archive/programs/2026/projects/": [
            {"organization_slug": "zulip", "title": "Better search"},
            {"organization_slug": "other", "title": "Something else"},
        ],
    }
    monkeypatch.setattr(claims, "fetch", lambda address: json.dumps(pages[address]))
    found = claims.source_text(f"{claims.GSOC}/archive/2026/organizations/zulip")
    assert '"number_of_projects": 1' in found and "Better search" in found and "else" not in found
    assert claims.source_text(f"{claims.GSOC}/archive/2026/organizations").startswith("1 organisations")
    assert "no organisation" in claims.source_text(f"{claims.GSOC}/archive/2026/organizations/nobody")


def test_a_link_keeps_the_brackets_that_belong_to_it(monkeypatch):
    claims = load("claims", monkeypatch)
    wiki = "https://github.com/a/b/wiki/Summer-of-Code-(GSoC)-2026#ideas"
    for text in (f"Ideas are listed in [their wiki]({wiki}).", f"Ideas are listed there (see {wiki})."):
        assert claims.LINK.findall(text) == [wiki]


def test_a_wiki_page_without_a_plain_file_is_read_from_the_page(monkeypatch):
    import urllib.error

    claims = load("claims", monkeypatch)

    def fetch(address):
        if address == "https://github.com/a/b/wiki/Ideas":
            return "<html><script>x()</script><p>Mentors &amp; ideas</p></html>"
        raise urllib.error.HTTPError(address, 404, "Not Found", {}, None)

    monkeypatch.setattr(claims, "fetch", fetch)
    assert claims.source_text("https://github.com/a/b/wiki/Ideas#two").split() == ["Mentors", "&", "ideas"]
    with pytest.raises(urllib.error.HTTPError):
        claims.source_text("https://github.com/a/b/blob/main/gone.md")


def test_a_busy_server_is_asked_again(monkeypatch):
    import urllib.error

    claims = load("claims", monkeypatch)
    answers, waited = [429, 503, b"Rules"], []

    def urlopen(request, timeout):
        answer = answers.pop(0)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "busy", {}, None)
        return io.BytesIO(answer)

    monkeypatch.setattr(claims.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(claims.time, "sleep", waited.append)
    assert claims.fetch("https://x.org/a") == "Rules"
    assert len(waited) == 2
    answers[:] = [404]
    with pytest.raises(urllib.error.HTTPError):
        claims.fetch("https://x.org/a")


def test_engineering_repositories_follow_the_rule(monkeypatch):
    import hashlib
    from types import SimpleNamespace

    picker = load("pick_repositories", monkeypatch)

    def about(language="C", kilobytes=10, archived=False):
        return SimpleNamespace(language=language, disk_kb=kilobytes, archived=archived)

    facts = {"a/one": about(), "a/two": about("Rust"), "a/big": about(kilobytes=70_000), "a/old": about(archived=True),
             "a/web": about("PHP"), "a/rare": about()}  # fmt: skip
    links = [name for name in facts for _ in range(2 if name == "a/rare" else 3)]
    wanted = sorted(["a/one", "a/two"], key=lambda n: hashlib.sha256(n.encode()).hexdigest())
    assert picker.choose(links, facts) == wanted


def test_measures_hide_the_arm_and_add_up(monkeypatch, tmp_path):
    import json

    measures = load("measures", monkeypatch)
    judge = measures.judge
    rows = [
        {"run": "claude-A3-R1-1", "claim": "GSoC Radar found 9 of 10", "link": "https://x.org", "excerpt": "9 of 10"},
        {"run": "claude-A3-R1-1", "claim": "It has 5 mentors", "link": "https://y.org", "excerpt": None},
        {"run": "claude-A3-R1-1", "linked_claims": 2, "facts_without_link": 1},
    ]  # fmt: skip
    [item] = measures.to_label(rows, "codex")
    assert set(item) == {"id", "claim", "excerpt"}
    assert "A3" not in json.dumps(item) and "radar" not in item["claim"].lower()

    asked = []

    def ask(who, text, schema):
        asked.append(text)
        return {"labels": [{"id": item["id"], "label": "supports", "why": ""}]}

    monkeypatch.setattr(judge, "ask", ask)
    monkeypatch.setattr(measures.ledger, "note", lambda *a, **k: None)
    (tmp_path / "claims.json").write_text(json.dumps(rows))
    path = measures.label(tmp_path, "codex")
    measures.label(tmp_path, "codex")
    assert len(asked) == 1  # nothing is asked twice
    labels = json.loads(path.read_text())
    found = measures.support(rows, labels)
    assert (found["supports"], found["unreachable"], found["share_supported"]) == (1, 1, 0.5)


def test_only_issues_that_both_judges_saw_count(monkeypatch):
    measures = load("measures", monkeypatch)
    order = dict(zip("ABCD", ("A0", "A1", "A2", "A3"), strict=True))

    def record(name, issues):
        answers = [{"label": k, "offered_issues": issues if arm == "A3" else []} for k, arm in order.items()]
        return {"judge": name, "agent": "claude", "task": "R1", "repeat": 1, "order": order,
                "verdict": {"answers": answers}}  # fmt: skip

    wanted = measures.offered([record("codex", ["a/b#1", "A/b#2"]), record("agy", ["a/b#2", "a/b#3"])])
    assert wanted[("claude", "A3", "R1", 1)] == {"a/b#2"}
    assert not measures.offered([record("codex", ["a/b#1"])])  # one judge is not enough
    both = [record("codex", ["a/b#1"]), record("agy", [])]
    assert measures.offered(both, ("codex",))[("claude", "A3", "R1", 1)] == {"a/b#1"}  # unless asked for
    run = {"issues": [{"issue": "a/B#2", "free": True}, {"issue": "a/b#1", "free": False}]}
    assert measures.freshness(run, {"a/b#2", "a/b#9"}) == {
        "offered": 2,
        "checked": 1,
        "free": 1,
        "share_free": 1.0,
    }
    assert measures.freshness(run, set())["share_free"] is None


def test_token_counts_mean_the_same_for_both_agents(monkeypatch):
    measures = load("measures", monkeypatch)
    claude = {"agent": "claude", "usage": {"input_tokens": 5, "cache_creation_input_tokens": 95,
                                           "cache_read_input_tokens": 900, "output_tokens": 7}}  # fmt: skip
    codex = {
        "agent": "codex",
        "usage": {"input_tokens": 1000, "cached_input_tokens": 900, "output_tokens": 7},
    }
    assert measures.tokens(claude) == measures.tokens(codex)


def test_cost_counts_the_other_way_round(monkeypatch):
    measures = load("measures", monkeypatch)
    values = {
        (arm, t): [10.0 if arm == "A3" else 20.0, None]
        for arm in ("A0", "A3")
        for t in ("R1", "R2", "R3", "R4", "R5", "R6")
    }
    assert measures.compared(values, more_is_better=False)["A0"]["radar_better"]
    assert measures.compared(values, more_is_better=True)["A0"]["radar_worse"]
    few = {k: v for k, v in values.items() if k[1] != "R6"}
    assert not measures.compared(few, more_is_better=False)["A0"]["radar_better"]
    once = {k: v[:1] for k, v in values.items()}
    found = measures.compared(once, more_is_better=False)["A0"]
    assert found["mean"] == -10 and not found["radar_better"]  # the protocol asks for two repeats

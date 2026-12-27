"""Services, CLI and MCP server over a made-up archive."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest

from gsoc_trackr import render
from gsoc_trackr.cli import main
from gsoc_trackr.forecast import models
from gsoc_trackr.mcp.server import INSTRUCTIONS, Server, talk
from gsoc_trackr.services import evidence, organisations
from gsoc_trackr.services.catalogue import COMMANDS
from gsoc_trackr.services.context import NeedsTokenError, Trackr, TrackrError
from gsoc_trackr.text import count
from synthetic import fill

NAMES = {"org:o001": "The Penguin Foundation", "org:o002": "Penguin Tools"}


@pytest.fixture
def trackr(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "PENALTIES", (3.0,))
    monkeypatch.setattr(models, "HALF_LIVES", (6.0,))
    for name in ("GSOC_TRACKR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    made = Trackr(tmp_path / "home", now="2026-12-26")
    store = made.store
    # The synthetic writer gives only a year, so add the fields the real archive has.
    original = store.add_evidence

    def complete(**row):
        if row["predicate"] == "participated":
            org = row["subject"]
            base = {"name": NAMES.get(org, org), "archive_key": org, "website": None, "ideas_url": None,
                    "categories": [], "tech_tags": [], "topic_tags": ["graphs"] if org in NAMES else []}  # fmt: skip
            row["value"] = {**base, **row["value"]}
        return original(**row)

    monkeypatch.setattr(store, "add_evidence", complete)
    fill(store, years=range(2009, 2027), pool=30)
    yield made
    made.close()


def test_forecast_is_stored_once_and_traceable(trackr):
    first = organisations.forecast(trackr, limit=5)
    rows = trackr.store.count("evidence")
    second = organisations.forecast(trackr, limit=5)
    assert first == second
    assert trackr.store.count("evidence") == rows
    chances = [o["probability"] for o in first["organisations"]]
    assert chances == sorted(chances, reverse=True)
    assert all(o["low"] <= o["probability"] <= o["high"] for o in first["organisations"])
    source = evidence.lookup(trackr, first["evidence"])
    assert source["dated_by"] == "derived"
    assert "rows" in source["computed_from"]


def test_answers_carry_public_addresses_and_not_only_ids(trackr):
    last = organisations.find(trackr, "o001").years[-1]
    page = f"https://summerofcode.withgoogle.com/archive/{last}/organizations/org:o001"
    named = organisations.forecast(trackr, ("o001",))
    assert named["organisations"][0]["archive_url"] == page
    assert f"Record: {page}" in render.forecast(named)
    listed = render.forecast(organisations.forecast(trackr, limit=5))
    assert "https://summerofcode.withgoogle.com/archive" in listed
    assert page not in listed
    assert "on this computer only" in INSTRUCTIONS


def test_one_is_not_plural():
    assert count(1, "person", "people") == "1 person"
    assert count(3, "person", "people") == "3 people"
    assert count(1, "year") == "1 year"
    assert count(0, "link") == "0 links"


def test_find_needs_a_clear_answer(trackr):
    assert organisations.find(trackr, "penguin foundation").id == "o001"
    assert organisations.find(trackr, "o002").name == "Penguin Tools"
    with pytest.raises(TrackrError, match="matches 2"):
        organisations.find(trackr, "peng")
    with pytest.raises(TrackrError, match="No organisation"):
        organisations.find(trackr, "walrus")


def test_the_name_of_a_project_leads_to_its_organisation(tmp_path, monkeypatch):
    trackr = Trackr(tmp_path)
    cards = {"org:ice": organisations.OrgCard("ice", "Ice Group", ("Ice Group",), (2026,), {}, {2026: "ice"}, None,
             None, (), (), (), ())}  # fmt: skip
    monkeypatch.setattr(organisations, "cards_of", lambda trackr: cards)
    titles = ["Faster FROZ", "FROZ on GPUs", "Docs for FROZ", "Another tool"]
    rows = [SimpleNamespace(subject="org:ice", value={"title": title}) for title in titles]
    monkeypatch.setattr(Trackr, "view", SimpleNamespace(select=lambda *_, **__: rows))
    with pytest.raises(TrackrError, match=r"stands in 3 project titles of Ice Group\. Use ice\."):
        organisations.find(trackr, "froz")
    with pytest.raises(TrackrError, match=r"2009 and 2026\.$"):
        organisations.find(trackr, "tool")


def test_a_whole_word_comes_before_a_letter_inside_other_names(trackr, monkeypatch):
    def card(org, name):
        return organisations.OrgCard(org, name, (name,), (2026,), {}, {2026: org}, None, None, (), (), (), ())

    names = {"r": "R Project for Statistical Computing", "server": "Server Tools", "terra": "Terra"}
    cards = {f"org:{org}": card(org, name) for org, name in names.items()}
    monkeypatch.setattr(organisations, "cards_of", lambda trackr: cards)
    assert organisations.find(trackr, "R project").id == "r"
    assert organisations.find(trackr, "terr").id == "terra"


def test_repository_commands_ask_for_a_token(trackr):
    command = next(c for c in COMMANDS if c.name == "repo")
    with pytest.raises(NeedsTokenError, match="without any scopes"):
        command.run(trackr, {"repo": "a/b"})


def test_token_is_not_shown(tmp_path):
    assert "secret" not in repr(Trackr(tmp_path, token="secret"))  # noqa: S106


def ask(server, *messages):
    out = io.StringIO()
    talk(server, [m if isinstance(m, str) else json.dumps({"jsonrpc": "2.0", **m}) for m in messages], out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_mcp_session(trackr):
    hello, listed, called, bad, unknown = ask(
        Server(trackr),
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call",
         "params": {"name": "gsoc_forecast", "arguments": {"names": ["penguin tools"]}}},
        {"id": 4, "method": "tools/call", "params": {"name": "gsoc_forecast", "arguments": {"limit": "3"}}},
        {"id": 5, "method": "resources/list"},
    )  # fmt: skip
    assert hello["result"]["protocolVersion"] == "2025-06-18"
    tools = {t["name"]: t for t in listed["result"]["tools"]}
    assert tools["gsoc_repo"]["inputSchema"]["required"] == ["repo"]
    assert all(not t["annotations"]["destructiveHint"] for t in tools.values())
    assert "Penguin Tools" in called["result"]["content"][0]["text"]
    assert bad["error"]["code"] == -32602
    assert unknown["error"]["code"] == -32601


def test_mcp_survives_nonsense_and_reports_tool_errors(trackr):
    broken, invalid, failed = ask(
        Server(trackr),
        "{not json",
        "[]",
        {"id": 1, "method": "tools/call", "params": {"name": "gsoc_org", "arguments": {"name": "walrus"}}},
    )
    assert (broken["error"]["code"], invalid["error"]["code"]) == (-32700, -32600)
    assert failed["result"]["isError"]


def test_cli_prints_text_json_and_errors(trackr, capsys):
    home = ["--home", str(trackr.home)]
    assert main([*home, "org", "o001"]) == 0
    assert "Penguin Foundation" in capsys.readouterr().out
    assert main([*home, "orgs", "graphs", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 2
    assert main([*home, "org", "walrus"]) == 1
    assert "No organisation" in capsys.readouterr().err


def test_every_command_names_a_real_function_and_renderer():
    from importlib import import_module

    for command in COMMANDS:
        module, _, name = command.target.partition(":")
        function = getattr(import_module(f"gsoc_trackr.services.{module}"), name)
        accepted = set(
            function.__code__.co_varnames[
                : function.__code__.co_argcount + function.__code__.co_kwonlyargcount
            ]
        )
        assert {a.name for a in command.arguments} <= accepted, command.name
        module, _, name = command.renderer.rpartition(":")
        assert callable(getattr(import_module(f"gsoc_trackr.{module or 'render'}"), name))

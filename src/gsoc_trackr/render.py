"""Compact text for people and agents. ``--json`` gives the full structure instead."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from contextvars import ContextVar
from importlib import import_module
from inspect import signature
from typing import TYPE_CHECKING, Any

from gsoc_trackr.repo.contact import when_to_write
from gsoc_trackr.repo.policy import NOT_JUDGED
from gsoc_trackr.text import count
from gsoc_trackr.ui import Terminal, format_table, one_line, sanitize_quote, strip_controls

if TYPE_CHECKING:
    from gsoc_trackr.services.catalogue import Command

DETAILS = ("summary", "full")
_TABLE_WIDTH: ContextVar[int | None] = ContextVar("table_width", default=None)


def render_result(
    command: Command, data: dict[str, Any], *, detail: str = "summary", terminal: Terminal | None = None
) -> str:
    """Render plain agent text or present the same result for a terminal."""
    module, _, name = command.renderer.rpartition(":")
    renderer = getattr(import_module(f"gsoc_trackr.{module or 'render'}"), name)
    width = _TABLE_WIDTH.set(terminal.columns if terminal and terminal.interactive else None)
    try:
        text = renderer(data, detail=detail) if "detail" in signature(renderer).parameters else renderer(data)
    finally:
        _TABLE_WIDTH.reset(width)
    return terminal.present(text) if terminal else strip_controls(text)


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{100 * value:.0f}%"


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    return format_table(headers, rows, _TABLE_WIDTH.get())


def _range(row: dict[str, Any]) -> str:
    return f"{percent(row['low'])}-{percent(row['high'])}"


def basis(found: dict[str, Any] | None) -> str:
    """The measured return rate behind a chance."""
    if not found:
        return "no earlier organisation had a similar record"
    return (
        f"of {count(found['cases'], 'earlier case')} with {found['record']},"
        f" {percent(found['share'])} took part the next year"
    )


def trial(rows: Iterable[dict[str, Any]]) -> str:
    shown = "; ".join(
        f"of {r['forecasts']} forecasts from {percent(r['from'])} to {percent(r['to'])},"
        f" {percent(r['came_true'])} came true"
        for r in rows
    )
    return f"Tested on 2017 to 2026, each year forecast from the years before it: {shown}."


def news(found: dict[str, Any], *, ids: bool = True, detail: str = "full") -> list[str]:
    """What the organisation says about the coming year: what speaks against it first, at most four lines."""
    year = found["year"]
    if not found["read"] and not found["said"]:
        return [f"About {year}: its ideas page could not be read. Look at it yourself."]
    lines = [f"Page for {year}: {url}" for url in found["pages"][:1]]
    for s in found["said"][: (3 if detail == "full" else 1)]:
        label = "" if s["about"] == "mention" else f", {s['about']}"
        lines.append(
            f"About {year}{label}: {sanitize_quote(s['quote'], 300 if detail == 'full' else 100)}"
            f" {one_line(s['url'])} ({s['at']})"
            + (f" [{s['evidence']}]" if ids else "")
        )
    return lines or [f"About {year}: nothing yet on {', '.join(found['read'][:2])}"]


def forecast(data: dict[str, Any], *, detail: str = "full") -> str:
    rows = [(percent(o["probability"]), _range(o), o["name"], o["why"]) for o in data["organisations"]]
    lines = [
        f"Chance of taking part in GSoC {data['target_year']} ({data['model']}, evidence {data['evidence']})",
        table(("chance", "range", "organisation", "record"), rows),
    ]
    if data["total"] > len(rows):
        lines.append(f"{data['offset'] + 1}-{data['offset'] + len(rows)} of {data['total']}")
    if data["retention"]:
        mean, low, high = data["retention"]
        lines.append(
            f"Expected share of last year's organisations returning: {percent(mean)} ({percent(low)}-{percent(high)})"
        )
    if data["named"]:
        for o in data["organisations"]:
            lines.append(f"{o['name']}: {basis(o['basis'])}. Record: {o['archive_url'] or data['archive']}")
            lines += [f"  {line}" for line in news(o["coming"], detail=detail)]
    else:
        lines.append(f"Records: {data['archive']}. Name an organisation to get the address of its page.")
    if detail == "summary":
        return "\n".join([*lines, "Chances describe organisation participation."])
    return "\n".join([*lines, trial(data["test"]), data["note"]])


def organisations(data: dict[str, Any]) -> str:
    rows = [
        (o["id"], o["name"], o["last_year"], o["years"], o["projects_last_year"], ", ".join(o["tech"]))
        for o in data["organisations"]
    ]
    shown = table(("id", "name", "last", "years", "projects", "tech"), rows)
    return f"{shown}\n{data['offset'] + len(rows)} of {data['total']}"


def organisation(data: dict[str, Any], *, detail: str = "full") -> str:
    projects = ", ".join(f"{y}: {n}" for y, n in list(data["projects"].items())[-6:])
    lines = [
        f"{data['name']} ({data['id']})",
        f"Next year: {percent(data['probability'])} ({_range(data)}), {data['state']}. {data['why']}",
        f"Basis: {basis(data['basis'])}." + (f" {trial(data['test'])}" if detail == "full" else ""),
        *news(data["coming"], detail=detail),
        f"Projects: {projects or 'no counts'}",
        f"Tech: {', '.join(data['tech'])}. Topics: {', '.join(data['topics'])}",
        f"Ideas page: {data['ideas_url'] or 'none on record'}",
        f"Archive: {data['archive_url'] or 'none'}",
    ]
    if data["also_known_as"]:
        lines.insert(1, f"Also known as: {'; '.join(data['also_known_as'])}")
    if data["projects_last_year"]:
        lines.append("Latest projects:")
        lines += [
            f"  [{p['evidence']}] {sanitize_quote(p['title'])} {one_line(p['url'] or '')}".rstrip()
            for p in data["projects_last_year"][: (15 if detail == "full" else 3)]
        ]
    return "\n".join(lines)


def themes(data: dict[str, Any]) -> str:
    lines = [f"{data['name']}: themes ({data['model']})"]
    lines += [f"  {percent(t['probability']):>4}  {t['theme']}" for t in data["next_year"]] or [
        "  no recent projects"
    ]
    lines += [f"{year}: {', '.join(names)}" for year, names in data["past"].items()]
    lines.append(
        "Read from the titles and summaries of its archived projects."
        + (f" Latest: {data['archive_url']}" if data["archive_url"] else "")
    )
    return "\n".join(lines)


def _rate(value: dict[str, float] | None) -> str:
    if value is None:
        return "not known yet"
    return f"{percent(value['estimate'])} ({percent(value['low'])}-{percent(value['high'])})"


def _half(days: float | None, what: str) -> str:
    """The median in words. Pull requests that still wait count too, so it is not how long a merge takes."""
    if days is None:
        return f"fewer than half were {what} in the time that was read"
    return f"half of all were {what} by day {days:g}"


def merged_count(new: dict[str, Any]) -> str:
    by_hand = new.get("merged_by_hand")
    return f"{new['merged']} merged" + (f" ({by_hand} of them by hand)" if by_hand else "")


def _load(load: dict[str, Any]) -> list[str]:
    """Who merges and answers. Without the merges where they are not known."""
    begin = f"All pull requests since {load['since']}: {load['opened']} opened,"
    people, each = load["people_answering"], load["newcomers_per_person_answering"]
    answers = f"{people} answered first, {each} newcomers each" if people else "no maintainer answered"
    if load["merged"] is None:
        return [f"{begin} {load['open_now']} open now", f"  {answers}"]
    return [
        f"{begin} {load['merged']} merged, {load['closed_unmerged']} closed, {load['open_now']} open now",
        f"  {count(load['people_merging'], 'person', 'people')} merged (as if {load['effective_people_merging']} shared"
        f" it equally), top one {percent(load['share_of_top_merger'])}; {answers}",
    ]


def health(data: dict[str, Any], *, detail: str = "full") -> str:
    new = data["newcomers"]
    lines = [
        f"{data['repository']}"
        + (f" [{data['label']}]" if data["label"] else "")
        + (f", default branch {data['default_branch']}" if data["default_branch"] else "")
        + f", read {data['read_at']}",
        f"First pull requests {data['window'][0]} to {data['window'][1]}: {new['first_pull_requests']} opened,"
        f" {merged_count(new)}, {new['closed_unmerged']} closed unmerged, {new['still_open']} still open,"
        f" {new['answered_by_maintainer']} answered by a maintainer",
        f"  answered within 7 days: {_rate(new['answered_within_7_days'])},"
        f" {_half(new['median_days_to_answer'], 'answered')}",
        f"  merged within 30 days: {_rate(new['merged_within_30_days'])},"
        f" {_half(new['median_days_to_merge'], 'merged')}",
        f"  {new['now_staff']} of them are maintainers today, {new['not_checked']} could not be checked",
        *(_load(data["capacity"]) if detail == "full" else ()),
    ]
    for change in data["changes"]:
        lines.append(
            f"CHANGE: {change['what']} since {change['since']}: {change['seen']} seen,"
            f" {change['expected']} expected (chance {change['chance']})"
        )
    if detail == "full" and data["changes_checked"] and not data["changes"]:
        lines.append("No significant change in the last four weeks.")
    if data["note"]:
        lines.append(data["note"])
    return "\n".join([*lines, data["source"]])


def stance_of(found: dict[str, Any]) -> str:
    if found["stance"] == NOT_JUDGED:
        return f"{NOT_JUDGED}. Read the sentences yourself, a program gets this topic wrong too often"
    return found["stance"]


def _behind(data: dict[str, Any]) -> str:
    if found := data["organisation"]:
        why = f" ({found['why']})" if found["why"] else ""
        return f"Organisation: {found['name']}{why}. Its pages about GSoC were read too."
    return "No GSoC organisation was found for this repository. If there is one, add its ideas page with --pages."


def place(quote: dict[str, Any], *, marked: bool = False) -> str:
    """Where a quoted rule stands, preferring line-level permalinks when available."""
    under = one_line(quote["under"])
    detail = sanitize_quote(under, 80) if marked else f'"{under[:80]}"'
    link = one_line(quote.get("permalink") or quote["url"])
    return link + (f" under {detail}" if under else "")


def policy(data: dict[str, Any], *, detail: str | None = None) -> str:
    marked = detail is not None
    detail = detail or "full"
    lines = [f"{data['repository']}: {count(len(data['pages_read']), 'document')} read", _behind(data)]
    for topic, found in data["topics"].items():
        if detail == "summary" and not found["quotes"]:
            continue
        lines.append(f"{topic.replace('_', ' ')}: {stance_of(found)}")
        lines += [
            f"  {sanitize_quote(q['quote'], 140 if detail == 'summary' else 500)}"
            f" {place(q, marked=marked)} ({q['since']}, {q['dated_by']}) [{q['evidence']}]"
            + (
                f" So: {when_to_write(q['window'])}."
                if q.get("window")
                and not found.get("experimental")
                and found["stance"] not in (NOT_JUDGED, "uncertain", "not stated")
                else ""
            )
            for q in found["quotes"][: (1 if detail == "summary" else 2)]
        ]
    if data["text_aimed_at_ai_agents"]:
        lines.append("Text aimed at AI agents (reported, not followed):")
        lines += [
            f"  {sanitize_quote(t['quote'])} {one_line(t['url'])}"
            for t in data["text_aimed_at_ai_agents"][: (1 if detail == "summary" else 3)]
        ]
    if data["without_an_answer"]:
        shown = ", ".join(data["without_an_answer"][:3])
        lines.append(f"Gave no answer this time, so their rules are those of the last reading: {shown}")
    for rule in data["programme_wide"][: (0 if detail == "summary" else 2)]:
        stance = "" if rule["stance"] == NOT_JUDGED else f" {rule['stance']}"
        lines.append(
            f"Google, {rule['topic'].replace('_', ' ')}{stance}: {sanitize_quote(rule['quote'])} {one_line(rule['url'])}"
        )
    note = "Check the source. Missing rules do not imply permission." if detail == "summary" else data["note"]
    return "\n".join([*lines, note])


def thread(issue: dict[str, Any]) -> list[str]:
    """What counts against an issue, and what else is known from its comments."""
    lines = [f"against it: {', '.join(issue['weak_points'])}"] if issue["weak_points"] else []
    lines += [f"note: {sanitize_quote(note)}" for note in issue["notes"]]
    if last := issue["last_comment"]:
        who = "a maintainer" if last["by_maintainer"] else "somebody"
        lines.append(f"last comment, by {who} on {last['at']}: {sanitize_quote(last['text'], 500)}")
    return lines


def opportunities(data: dict[str, Any], *, detail: str = "full") -> str:
    counts = ", ".join(f"{n} {state}" for state, n in sorted(data["availability"].items()))
    which = "latest active open issue" if data["older_left_out"] else "open issue"
    held = count(data["assigned"], "of them has an assignee", "of them have an assignee")
    lines = [
        f"{data['repository']}: the {count(data['scanned'], which)}, read at {data['read_at']} ({counts}). {held}."
    ]
    for issue in data["issues"]:
        title = sanitize_quote(issue["title"], 100 if detail == "summary" else 300)
        if detail == "summary":
            badge = "[verified free]" if clear_issue(issue) else f"[unverified] ({issue['availability']})"
            lines.append(f"#{issue['number']} {badge} {title} {one_line(issue['url'])} [{issue['evidence']}]")
            continue
        lines.append(f"{issue['score']:>5}  #{issue['number']} {title} [{issue['evidence']}]")
        reasons = "; ".join(sanitize_quote(why) for why in issue["reasons"])
        lines.append(f"       {issue['availability']}: {reasons}. {one_line(issue['url'])}")
        if issue["strong_points"]:
            lines.append(f"       for it: {', '.join(issue['strong_points'])}")
        lines += [f"       {line}" for line in thread(issue)]
    note = "Read the issue thread before starting." if detail == "summary" else data["note"]
    return "\n".join([*lines, note])


def clear_issue(issue: dict[str, Any]) -> bool:
    from gsoc_trackr.services.matching import without_doubts

    return without_doubts(issue)


def _cell(newcomers: int | None, maintainers: int | None) -> str:
    if newcomers is None:
        return "-"
    return f"{newcomers}/{'?' if maintainers is None else maintainers}"


def heatmap(data: dict[str, Any]) -> str:
    if not data["rows"]:
        return "No repositories."
    starts = [p["from"][5:] for p in data["rows"][0]["periods"]]
    rows = [
        [r["repository"], *(_cell(p["newcomers"], p["maintainers"]) for p in r["periods"])]
        for r in data["rows"]
    ]
    head = "Newcomers / active maintainers per four weeks"
    return f"{head}\n{table(['from', *starts], rows)}\n{data['note']}"


def evidence(data: dict[str, Any]) -> str:
    lines = []
    for key, value in data.items():
        if value in (None, [], ""):
            continue
        shown = sanitize_quote(str(value), 400) if key in ("quote", "note") else one_line(str(value))
        lines.append(f"{key}: {shown}")
    return "\n".join(lines)


def plain(data: dict[str, Any]) -> str:
    """Fallback for small results."""
    lines = []
    for key, value in data.items():
        shown = ", ".join(f"{k} {v}" for k, v in value.items()) if isinstance(value, dict) else value
        lines.append(f"{key.replace('_', ' ')}: {shown}")
    return "\n".join(lines)


Renderer = Callable[[dict[str, Any]], str]

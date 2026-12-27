"""Compact text for matching, planning, engineering and monitoring results."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from gsoc_trackr.render import basis, merged_count, news, percent, place, table, thread, trial
from gsoc_trackr.repo.contact import when_to_write
from gsoc_trackr.repo.names import repo_url
from gsoc_trackr.repo.opportunities import NO_WORK
from gsoc_trackr.repo.policy import NOT_JUDGED
from gsoc_trackr.services.matching import without_doubts
from gsoc_trackr.text import clip, count

# In the order in which they matter to somebody who is about to start.
_RULES_SHOWN = {
    "code": "AI-made code",
    "pull_request_text": "pull request text",
    "disclosure": "disclosing AI use",
    "proposal": "AI in proposals",
    "early_contact": "contact",
    "entry_task": "a task before applying",
}


def _bullets(rows: Iterable[str], indent: int = 2) -> list[str]:
    return [f"{' ' * indent}- {row}" for row in rows]


def subprojects(data: dict[str, Any]) -> str:
    rows = [
        (r["projects"], r["latest"], r["repo"], r["language"] or "-", r["examples"][0][0][:70])
        for r in data["repositories"]
    ]
    left = sum(data["left_out"].values())
    lines = [
        f"{data['name']}: {data['linked']} of {data['projects']} archived projects link to a public GitHub repository"
        f" [{data['evidence']}]",
        table(("projects", "latest", "repository", "language", "example"), rows),
    ]
    if left:
        lines.append(
            f"{count(left, 'link')} left out: {', '.join(f'{n} {k}' for k, n in data['left_out'].items())}"
        )
    if data["other_hosts"]:
        lines.append(f"Links elsewhere: {', '.join(f'{h} {n}' for h, n in data['other_hosts'].items())}")
    if data["total"] > len(rows):
        lines.append(f"{len(rows)} of {data['total']} repositories")
    if data["archive_url"]:
        lines.append(f"Archive: {data['archive_url']}")
    return "\n".join([*lines, data["note"]])


def talk(data: dict[str, Any]) -> str:
    lines = [f"{data['site']} ({data['system']}): {count(data['total'], 'item')} [{data['evidence']}]"]
    for i in data["items"]:
        marks = [
            m
            for m, on in (("GSoC", i["about_gsoc"]), ("beginner", i["beginner"]), ("assigned", i["assigned"]))
            if on
        ]
        lines.append(
            f"{i['updated_at'][:10]}  {i['kind']}, {count(i['replies'], 'reply', 'replies')}{''.join(f', {m}' for m in marks)}: {i['title']}"
        )
        lines.append(f"            {i['url']}")
    return "\n".join([*lines, data["note"]])


def _limit(rule: dict[str, Any] | None) -> list[str]:
    """How many proposals one person may send, in Google's words."""
    if not rule:
        return []
    return [f'Google allows {count(rule["count"], "proposal")}: "{rule["quote"]}" {rule["url"]}']


def _parts(row: dict[str, Any]) -> str:
    return ", ".join(f"{n} {'?' if v is None else f'{v:.2f}'}" for n, v in row["parts"].items())


def match(data: dict[str, Any]) -> str:
    lines = [
        f"Best matches, {data['offset'] + 1}-{data['offset'] + len(data['organisations'])} of {data['total']}"
    ]
    for o in data["organisations"]:
        lines.append(
            f"{o['score']:.2f}  {o['name']} ({o['id']}): takes part {percent(o['chance'])}, fit {o['fit']:.2f} ({_parts(o)})"
        )
        if o["similar_projects"]:
            title, year, evidence = o["similar_projects"][0]
            lines.append(f"      like your interests: {title} ({year}) [{evidence}]")
        if o["topics"]:
            lines.append(f"      topics it names: {', '.join(o['topics'])}")
    return "\n".join([f"Profile: {data['profile']}", *lines, data["note"]])


def _rate(curve: dict[str, float] | None) -> str:
    if curve is None:
        return "unknown"
    return f"{percent(curve['estimate'])} ({percent(curve['low'])}-{percent(curve['high'])})"


def _recommended(row: dict[str, Any]) -> list[str]:
    lines = [
        f"{row['name']} ({row['id']}), score {row['final_score']:.2f}",
        f"  Takes part in 2027: {percent(row['chance'])}. Basis: {basis(row['basis'])}. Record: {row['archive_url']}",
        *(f"  {line}" for line in (news(row["coming"], ids=False) if "coming" in row else ())),
    ]
    if row["similar_projects"]:
        shown = "; ".join(f"{t} ({y})" for t, y, _ in row["similar_projects"][:2])
        lines.append(
            f"  Fits: {', '.join(row['shared_languages']) or 'no shared language on record'}. Past projects: {shown}"
        )
    if "repository" in row:
        others = ", ".join(row["other_repositories"])
        lines.append(
            f"  Repository: {repo_url(row['repository'])} ({'; '.join(row['repository_why']) or 'the only one'})."
            + (f" Also: {others}" if others else "")
        )
    if health := row.get("health"):
        new = health["newcomers"]
        lines.append(
            f"  Newcomers since {health['window'][0]}: {count(new['first_pull_requests'], 'first pull request')},"
            f" {merged_count(new)},"
            f" {new['still_open']} open; answered in 7 days {_rate(new['answered_within_7_days'])}, merged in 30 days"
            f" {_rate(new['merged_within_30_days'])}. {health['source']}"
        )
        if health["note"]:
            lines.append(f"  {health['note']}")
    if policy := row.get("policy"):
        lines += [f"  {line}" for line in _rules(policy["topics"])]
    for issue in _worth_showing((row.get("issues") or {}).get("issues", [])):
        why = "" if issue["availability"] == "free" else f" ({'; '.join(issue['reasons'])})"
        lines.append(
            f"  Issue, {issue['availability']}: #{issue['number']} {issue['title']} {issue['url']}{why}"
        )
        lines += [f"    {line}" for line in thread(issue)]
    lines += [f"  Against: {a}" for a in row["against"]]
    lines += [f"  Not checked: {p}" for p in row["problems"]]
    return lines


def _rules(topics: dict[str, Any]) -> list[str]:
    """The strictest sentence on each topic, and in one line the topics on which nothing was found."""
    lines, silent, asked_first = [], [], {q["quote"] for q in topics["entry_task"]["quotes"][:1]}
    for topic, name in _RULES_SHOWN.items():
        found = topics[topic]
        if not found["quotes"]:
            silent.append(name)
            continue
        first = next((q for q in found["quotes"] if q.get("window")), found["quotes"][0])
        if topic == "early_contact" and first["quote"] in asked_first:
            continue  # it stands under the next topic
        label = "" if found["stance"] == NOT_JUDGED else f", {found['stance']}"
        when = f"{when_to_write(first['window'])}. " if first.get("window") else ""
        lines.append(f'Rule on {name}{label}: {when}"{clip(first["quote"], 300)}" {place(first)}')
    return [*lines, f"No rule found on: {', '.join(silent)}"] if silent else lines


def _worth_showing(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Two issues with nothing to clear up. If there are none, the best of the others with its doubts."""
    work = [i for i in issues if NO_WORK not in i["weak_points"]]
    return [i for i in work if without_doubts(i)][:2] or work[:1]


def recommend(data: dict[str, Any]) -> str:
    lines = [f"Profile: {data['profile']}"]
    lines += [line for row in data["recommended"] for line in _recommended(row)]
    if data["also_checked"]:
        lines.append("Also measured:")
        lines += _bullets(
            f"{r['name']} {r['score']:.2f}: {'; '.join(r['why_not'][:2])}" for r in data["also_checked"]
        )
    if late := data.get("not_finished"):
        lines.append(
            f"Not finished after {data['seconds']:g} seconds: {', '.join(late)}. Run the same command again:"
            " what was read is kept, so it goes on from there. `--seconds 300` waits longer."
        )
    return "\n".join([
        *lines,
        "Free issues are open and unassigned, without an open pull request or a claim in 60 days. Read the thread first.",
        *_contact_first(data.get("contact_first")),
        *_limit(data["proposal_rule"]),
        trial(data["test"]),
        data["note"],
    ])  # fmt: skip


def _contact_first(rule: dict[str, Any] | None) -> list[str]:
    return [f'Before the first pull request, Google says: "{rule["quote"]}" {rule["url"]}'] if rule else []


def size(data: dict[str, Any]) -> str:
    rows = [
        (
            o["size"],
            o["hours"],
            f"${o['stipend']}",
            o["per_hour"],
            o["hours_per_week_needed"],
            o["finished_by"] or "-",
            o["verdict"],
        )
        for o in data["options"]
    ]
    head = ("size", "hours", "stipend", "per hour", "h/week for standard end", "you finish", "verdict")
    return "\n".join([
        f"{data['country']}, {data['stipend_year']} table, at {data['hours_per_week']:g} hours a week {data['evidence']}",
        table(head, rows),
        f"Suggested: {data['suggested'] or 'none of them fits'}",
        f"Stipends: {data['source']}",
        data["note"],
    ])  # fmt: skip


def targets(data: dict[str, Any]) -> str:
    rows = [(t["preference"], t["id"], t["repository"] or "-", t["since"]) for t in data["targets"]]
    return table(("preference", "id", "repository", "since"), rows) if rows else "No targets yet."


def plan(data: dict[str, Any]) -> str:
    rows = [
        (t["id"], t["hours"], percent(t["share"]), f"{percent(t['share_low'])}-{percent(t['share_high'])}",
         percent(t["chance"]), t["already_spent"])
        for t in data["targets"]
    ]  # fmt: skip
    lines = [
        f"{data['hours_left']} hours left before {data['deadline']}. Organisations are published on"
        f" {data['organisations_known_on']}.",
        *_limit(data["proposal_rule"]),
        table(("target", "hours", "share", "under other assumptions", "takes part", "spent"), rows),
    ]
    for name, split in data["if_not_accepted"].items():
        lines.append(
            f"If {name} is not accepted: {', '.join(f'{n} {h} h' for n, h in split) or 'nothing left to plan'}"
        )
    return "\n".join([*lines, data["note"]])


def advice(data: dict[str, Any]) -> str:
    lines = []
    for t in data["targets"]:
        lines.append(
            f"{t['advice'].upper()}  {t['id']} ({t['repository'] or 'no repository'}), chosen {t['since']}"
        )
        lines += _bullets(f"{r['text']} {r['evidence'] or ''}".strip() for r in t["reasons"])
    if not data["measured_now"]:
        lines.append("Without a GitHub token only stored measurements were used.")
    return "\n".join(lines)


def path(data: dict[str, Any]) -> str:
    lines = [f"{data['repository']}: path to a proposal {data['evidence']}"]
    for s in data["stages"]:
        lines.append(f"{s['start']} to {s['end']}, about {s['hours']} h: {s['name']}")
        lines += _bullets(s["items"])
        lines.append(f"  Done when: {s['done_when']}")
    if data["not_read_yet"]:
        commands = (f"gsoc-trackr {c} {data['repository']}" for c in data["not_read_yet"])
        lines.append(f"Run first for a better plan: {', '.join(commands)}")
    return "\n".join(lines)


def portfolio(data: dict[str, Any]) -> str:
    lines = [f"{count(data['merged_total'], 'pull request')} merged since {data['since']}"]
    for r in data["repositories"]:
        mark = f" (target {r['target']}, {r['hours_logged']} h logged)" if r["target"] else ""
        lines.append(
            f"{r['repository']}{mark}: {r['stage']}. {r['opened']} opened, {r['merged']} merged, {r['closed_unmerged']} closed"
        )
        for w in r["waiting"]:
            late = f", longer than the usual {r['usual_days_to_answer']}" if w["longer_than_usual"] else ""
            lines.append(f"  waiting {count(w['days'], 'day')}{late}: #{w['number']} {w['title']} {w['url']}")
        lines.append(f"  Next: {r['next']}")
    return "\n".join(lines)


def _own_rule(data: dict[str, Any]) -> str:
    """The organisation's rule on AI in proposals, or whether anybody looked for one."""
    if rule := data["organisation_rule"]:
        return f'Organisation: AI-written proposals {rule["stance"]}: "{rule["quote"]}"'
    if repo := data["rules_read_for"]:
        return f"The pages read for {repo} say nothing about AI in proposals. That does not mean allowed."
    return "The organisation's own rules on AI were not read. Add --repo OWNER/NAME."


def proposal(data: dict[str, Any]) -> str:
    lines = [f"Proposal for {data['organisation'] or 'any organisation'}"]
    lines += [f"{d['at'][:10]}  {d['what']} [{d['evidence']}]" for d in data["dates"]]
    lines += [f'Google: "{r["quote"]}" {r["url"]}' for r in data["google_rules"][:2]]
    lines += _limit(data["proposal_rule"])
    lines.append(_own_rule(data))
    lines += [f"Its own page for applicants: {p['title']} {p['url']}" for p in data["own_pages"]]
    if "questions" in data:
        lines.append("Answer these in your own words:")
        lines += _bullets(
            f"{q['section']}{'' if q['needed'] else ' (useful)'}: {q['question']}" for q in data["questions"]
        )
    else:
        lines.append(
            f"{count(len(data['problems']), 'problem')}, {data['must_fix']} must be fixed {data['evidence']}"
        )
        for p in data["problems"]:
            where = f" line {p['line']}" if p["line"] else ""
            lines.append(f"  {p['severity'].upper()}{where}: {p['text']}")
        if data["links_not_checked"]:
            lines.append(f"Links not checked: {', '.join(data['links_not_checked'])}")
    return "\n".join([*lines, data["note"]])


def structure(data: dict[str, Any]) -> str:
    total = sum(data["languages"].values()) or 1
    needs = data["prerequisites"]
    rows = [
        (
            c["lines"],
            c["test_lines"],
            c["path"],
            c["used_by"],
            c["commits"],
            c["authors"],
            ", ".join(u for u, _ in c["uses"][:3]),
        )
        for c in data["components"][:15]
    ]
    lines = [
        f"{data['source']} [{data['evidence']}]"
        + (f", default branch {data['branch']}" if data.get("branch") else ""),
        "Languages: "
        + ", ".join(f"{n} {n_lines / total:.0%}" for n, n_lines in list(data["languages"].items())[:5]),
        f"{data['code_lines']} lines of code, {data['test_lines']} of tests, {data['commits_last_year']} commits by"
        f" {data['authors_last_year']} authors in a year, {data['todo_count']} notes, {len(data['skipped_tests'])} disabled tests",
        table(("lines", "tests", "part", "used by", "commits", "authors", "uses"), rows),
        "Libraries used most: " + (", ".join(n for n, _ in data["external"][:10]) or "none found"),
        "Build system: " + (", ".join(f"{n} ({f})" for n, f in needs["build_systems"]) or "not recognised"),
        "Toolchain: " + (", ".join(f"{n} {d} ({f})" for n, d, f in needs["toolchain"]) or "not stated"),
    ]
    for name in ("build", "test"):
        lines += [f"CI {name}: {c} ({at})" for c, at in needs[name][:3]]
    if needs["guides"]:
        lines.append(f"Guides: {', '.join(needs['guides'][:4])}")
    return "\n".join(lines)


def gaps(data: dict[str, Any]) -> str:
    lines = [f"{data['source']} [{data['evidence']}]"]
    if data["disabled_tests"]:
        lines.append("Disabled tests:")
        lines += _bullets(
            f"{t['file']}:{t['line']} ({t['count']}) {t['text']}"
            + (f", mentioned in {', '.join(f'#{n}' for n in t['open_issues'])}" if t["open_issues"] else "")
            for t in data["disabled_tests"]
        )
    if data["busy_and_untested"]:
        lines.append("Busy parts without tests:")
        lines += _bullets(
            f"{p['path']}: {p['lines']} lines, {p['test_lines']} of tests, {p['commits']} commits by {p['authors']}"
            for p in data["busy_and_untested"]
        )
    if data["notes_in_active_code"]:
        lines.append("Notes in active code:")
        lines += _bullets(
            f"{p['path']}: {p['notes']} notes, such as {p['examples'][0][0]}:{p['examples'][0][1]} {p['examples'][0][2][:100]}"
            for p in data["notes_in_active_code"]
        )
    if data["one_person_parts"]:
        lines.append("Parts that rest on one person:")
        lines += _bullets(
            f"{p['path']}: {percent(p['top_author_share'])} of {p['commits']} commits"
            for p in data["one_person_parts"]
        )
    if len(lines) == 1:
        lines.append("Nothing stood out.")
    return "\n".join([*lines, data["note"]])


def feasibility(data: dict[str, Any]) -> str:
    lines = [f"{data['verdict'].upper()}: #{data['issue']} {data['title']} {data['url']} {data['evidence']}"]
    for name in ("for", "against", "open"):
        lines += [f"  {name}: {text}" for text in data[name]]
    return "\n".join(lines)


def build(data: dict[str, Any]) -> str:
    lines = [
        f"{data['repository']} at {data['commit']}: {data['recipe']['name']} recipe [{data['evidence']}]"
    ]
    for name, step in data["steps"].items():
        ended = (
            "ok"
            if step["ok"]
            else f"failed with {step['exit_code']}"
            + (f", {step['stopped_by']} limit" if step["stopped_by"] else "")
        )
        lines.append(f"  {name}: {ended} in {step['seconds']} s")
        if not step["ok"]:
            lines += [f"    {line}" for line in step["tail"].splitlines()[-12:]]
    if data["tests"]:
        lines.append("  tests: " + ", ".join(f"{n} {k}" for k, n in data["tests"].items()))
    if bug := data.get("bug"):
        twice = " in both runs" if bug["verdict"] in ("reproduced", "not shown") else ""
        lines.append(f"  issue #{bug['issue']}: {bug['verdict']}{twice} [{bug['evidence']}]")
        if bug["runs"]:
            lines += [f"    {line}" for line in bug["runs"][-1]["tail"].splitlines()[-5:]]
    return "\n".join([*lines, f"  disk {data['disk_mb']} MB, full log {data['log']}"])


def watching(data: dict[str, Any]) -> str:
    rows = [(w["kind"], w["subject"], w.get("interests", "")) for w in data["watching"]]
    return table(("kind", "subject", "interests"), rows) if rows else "Nothing is watched."


def alerts(data: dict[str, Any]) -> str:
    lines = [
        f"{a['at'][:16]}  {a['kind']} {a['subject']}: {a['text']} {a['evidence'] or ''}".rstrip()
        for a in data["alerts"]
    ]
    lines += [f"could not check {p}" for p in data.get("problems", ())]
    return "\n".join(lines) or "No new alerts."

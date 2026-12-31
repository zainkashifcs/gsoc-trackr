"""Compact text for matching, planning, engineering and monitoring results."""

from __future__ import annotations

import re
from collections.abc import Iterable
from shlex import quote
from typing import Any

from gsoc_trackr.render import basis, merged_count, news, percent, place, table, thread, trial
from gsoc_trackr.repo.contact import when_to_write
from gsoc_trackr.repo.names import repo_url
from gsoc_trackr.repo.opportunities import NO_WORK
from gsoc_trackr.repo.policy import NOT_JUDGED
from gsoc_trackr.services.coming import AGAINST
from gsoc_trackr.services.matching import FEW, without_doubts
from gsoc_trackr.sources.calendar import LAST_ARCHIVED_YEAR
from gsoc_trackr.text import clip, count
from gsoc_trackr.ui import one_line, sanitize_quote, strip_controls

# In the order in which they matter to somebody who is about to start.
_RULES_SHOWN = {
    "code": "AI-made code",
    "pull_request_text": "pull request text",
    "disclosure": "disclosing AI use",
    "proposal": "AI in proposals",
    "early_contact": "contact",
    "entry_task": "a task before applying",
}
_SHORT_RULES = {
    "code": "AI code", "pull_request_text": "AI PR text", "disclosure": "disclosure",
    "proposal": "AI proposals", "early_contact": "contact", "entry_task": "entry task",
}
_MAIN_LANGUAGE = re.compile(r"^mostly (.+?)(?:,|$)")
_ISSUE_CAP = 5


def _bullets(rows: Iterable[str], indent: int = 2) -> list[str]:
    return [f"{' ' * indent}- {row}" for row in rows]


def subprojects(data: dict[str, Any]) -> str:
    rows = [
        (r["projects"], r["latest"], r["repo"], r["language"] or "-", sanitize_quote(r["examples"][0][0], 70))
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
            f"{i['updated_at'][:10]}  {i['kind']}, {count(i['replies'], 'reply', 'replies')}"
            f"{''.join(f', {m}' for m in marks)}: {sanitize_quote(i['title'])}"
        )
        lines.append(f"            {i['url']}")
    return "\n".join([*lines, data["note"]])


def _limit(rule: dict[str, Any] | None) -> list[str]:
    """How many proposals one person may send, in Google's words."""
    if not rule:
        return []
    return [f"Google allows {count(rule['count'], 'proposal')}: {sanitize_quote(rule['quote'], 500)} {rule['url']}"]


def _parts(row: dict[str, Any]) -> str:
    return ", ".join(f"{n} {'?' if v is None else f'{v:.2f}'}" for n, v in row["parts"].items())


def match(data: dict[str, Any], *, detail: str = "full") -> str:
    lines = [
        f"Best matches, {data['offset'] + 1}-{data['offset'] + len(data['organisations'])} of {data['total']}"
    ]
    for o in data["organisations"]:
        parts = f" ({_parts(o)})" if detail == "full" else ""
        lines.append(f"{o['score']:.2f}  {o['name']} ({o['id']}): takes part {percent(o['chance'])}, fit {o['fit']:.2f}{parts}")
        if o["similar_projects"]:
            title, year, evidence = o["similar_projects"][0]
            lines.append(f"      like your interests: {sanitize_quote(title)} ({year}) [{evidence}]")
        if o["topics"] and detail == "full":
            lines.append(f"      topics it names: {', '.join(o['topics'])}")
    return "\n".join([f"Profile: {data['profile']}", *lines, data["note"]])


def _rate(curve: dict[str, float] | None) -> str:
    if curve is None:
        return "unknown"
    return f"{percent(curve['estimate'])} ({percent(curve['low'])}-{percent(curve['high'])})"


def _recommended(row: dict[str, Any]) -> list[str]:
    lines = [
        f"{one_line(row['name'])} ({row['id']}), score {row['final_score']:.2f}",
        f"  Takes part in {LAST_ARCHIVED_YEAR + 1}: {percent(row['chance'])}. Basis: {basis(row['basis'])}. Record: {row['archive_url']}",
        *(f"  {line}" for line in (news(row["coming"], ids=False) if "coming" in row else ())),
    ]
    if prereqs := row.get("prerequisites"):
        lines.append(f"  Prerequisites: {', '.join(map(one_line, prereqs[:6]))}")
    if row["similar_projects"]:
        shown = "; ".join(f"{sanitize_quote(t, 300)} ({y})" for t, y, _ in row["similar_projects"][:2])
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
        lines += [f"  {line}" for line in _rules(policy["topics"], marked=True)]
    for issue in _worth_showing((row.get("issues") or {}).get("issues", [])):
        why = "" if issue["availability"] == "free" else f" ({'; '.join(map(sanitize_quote, issue['reasons']))})"
        lines.append(
            f"  Issue, {issue['availability']}: #{issue['number']} {sanitize_quote(issue['title'], 300)}"
            f" {one_line(issue['url'])}{why}"
        )
        lines += [f"    {line}" for line in thread(issue)]
    lines += [f"  Against: {sanitize_quote(a, 500)}" if '"' in a else f"  Against: {one_line(a)}" for a in row["against"]]
    lines += [f"  Not checked: {sanitize_quote(p, 500)}" for p in row["problems"]]
    if next_step := row.get("next_step"):
        lines.append(f"  Next: {one_line(str(next_step))}")
    return lines


def _rules(topics: dict[str, Any], *, marked: bool = False) -> list[str]:
    """The strictest sentence on each topic, and in one line the topics on which nothing was found."""
    lines, silent = [], []
    asked_first = {q["quote"] for q in topics.get("entry_task", {}).get("quotes", [])[:1]}
    for topic, name in _RULES_SHOWN.items():
        found = topics.get(topic, {"quotes": []})
        if not found["quotes"]:
            silent.append(name)
            continue
        first = next((q for q in found["quotes"] if q.get("window")), found["quotes"][0])
        if topic == "early_contact" and first["quote"] in asked_first:
            continue  # it stands under the next topic
        label = (
            " (experimental, read source)"
            if topic == "early_contact" and found["stance"] == NOT_JUDGED
            else ""
            if found["stance"] == NOT_JUDGED
            else f", {found['stance']}"
        )
        when = f"{when_to_write(first['window'])}. " if first.get("window") else ""
        excerpt = sanitize_quote(first["quote"], 300) if marked else f'"{clip(one_line(first["quote"]), 300)}"'
        seen = f" ({first['since']})" if marked and first.get("since") else ""
        lines.append(f"Rule on {name}{label}: {when}{excerpt} {place(first, marked=marked)}{seen}")
    return [*lines, f"No rule found on: {', '.join(silent)}"] if silent else lines


def _worth_showing(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Two issues with nothing to clear up. If there are none, the best of the others with its doubts."""
    work = [i for i in issues if NO_WORK not in i["weak_points"]]
    return [i for i in work if without_doubts(i)][:2] or work[:1]


def _summary_policy(row: dict[str, Any]) -> tuple[list[str], dict[str, str | None] | None]:
    sources: dict[str, dict[tuple[str, str], list[str]]] = {}
    window = None
    for topic, found in (row.get("policy") or {}).get("topics", {}).items():
        stance, quotes = found["stance"], found["quotes"]
        if not quotes or (topic not in ("early_contact", "entry_task", "disclosure") and stance not in ("banned", "restricted")):
            continue
        first = next((q for q in quotes if topic == "early_contact" and q.get("window")), quotes[0])
        if topic == "early_contact":
            window = first.get("window")
        label = _SHORT_RULES.get(topic, topic)
        badge = (
            "[BAN]"
            if stance == "banned"
            else "[WARN]"
            if stance in ("restricted", "required")
            else "[UNK]"
            if topic == "early_contact" and stance == NOT_JUDGED
            else ""
        )
        label = f"{badge} {label}".strip()
        if stance not in (NOT_JUDGED, "allowed", "banned"):
            label += f" {stance}"
        url = one_line(first.get("permalink") or first["url"])
        date = first.get("since") or ""
        excerpt = ""
        if (
            stance == "banned"
            or topic == "early_contact"
            or (topic in ("disclosure", "entry_task") and stance != "mentioned")
        ):
            excerpt = sanitize_quote(first["quote"], 44 if topic == "early_contact" else 60)
        sources.setdefault(url, {}).setdefault((excerpt, date), []).append(label)
    lines = []
    for url, rules in sources.items():
        shown = " / ".join(
            ", ".join(labels) + (f" {text}" if text else "") + (f" ({date})" if date else "")
            for (text, date), labels in rules.items()
        )
        lines.append(f"  {shown} {url}")
    return lines, window


def _summary_health(health: dict[str, Any]) -> str:
    new = health["newcomers"]
    sample = new["first_pull_requests"]
    warning = " [WARN] small sample" if sample < FEW else ""
    unknown = f", {new['not_checked']} unchecked" if new.get("not_checked") else ""
    merge, answer = (new[key] for key in ("merged_within_30_days", "answered_within_7_days"))
    read_at = health.get("read_at")
    read = f", read {read_at}" if read_at else ""
    return (
        f"  Newcomers: 30d merge {percent(merge['estimate'] if merge else None)},"
        f" 7d answer {percent(answer['estimate'] if answer else None)}"
        f" (n={sample}{unknown}{read}){warning} {one_line(health['source'])}"
    )


def _summary_repo(row: dict[str, Any], repo: str) -> str:
    reasons = row.get("repository_why", [])
    against = row.get("repository_against", [])
    language = row.get("repository_primary_language")
    if not language:
        named = next((m for r in [*reasons, *against] if (m := _MAIN_LANGUAGE.match(r))), None)
        language = named[1] if named else "language unknown"
    signal = next((r.removesuffix(" worked on it") for r in reasons if not _MAIN_LANGUAGE.match(r)), "")
    return f"  Repo: {one_line(language)}" + (f", {one_line(signal)}" if signal else "") + f" {repo_url(repo)}"


def _summary_row(row: dict[str, Any], issues: list[dict[str, Any]]) -> list[str]:
    found, repo = row.get("basis"), row.get("repository")
    participation = f"{LAST_ARCHIVED_YEAR + 1} {percent(row['chance'])}"
    if found:
        participation += f" ({percent(found['share'])} of {found['cases']} returned)"
    archive = one_line(row.get("archive_url") or "")
    lines = [one_line(row["name"]), f"  {participation} {archive}".rstrip()]
    languages = ", ".join(row.get("shared_languages", [])) or "language fit unclear"
    fit = f"  Fit: {one_line(languages)}"
    if projects := row.get("similar_projects"):
        title, year, _ = projects[0]
        fit += f" / {sanitize_quote(title, 62)} ({year})"
    lines.append(fit)
    if prereqs := row.get("prerequisites"):
        lines.append(f"  Prereqs: {', '.join(map(one_line, prereqs[:5]))}")
    if repo:
        lines.append(_summary_repo(row, repo))
    if health := row.get("health"):
        lines.append(_summary_health(health))
        if by_hand := health["newcomers"].get("merged_by_hand"):
            lines.append(f"  [WARN] {by_hand} merges inferred from contributor commits.")
        if health.get("note") and "Changes are put in by hand" not in health["note"]:
            lines.append(f"  [WARN] {one_line(health['note'])}")
    else:
        lines.append("  [UNK] Newcomer rates not measured (add read-only token + --deep)")
    rules, window = _summary_policy(row)
    lines.extend(rules)
    if coming := row.get("coming"):
        said = coming["said"]
        warnings = [s for s in said if s["about"] in AGAINST]
        for s in warnings or [s for s in said if s["about"] != "mention"][:1]:
            badge = "[WARN]" if s["about"] in AGAINST else "[OK]"
            excerpt = f" {sanitize_quote(s['quote'], 60)}" if s["about"] in AGAINST else ""
            lines.append(f"  {badge} {coming['year']} {s['about']}{excerpt} {one_line(s['url'])} ({s['at']})")
    for i, issue in enumerate(issues):
        verified = issue.get("availability_verified", True)
        if verified and without_doubts(issue):
            badge = "[verified free]"
        elif not verified:
            badge = "[unverified] (open/unassigned; thread not checked)"
        else:
            badge = f"[unverified] ({issue['availability']})"
        lines.append(f"  {badge} #{issue['number']} {sanitize_quote(issue['title'], 48 if i == 0 else 32)}"
                     f" {one_line(issue['url'])}")
    if not issues:
        lines.append("  [UNK] No issues shortlisted")
    for risk in row.get("repository_against", []):
        if risk.startswith("no change since"):
            lines.append(f"  [WARN] {one_line(risk)}")
        elif risk.startswith("it takes no"):
            lines.append("  [WARN] Pull requests go elsewhere. Check the contribution guide.")
    lines += [f"  [UNK] {sanitize_quote(p, 100)}" for p in row.get("problems", [])]
    if window:
        action = when_to_write(window)
    elif row.get("next_step"):
        action = one_line(str(row["next_step"]))
    elif repo:
        action = f"gsoc-trackr policy {quote(repo)}"
    else:
        action = f"gsoc-trackr org {quote(row['id'])}"
    lines.append(f"  Next: {action}")
    return lines


def _summary(data: dict[str, Any]) -> list[str]:
    rows = data["recommended"]
    offers = [_worth_showing((row.get("issues") or {}).get("issues", [])) for row in rows]
    # Give each candidate one slot before sharing out the remaining slots in rank order.
    order = [(i, j) for j in range(2) for i, group in enumerate(offers) if j < len(group)]
    slots = set(order[:_ISSUE_CAP])
    cards = (
        "\n".join(_summary_row(row, [issue for j, issue in enumerate(group) if (i, j) in slots]))
        for i, (row, group) in enumerate(zip(rows, offers, strict=True))
    )
    profile = "; ".join(p.strip() for i, p in enumerate(one_line(data["profile"]).split(";"))
                        if i == 0 or p.lstrip().startswith("interests:"))
    lines = [f"Profile: {profile}", *cards]
    if note := data.get("coverage_note"):
        lines.append(f"[WARN] {one_line(note)}")
    if note := data.get("coverage_note"):
        lines.append(f"[WARN] {one_line(note)}")
    if late := data.get("not_finished"):
        lines.append(f"Not finished after {data['seconds']:g} seconds: {', '.join(map(one_line, late))}."
                     " Run the same command again with --seconds 300.")
    lines.append("Forecasts are for organisations, not personal acceptance. Read contact rules and issue threads first.")
    return lines


def recommend(data: dict[str, Any], *, detail: str = "summary") -> str:
    if detail == "summary":
        return "\n\n".join(_summary(data))
    lines = [f"Profile: {one_line(data['profile'])}"]
    lines += [line for row in data["recommended"] for line in _recommended(row)]
    if data["also_checked"]:
        lines.append("Also measured:")
        lines += _bullets(
            f"{one_line(r['name'])} {r['score']:.2f}: {'; '.join(map(sanitize_quote, r['why_not'][:2]))}"
            for r in data["also_checked"]
        )
    if note := data.get("coverage_note"):
        lines.append(f"[WARN] {one_line(note)}")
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
    return [f"Before the first pull request, Google says: {sanitize_quote(rule['quote'], 500)} {rule['url']}"] if rule else []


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
        lines.append(f"{s['start']} to {s['end']}, about {s['hours']} h: {one_line(s['name'])}")
        lines += _bullets(sanitize_quote(item, 400) if '"' in item else one_line(item) for item in s["items"])
        lines.append(f"  Done when: {one_line(s['done_when'])}")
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
            lines.append(f"  waiting {count(w['days'], 'day')}{late}: #{w['number']} {sanitize_quote(w['title'])} {w['url']}")
        lines.append(f"  Next: {r['next']}")
    return "\n".join(lines)


def _own_rule(data: dict[str, Any]) -> str:
    """The organisation's rule on AI in proposals, or whether anybody looked for one."""
    if rule := data["organisation_rule"]:
        return f"Organisation: AI-written proposals {rule['stance']}: {sanitize_quote(rule['quote'], 300)}"
    if repo := data["rules_read_for"]:
        return f"The pages read for {repo} say nothing about AI in proposals. That does not mean allowed."
    return "The organisation's own rules on AI were not read. Add --repo OWNER/NAME."


def proposal(data: dict[str, Any]) -> str:
    lines = [f"Proposal for {data['organisation'] or 'any organisation'}"]
    lines += [f"{d['at'][:10]}  {d['what']} [{d['evidence']}]" for d in data["dates"]]
    lines += [f"Google: {sanitize_quote(r['quote'], 500)} {r['url']}" for r in data["google_rules"][:2]]
    lines += _limit(data["proposal_rule"])
    lines.append(_own_rule(data))
    lines += [f"Its own page for applicants: {sanitize_quote(p['title'])} {p['url']}" for p in data["own_pages"]]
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
        lines += [f"CI {name}: {sanitize_quote(c, 240)} ({one_line(at)})" for c, at in needs[name][:3]]
    if needs["guides"]:
        lines.append(f"Guides: {', '.join(needs['guides'][:4])}")
    return "\n".join(lines)


def gaps(data: dict[str, Any]) -> str:
    lines = [f"{data['source']} [{data['evidence']}]"]
    if data["disabled_tests"]:
        lines.append("Disabled tests:")
        lines += _bullets(
            f"{t['file']}:{t['line']} ({t['count']}) {sanitize_quote(t['text'])}"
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
            f"{p['path']}: {p['notes']} notes, such as {p['examples'][0][0]}:{p['examples'][0][1]}"
            f" {sanitize_quote(p['examples'][0][2], 100)}"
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
    lines = [f"{data['verdict'].upper()}: #{data['issue']} {sanitize_quote(data['title'])} {data['url']} {data['evidence']}"]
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
            lines += [f"    {sanitize_quote(line, 300)}" for line in strip_controls(step["tail"]).splitlines()[-12:]]
    if data["tests"]:
        lines.append("  tests: " + ", ".join(f"{n} {k}" for k, n in data["tests"].items()))
    if bug := data.get("bug"):
        twice = " in both runs" if bug["verdict"] in ("reproduced", "not shown") else ""
        lines.append(f"  issue #{bug['issue']}: {bug['verdict']}{twice} [{bug['evidence']}]")
        if bug["runs"]:
            lines += [f"    {sanitize_quote(line, 300)}" for line in strip_controls(bug["runs"][-1]["tail"]).splitlines()[-5:]]
    return "\n".join([*lines, f"  disk {data['disk_mb']} MB, full log {data['log']}"])


def watching(data: dict[str, Any]) -> str:
    rows = [(w["kind"], w["subject"], w.get("interests", "")) for w in data["watching"]]
    return table(("kind", "subject", "interests"), rows) if rows else "Nothing is watched."


def alerts(data: dict[str, Any]) -> str:
    lines = [
        f"{a['at'][:16]}  {a['kind']} {one_line(a['subject'])}: {sanitize_quote(a['text'], 300)} {a['evidence'] or ''}".rstrip()
        for a in data["alerts"]
    ]
    lines += [f"could not check {sanitize_quote(p, 200)}" for p in data.get("problems", ())]
    return "\n".join(lines) or "No new alerts."

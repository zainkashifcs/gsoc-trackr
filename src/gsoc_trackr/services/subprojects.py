"""Umbrella organisations: which repositories their GSoC projects really worked on."""

from __future__ import annotations

from collections import Counter
from typing import Any
from urllib.parse import urlsplit

from gsoc_trackr.repo.facts import RepoFacts, load_facts, repo_in_link, store_facts, with_roots
from gsoc_trackr.repo.mapping import Link, Mapper, Project, true_links
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.organisations import OrgCard, archive_page, find
from gsoc_trackr.strategy.matching import PastProject

PREDICATE = "gsoc_repositories"


def past_projects(trackr: Trackr, card: OrgCard) -> list[PastProject]:
    rows = trackr.view.select("project", f"org:{card.id}")
    return [
        PastProject(
            id=r.value["id"],
            year=r.value["year"],
            title=r.value["title"],
            summary=r.value["summary"] or "",
            tags=tuple(r.value["tech_tags"]) + tuple(r.value["topic_tags"]),
            evidence=r.id,
            code_url=r.value["code_url"],
        )
        for r in rows
    ]


def _links(
    trackr: Trackr, card: OrgCard, projects: list[PastProject]
) -> tuple[list[Link], dict[str, RepoFacts], Counter[str]]:
    pairs = [
        (Project(p.id, f"org:{card.id}", p.year, p.title, p.summary, p.tags, p.evidence), name)
        for p in projects
        if (name := repo_in_link(p.code_url))
    ]
    trackr.need_token("Following project links to repositories")
    roots = with_roots(trackr.client, {name for _, name in pairs})
    links, dropped = true_links(pairs, roots)
    return links, {f.name.lower(): f for f in roots.values() if f}, dropped


def linked_repositories(trackr: Trackr, card: OrgCard) -> dict[str, Any]:
    """Repositories behind an organisation's archived projects, most used first. Stored, so asked only once."""
    projects = past_projects(trackr, card)
    subject = f"org:{card.id}"
    inputs = sorted(p.evidence for p in projects)
    known = trackr.view.select(PREDICATE, subject)
    if known and known[-1].value["projects"] == len(projects):
        return {**known[-1].value, "evidence": known[-1].id}
    links, facts, dropped = _links(trackr, card, projects)
    counts = Counter(link.repo for link in links)
    other_hosts = Counter(
        (urlsplit(p.code_url).hostname or "").removeprefix("www.")
        for p in projects
        if p.code_url and not repo_in_link(p.code_url)
    )
    rows = []
    for repo, number in counts.most_common():
        own = sorted((x.project for x in links if x.repo == repo), key=lambda p: (-p.year, p.title))
        about = facts[repo]
        rows.append(
            {
                "repo": about.name,
                "projects": number,
                "latest": own[0].year,
                "language": about.language,
                "stars": about.stars,
                "archived": about.archived,
                "description": about.description[:140],
                "examples": [[p.title, p.year, p.evidence_id] for p in own[:3]],
            }
        )
    value = {
        "projects": len(projects),
        "linked": len(links),
        "left_out": dict(dropped),
        "other_hosts": dict(other_hosts.most_common(5)),
        "repositories": rows,
    }
    if not inputs:
        return {**value, "evidence": None}
    seen = [facts[r] for r in counts]
    ids = store_facts(trackr.store, seen, observed_at=trackr.now) if seen else []
    evidence = trackr.store.add_derived(
        subject=subject, predicate=PREDICATE, value=value, inputs=[*inputs, *ids], method="links/1"
    )
    return {**value, "evidence": evidence}


def _unlinked(trackr: Trackr, card: OrgCard, rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Separate suggestions from verified counts. No network calls or invented evidence links."""
    projects = past_projects(trackr, card)
    unknown = [p for p in projects if not p.code_url]
    if not unknown:
        return []
    facts = {}
    for row in rows:
        saved = load_facts(trackr.view, row["repo"])
        if saved:
            facts[row["repo"].lower()] = saved[0]

    def query(p: PastProject) -> Project:
        return Project(
            p.id, card.id, p.year, p.title, p.summary, p.tags, p.evidence, card.website, card.ideas_url
        )

    links = [
        Link(query(p), repo.lower())
        for p in projects
        if (repo := repo_in_link(p.code_url)) and repo.lower() in facts
    ]
    mapper = Mapper({card.id: links}, {card.id: list(facts.values())}).fit()
    suggestions = []
    for project in sorted(unknown, key=lambda p: (-p.year, p.id))[:limit]:
        guesses = mapper.rank(query(project))
        suggestions.append(
            {
                "project": project.id,
                "evidence": project.evidence,
                "status": "experimental",
                "candidates": [{"repo": g.repo, "reasons": list(g.reasons)} for g in guesses[:3]],
            }
        )
    return suggestions


def subprojects(trackr: Trackr, name: str, *, limit: int = 15) -> dict[str, Any]:
    """Repositories that past projects of this organisation worked on, from their final code links."""
    card = find(trackr, name)
    found = linked_repositories(trackr, card)
    return {
        "id": card.id,
        "name": card.name,
        "archive_url": archive_page(card),
        **found,
        "total": len(found["repositories"]),
        "repositories": found["repositories"][:limit],
        "experimental": True,
        "unlinked": _unlinked(trackr, card, found["repositories"], limit),
        "note": (
            "Repository counts use archived code links, following forks to their original repositories. "
            "Suggestions for projects without links are experimental and uncertain. "
            "The correct repository may be missing. Suggestions never contribute to the counts."
        ),
    }

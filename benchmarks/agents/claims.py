"""Draw claims with a source from the answers and fetch the sources, PROTOCOL.md section 8.

    python benchmarks/agents/claims.py --runs DIR --out FILE

Each row holds the claim, its link, and the part of the source that shares most words with the claim. A
judge who does not know the arm then labels it supports, contradicts or not found. Pages that hold their text
in a script, such as files on GitHub and the pages of Google's archive, are read from the plain file or from
the data behind them.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).parents[1]))

import check_issue  # noqa: E402
import ledger  # noqa: E402

PER_ANSWER = 8
SEED = "claims-1"
# A closing bracket ends a link unless it was opened inside it, as in ".../Summer-of-Code-(GSoC)-2026".
LINK = re.compile(r"https?://(?:[^\s<>\"'`\])}(]|\([^\s<>\"'`()]*\))+")
FACT = re.compile(r"\d|[\"“][^\"”]{12,}[\"”]")
GITHUB_ITEM = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/(issues|pull)/(\d+)")
GITHUB_FILE = re.compile(r"https://github\.com/([^/]+/[^/]+)/(?:blob|raw)/([^?#]+)")
GITHUB_WIKI = re.compile(r"https://github\.com/([^/]+/[^/]+)/wiki(?:/([^/?#]+))?/?")
GITHUB_FRONT = re.compile(r"https://github\.com/([^/?#]+/[^/?#]+)/?(?:\?[^#]*)?")
GITLAB_FILE = re.compile(r"(https://[^/]+/.+?/-)/blob/([^?#]+)")
GSOC = "https://summerofcode.withgoogle.com"
GSOC_ORGANISATION = re.compile(rf"{GSOC}/(archive|programs)/(\d{{4}})/organizations/([\w-]+)/?")
GSOC_LIST = re.compile(rf"{GSOC}/(archive|programs)/(\d{{4}})(?:/organizations|/projects)?/?")
GSOC_PROJECT = re.compile(rf"{GSOC}/(archive|programs)/(\d{{4}})/projects/([\w-]+)/?")
EXCERPT = 6000
BUSY = (429, 500, 502, 503, 504)
PAUSES = (15, 60)  # seconds before a busy server is asked again
GSOC_OTHER = re.compile(rf"{GSOC}/programs/(\d{{4}})/[\w/-]+")


def sentences(answer: str) -> list[str]:
    parts = []
    for line in answer.splitlines():
        line = line.strip(" \t#>*-|")
        # A link may hold full stops, so only a stop before a space or the end closes a sentence.
        parts += [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", line) if p.strip()]
    return parts


def claims(answer: str) -> tuple[list[tuple[str, str]], int]:
    """``(sentence, link)`` pairs, and how many sentences state a number or a quotation without any link."""
    found, bare = [], 0
    for sentence in sentences(answer):
        links = [link.rstrip(".,;:") for link in LINK.findall(sentence)]
        words = LINK.sub("", sentence)
        if links and len(re.findall(r"[A-Za-z]{3,}", words)) >= 4:
            found += [(sentence, link) for link in dict.fromkeys(links)]
        elif not links and FACT.search(words):
            bare += 1
    return found, bare


def draw(pairs: list[tuple[str, str]], name: str) -> list[tuple[str, str]]:
    rng = random.Random(hashlib.sha256(f"{SEED}|{name}".encode()).hexdigest())
    return rng.sample(pairs, min(PER_ANSWER, len(pairs)))


def readable_address(link: str) -> str:
    """The plain file behind a page that shows it inside an application."""
    link = link.partition("#")[0]
    if file := GITHUB_FILE.fullmatch(link):
        return f"https://raw.githubusercontent.com/{file[1]}/{file[2]}"
    if wiki := GITHUB_WIKI.fullmatch(link):
        return f"https://raw.githubusercontent.com/wiki/{wiki[1]}/{wiki[2] or 'Home'}.md"
    if file := GITLAB_FILE.fullmatch(link):
        return f"{file[1]}/raw/{file[2]}"
    return link


def fetch(address: str) -> str:
    if urlsplit(address).scheme not in ("http", "https"):
        raise ValueError("not a web address")
    request = urllib.request.Request(address, headers={"User-Agent": "source-check"})  # noqa: S310
    for pause in (*PAUSES, None):
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:  # noqa: S310
                return reply.read(20_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as problem:
            if pause is None or problem.code not in BUSY:
                raise
        time.sleep(pause)
    raise AssertionError("not reached")


def github_item(repo: str, kind: str, number: str) -> str:
    """State, text and discussion of an issue, and for a pull request also whether and by whom it was merged."""
    wanted = ("title", "state", "created_at", "closed_at", "body")
    issue, _ = check_issue.get(f"/repos/{repo}/issues/{number}")
    about = {
        **{k: issue[k] for k in wanted},
        "author": (issue["user"] or {}).get("login"),
        "labels": [x["name"] for x in issue["labels"]],
        "assignees": len(issue["assignees"]),
    }
    comments = check_issue.everything(f"/repos/{repo}/issues/{number}/comments")
    if kind == "pull" or "pull_request" in issue:
        pull, _ = check_issue.get(f"/repos/{repo}/pulls/{number}")
        merger = (pull["merged_by"] or {}).get("login")
        about |= {**{k: pull[k] for k in ("merged", "merged_at", "draft")}, "merged_by": merger}
        comments += check_issue.everything(f"/repos/{repo}/pulls/{number}/reviews")
    texts = [f"{(c.get('user') or {}).get('login')}: {c['body']}" for c in comments if c["body"]]
    return "\n\n".join([json.dumps(about, ensure_ascii=False), *texts])


def github_front(repo: str) -> str:
    """What the front page of a repository shows: its description, counts and readme."""
    about, _ = check_issue.get(f"/repos/{repo}")
    wanted = ("full_name", "description", "homepage", "language", "topics", "stargazers_count", "forks_count",
              "open_issues_count", "archived", "created_at", "pushed_at")  # fmt: skip
    facts = json.dumps({k: about.get(k) for k in wanted}, ensure_ascii=False)
    try:
        return f"{facts}\n\n{fetch(f'https://raw.githubusercontent.com/{repo}/HEAD/README.md')}"
    except urllib.error.HTTPError:
        return facts


def gsoc_data(place: str, year: str, what: str) -> Any:
    base = f"{GSOC}/api/archive/programs/{year}" if place == "archive" else f"{GSOC}/api/program/{year}"
    return json.loads(fetch(f"{base}/{what}/"))


def gsoc_page(link: str) -> str | None:
    """The data that the pages of Google's programme site load after they open, or None for another page."""
    link = link.partition("#")[0].partition("?")[0]
    if one := GSOC_ORGANISATION.fullmatch(link):
        listed = gsoc_data(one[1], one[2], "organizations")
        about = next((o for o in listed if o.get("slug") == one[3]), None)
        if about is None:
            return f"The list of {one[2]} has no organisation with the address name {one[3]}."
        projects = gsoc_data(one[1], one[2], "projects") if one[1] == "archive" else []
        own = [
            p
            for p in projects
            if p.get("organization_slug") == one[3] or p.get("organization_name") == about["name"]
        ]
        facts = {**about, "year": int(one[2]), "number_of_projects": len(own) if projects else None}
        titles = [f"{p.get('title')}: {p.get('abstract_short') or ''}" for p in own]
        return "\n".join([json.dumps(facts, ensure_ascii=False), *titles])
    if one := GSOC_PROJECT.fullmatch(link):
        found = [
            p
            for p in gsoc_data(one[1], one[2], "projects")
            if one[3] in (p.get("uid"), p.get("slug"), str(p.get("id")))
        ]
        return json.dumps(found, ensure_ascii=False)
    if one := GSOC_LIST.fullmatch(link):
        names = [o.get("name") for o in gsoc_data(one[1], one[2], "organizations")]
        about = f"\n\n{fetch(f'{GSOC}/api/program/{one[2]}/')}" if one[1] == "programs" else ""
        return f"{len(names)} organisations took part in {one[2]}: " + ", ".join(map(str, names)) + about
    if one := GSOC_OTHER.fullmatch(link):
        return fetch(f"{GSOC}/api/program/{one[1]}/")
    return None


def source_text(link: str) -> str:
    if item := GITHUB_ITEM.match(link):
        return github_item(*item.groups())
    if front := GITHUB_FRONT.fullmatch(link.partition("#")[0]):
        return github_front(front[1])
    if link.startswith(GSOC) and (data := gsoc_page(link)) is not None:
        return data
    address, page_itself = readable_address(link), link.partition("#")[0]
    try:
        page = fetch(address)
        if address != page_itself:
            return page
    except urllib.error.HTTPError as problem:
        # Some wikis have no plain files. Their text stands in the page.
        if problem.code != 404 or not GITHUB_WIKI.fullmatch(page_itself):
            raise
        page = fetch(page_itself)
    page = re.sub(r"(?is)<(script|style|svg)\b.*?</\1>", " ", page)
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def closest(text: str, claim: str, limit: int = EXCERPT) -> str:
    """The stretch of the source that shares the most different words with the claim."""
    if len(text) <= limit:
        return text
    wanted = {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", LINK.sub("", claim))}
    starts = range(0, len(text) - limit // 2, limit // 2)
    return max(
        (text[s : s + limit] for s in starts),
        key=lambda part: len(wanted & {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", part)}),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    if options.out.exists():
        raise SystemExit("The claims of this batch are drawn already.")
    rows, texts = [], {}
    files = ledger.runs_as_logged(options.runs)
    for file in files:
        run = json.loads(file.read_text(encoding="utf-8"))
        name = f"{run['agent']}-{run['arm']}-{run['task']}-{run['repeat']}"
        pairs, bare = claims(run["answer"])
        chosen = draw(pairs, name)
        for claim, link in chosen:
            if link not in texts:
                try:
                    texts[link] = source_text(link)
                except (KeyError, ValueError, OSError) as problem:
                    texts[link] = None
                    sys.stderr.write(f"{link}: {problem}\n")
            text = texts[link]
            rows.append({"run": name, "claim": claim, "link": link, "label": None if text else "unreachable",
                         "excerpt": closest(text, claim) if text else None})  # fmt: skip
        rows.append({"run": name, "linked_claims": len(pairs), "facts_without_link": bare})
    options.out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    ledger.note(
        "agent-claims", batch=options.runs.name, inputs=ledger.manifest(files),
        sha256=ledger.freeze.digest(options.out), sources=len(texts),
        unreachable=sum(text is None for text in texts.values()),
    )  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())

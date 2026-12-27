"""Policy extraction against the answer key, PROTOCOL.md section 7.

    uv run python benchmarks/run_policy.py --home TRACKR_HOME [--without-rivals]

The key, benchmarks/policy_key.json, was written by a reviewer who had not seen Trackr's answers:
``{"projects": {"LLVM": {"code": {"label": "allowed", "quote": "...", "url": "..."}, ...}}}``.
Trackr gets the repository below and the ideas page that Google's archive lists for 2026. Nothing else.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.error
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "agents")]

import ledger  # noqa: E402
import policy_rivals  # noqa: E402
from claims import fetch as read_address  # noqa: E402
from claims import readable_address  # noqa: E402

from gsoc_trackr.services.context import Trackr  # noqa: E402
from gsoc_trackr.services.organisations import find  # noqa: E402
from gsoc_trackr.services.repositories import policy  # noqa: E402

KEY = HERE / "policy_key.json"
# Organisation in the archive, the repository where the project lives, and its official mirror on GitHub for
# tools that read GitHub only.
PROJECTS: Mapping[str, dict[str, str]] = {
    "LLVM": {"organisation": "LLVM Compiler Infrastructure", "home": "llvm/llvm-project"},
    "CGAL": {"organisation": "CGAL Project", "home": "CGAL/cgal"},
    "VideoLAN": {
        "organisation": "VideoLAN",
        "home": "code.videolan.org/videolan/vlc",
        "github": "videolan/vlc",
    },
    "ns-3": {
        "organisation": "The ns-3 Network Simulator Project",
        "home": "gitlab.com/nsnam/ns-3-dev",
        "github": "nsnam/ns-3-dev-git",
    },
    "MariaDB": {"organisation": "MariaDB", "home": "MariaDB/server"},
    "CERN-HSF ROOT": {"organisation": "CERN-HSF", "home": "root-project/root"},
    "OpenCV": {"organisation": "OpenCV", "home": "opencv/opencv"},
    "pgRouting": {"organisation": "OSGeo", "home": "pgRouting/pgrouting"},
    "HPX": {"organisation": "STE||AR Group", "home": "TheHPXProject/hpx"},
    "P4": {"organisation": "The P4 Language Consortium", "home": "p4lang/p4c"},
}
SEEN_WHILE_BUILDING = ("CGAL", "VideoLAN")
STANCES = ("banned", "restricted", "allowed", "mentioned", "not stated")
LABELS = {
    "code": STANCES,
    "pull_request_text": STANCES,
    "proposal": STANCES,
    "disclosure": ("required", "mentioned", "not stated"),
    "early_contact": STANCES,
}
TOPICS = tuple(LABELS)
AI_TOPICS = TOPICS[:4]
RUN_OF_WORDS = 8
GONE = (404, 410)


def words(text: str) -> list[str]:
    """Words only: markup, link targets and line breaks do not change what a sentence says."""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)|`([^`<]*?)(?:<[^>]*>)?`_*", lambda m: m[1] or m[2] or "", text)
    return re.findall(r"\w+", text.lower())


def within(quote: Sequence[str], page: Sequence[str]) -> bool:
    return bool(quote) and f" {' '.join(quote)} " in f" {' '.join(page)} "


def read(url: str, sleep: Callable[[float], None] = time.sleep) -> list[str] | bool | None:
    """The words of a page. False if there is no such page, None if its server cannot be reached now."""
    for attempt in range(2):
        try:
            return words(read_address(readable_address(url)))
        except urllib.error.HTTPError as problem:
            if problem.code in GONE:
                return False
        except ValueError:
            return False  # not an address
        except OSError:
            pass
        if not attempt:
            sleep(10)
    return None


def quoted_there(quote: str, url: str, pages: dict[str, list[str] | bool | None]) -> bool | None:
    """Whether the words stand at the address. None if the server cannot be reached, which is reported."""
    if url not in pages:
        pages[url] = read(url)
    page = pages[url]
    return within(words(quote), page) if isinstance(page, list) else page


def check_key(key: Mapping[str, Any]) -> None:
    """Stop on a key that could not be scored, rather than count its slips as Trackr's."""
    wrong = [
        f"{name}, {topic}"
        for name in PROJECTS
        for topic, labels in LABELS.items()
        if (entry := key.get(name, {}).get(topic, {})).get("label") not in labels
        or (entry["label"] != "not stated" and not (entry.get("quote") and entry.get("url")))
    ]
    if wrong:
        raise SystemExit(f"The answer key has no usable entry for: {'; '.join(wrong)}")


def compare(
    ours: Mapping[str, Mapping[str, Any]],
    key: Mapping[str, Mapping[str, Any]],
    pages: dict[str, list[str] | bool | None],
) -> dict[str, Any]:
    """A label agrees if it is the key's and, unless it is "not stated", a quotation behind it was found."""
    rows, errors = {}, 0
    for topic in TOPICS:
        found, wanted = ours[topic], key[topic]["label"]
        checked = [(q, quoted_there(q["quote"], q["url"], pages)) for q in found["quotes"]]
        invented = [q["quote"] for q, there in checked if there is False]
        supported = found["stance"] == "not stated" or any(there for _, there in checked)
        agree = found["stance"] == wanted and supported
        errors += (not agree) + 2 * len(invented)
        rows[topic] = {
            "radar": found["stance"],
            "key": wanted,
            "agree": agree,
            "supported": supported,
            "not_at_the_address": invented,
            "address_not_reached": [q["url"] for q, there in checked if there is None],
        }
    return {"topics": rows, "agree": sum(r["agree"] for r in rows.values()), "errors": errors}


def total(found: Mapping[str, Mapping[str, Any]], leave_out: tuple[str, ...] = ()) -> dict[str, int]:
    chosen = [row for name, row in found.items() if name not in leave_out]
    return {
        "questions": len(TOPICS) * len(chosen),
        "agree": sum(row["agree"] for row in chosen),
        "errors": sum(row["errors"] for row in chosen),
        "invented_quotations": sum(
            len(t["not_at_the_address"]) for r in chosen for t in r["topics"].values()
        ),
    }


def always_silent(key: Mapping[str, Mapping[str, Any]]) -> int:
    """How often the answer "not stated" to everything would be right."""
    return sum(key[name][topic]["label"] == "not stated" for name in PROJECTS for topic in TOPICS)


def shows(quote: str, texts: Sequence[str]) -> bool:
    """Whether an output holds eight words in a row of the key's quotation, or all of a shorter one."""
    wanted = words(quote)
    size = min(RUN_OF_WORDS, len(wanted))
    runs = [wanted[i : i + size] for i in range(len(wanted) - size + 1)]
    return any(within(run, page) for page in map(words, texts) for run in runs)


def passages(output: Mapping[str, Any], key: Mapping[str, Mapping[str, Any]]) -> dict[str, bool]:
    """For each AI rule in the key: does the output put its text in front of the reader?"""
    texts = [q["quote"] for q in output.get("quotes", []) if not q.get("summary")]
    texts += [f["text"] for f in output.get("files", [])]
    stated = [t for t in AI_TOPICS if key[t]["label"] != "not stated"]
    return {topic: shows(key[topic]["quote"], texts) for topic in stated}


def judge_rival(
    output: Mapping[str, Any],
    key: Mapping[str, Mapping[str, Any]],
    pages: dict[str, list[str] | bool | None],
) -> dict[str, Any]:
    quotes = [q for q in output.get("quotes", []) if not q.get("summary")]
    # A shortened quotation ends in dots. Only what stands before them can be looked up.
    there = [quoted_there(q["quote"].removesuffix("..."), q["url"], pages) for q in quotes]
    labels = output.get("labels", {})
    return {
        "error": output.get("error"),
        "characters": output.get("characters", 0),
        "passages": passages(output, key),
        "not_at_the_address": [q["quote"] for q, found in zip(quotes, there, strict=True) if found is False],
        "labels": {t: {"given": list(g), "key": key[t]["label"], "agree": key[t]["label"] in g}
                   for t, g in labels.items()},
    }  # fmt: skip


def shown(rows: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Sum of one tool over the projects."""
    found = [hit for row in rows.values() for hit in row["passages"].values()]
    labels = [label["agree"] for row in rows.values() for label in row.get("labels", {}).values()]
    return {
        "rules_in_the_key": len(found),
        "passages_shown": sum(found),
        "characters_per_project": round(sum(row["characters"] for row in rows.values()) / len(rows)),
        "invented_quotations": sum(len(row["not_at_the_address"]) for row in rows.values()),
        "labels": len(labels),
        "labels_agree": sum(labels),
        "projects_failed": [name for name, row in rows.items() if row.get("error")],
    }


def as_output(topics: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Trackr's answer in the form of the other tools, for the passages and the two labels they share."""
    told = {t: topics[t] for t in AI_TOPICS}
    quotes = [q for topic in told.values() for q in topic["quotes"]]
    labels = {t: (told[t]["stance"],) for t in ("code", "disclosure")}
    return {"quotes": quotes, "labels": labels, "characters": len(json.dumps(told, ensure_ascii=False))}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--without-rivals", action="store_true")
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started = time.monotonic()
    key = json.loads(KEY.read_text(encoding="utf-8"))["projects"]
    check_key(key)
    trackr, pages, found, answers = Trackr(options.home), {}, {}, {}
    for name, project in PROJECTS.items():
        ideas = find(trackr, project["organisation"]).ideas_url
        answers[name] = policy(trackr, project["home"], pages=[ideas] if ideas else [])
        found[name] = compare(answers[name]["topics"], key[name], pages)
    ours = {n: judge_rival(as_output(answers[n]["topics"]), key[n], pages) for n in PROJECTS}
    tools, outputs = {"gsoc-trackr": ours}, {}
    for tool, about in {} if options.without_rivals else policy_rivals.TOOLS.items():
        policy_rivals.install(about)
        outputs[tool] = {n: policy_rivals.ask(about, {"github": p["home"], **p}) for n, p in PROJECTS.items()}
        tools[tool] = {n: judge_rival(outputs[tool][n], key[n], pages) for n in PROJECTS}
    result = {
        "key_sha256": ledger.freeze.digest(KEY),
        "all_projects": total(found),
        "without_projects_seen_while_building": total(found, SEEN_WHILE_BUILDING),
        "not_stated_to_everything_would_agree": always_silent(key),
        "tools": {tool: shown(rows) for tool, rows in tools.items()},
        "projects": found,
        "by_tool": tools,
        "radar_answers": answers,
    }
    path = ledger.record("policy", result, note=options.note, seconds=time.monotonic() - started)
    # Files of other projects are not ours to pass on, so the raw outputs stay out of the repository.
    raw = options.home / f"{path.stem}-other-tools.json"
    raw.write_text(json.dumps(outputs, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

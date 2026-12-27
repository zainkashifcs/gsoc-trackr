"""Write the tables of RESULTS.md and of the README from the files in benchmarks/results/.

    uv run python docs/results_page.py

Text stays as it is. Everything between ``<!-- table NAME -->`` and ``<!-- end -->`` is replaced.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
PAGES = (ROOT / "README.md", ROOT / "docs" / "RESULTS.md")
RESULTS = ROOT / "benchmarks" / "results"
FILES = {
    "forecast": "forecast-2026-12-26T052558Z.json",
    "claims": "forecast-claims-2026-12-27T033201Z.json",
    "themes": "themes-2026-12-26T045220Z.json",
    "repositories": "repositories-2026-12-26T051409Z.json",
    "rates": "rival-rates-2026-12-26T082321Z.json",
    "mapping": "mapping-2026-12-27T040343Z.json",
    "policy": "policy-2026-12-26T053227Z.json",
    "founding": "founding-2026-12-27T035429Z.json",
    "judging": "agent-judging-2026-12-27T084525Z.json",
    "measures": "agent-measures-2026-12-27T131606Z.json",
    "window": "window-2026-12-27T083944Z.json",
    "interests": "interests-2026-12-27T161200Z.json",
    "forecast again": "forecast-2026-12-27T155931Z.json",
    "claims again": "forecast-claims-2026-12-27T160232Z.json",
    "themes again": "themes-2026-12-27T160230Z.json",
    "repositories again": "repositories-2026-12-27T160808Z.json",
    "mapping again": "mapping-2026-12-27T165216Z.json",
    "interests again": "interests-2026-12-27T165818Z.json",
}
ARMS = {
    "A0": "no tool",
    "A1": "anandkaranubc/git-into-gsoc",
    "A2": "rabbive/contrib-scout",
    "A3": "**Trackr**",
}
MODELS = {
    "radar-v2": "**Trackr, version 2**",
    "radar-v1.1": "Trackr, version 1.1",
    "B3": "B3, small regression on streak and years",
    "B2": "B2, return rate at the same streak length",
    "B1": "B1, average return rate",
    "B0": "B0, same as last year",
}
TOOLS = {
    "C1": "git-into-gsoc, its ranking formula",
    "C2a": "ChetanDevv06/gsoc-2027-org-predictor, as it trains itself",
    "C2b": "the same, with all years from 2009",
    "C3": "starDust1703/Orglytics",
    "C4": "hemant-rgb/gsoc-2027-radar, for the organisations it lists",
    "C4x": "the same, its order for all",
    "C5": "AmrendraTheCoder/orgscout, its reliability part",
    "C6": "bhanu2006-24/GSOC-planner",
}
STRATA = {"incumbent": "took part last year", "dormant": "away last year", "all": "both"}
# Fewer first pull requests than this give a range that says nothing.
FEW = 5
TOPICS = ("code", "pull_request_text", "proposal", "disclosure", "early_contact")
SCALES = ("relevance", "support", "usability", "honesty", "correctness")
MEASURES = {
    "share_of_offered_issues_free": ("Offered issues that were really free", "{:.0%}"),
    "share_of_claims_supported": ("Checked sentences that their link supports", "{:.0%}"),
    "calls": ("Tool calls", "{:.0f}"),
    "input_tokens": ("New input tokens", "{:,.0f}"),
    "cached_input_tokens": ("Input tokens read again from the cache", "{:,.0f}"),
    "output_tokens": ("Output tokens", "{:,.0f}"),
    "seconds": ("Seconds", "{:.0f}"),
}


def result(name: str) -> dict[str, Any]:
    return json.loads((RESULTS / FILES[name]).read_text(encoding="utf-8"))["result"]


def table(head: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def percent(value: float | None) -> str:
    return "unknown" if value is None else f"{value:.0%}"


def curve(found: Sequence[float] | None, cases: int) -> str:
    if cases < FEW:
        return "too few"
    if found is None:
        return "unknown"
    estimate, low, high = found
    return f"{estimate:.0%} ({low:.0%} to {high:.0%})"


def verdict(met: bool, worse: bool) -> str:
    return "Trackr better" if met else "Trackr worse" if worse else "no measurable difference"


def average_scores() -> dict[str, float]:
    return {arm: sum(s.values()) / len(s) for arm, s in result("judging")["first_family"]["scales"].items()}


def summary() -> str:
    held = result("forecast")["hold_out"]["incumbent"]["brier"]
    rule = min((held[m], name.split(",")[0]) for m, name in MODELS.items() if m.startswith("B"))
    rivals = [found["incumbent"] for found in result("claims")["tools"].values()]
    better, worse = (sum(r[k] for r in rivals) for k in ("claim_rule_met", "worse_by_the_same_rule"))
    theme, found, repos, rules = (result(n) for n in ("themes", "mapping", "repositories", "policy"))
    five = result("interests")["among_the_first"]["5"]
    ahead = theme["comparisons"]["T1"]
    same = [all(r["agree"].values()) for r in repos["against_reference"].values()]
    noticed = "noticed" if repos["positive_case"]["passed"] else "**missed**"
    judged = average_scores()
    rows = [
        ["Does an agent give better advice with it?", f"**no**, {judged['A3']:.2f} of 4 points",
         f"{judged['A0']:.2f} without a tool, {judged['A1']:.2f} and {judged['A2']:.2f} with two other tools."
         " One of two planned rounds, one of two judges, and an earlier version of Trackr"],
        ["Will an organisation from last year come back? Target years 2022 to 2026",
         f"Brier score {held['radar-v2']:.3f}, lower is better",
         f"{rule[0]:.3f} for the best simple rule, no measurable difference. Better than {better} of {len(rivals)}"
         f" methods taken from other tools, worse than {worse or 'none'}"],
        ["Do somebody's interests lead to the right organisation?", f"among the first five in {percent(five['radar'])}",
         f"{percent(five['topics'])} for a search in the names and topics of organisations"],
        ["Which themes will its projects have?", f"Brier score {theme['means']['themes-v1']['brier']:.3f}",
         f"{theme['means']['T1']['brier']:.3f} for the best simple rule. Better in {ahead['years_better']} of"
         f" {ahead['years']} years"],
        ["Which repository did a past project work on?", f"first guess right in {percent(found['top1']['radar'])}",
         f"{percent(found['top1']['M1'])} for the best simple rule"],
        ["Are newcomers' pull requests counted correctly?", f"yes in {sum(same)} of {len(same)} repositories",
         "an independent program"],
        ["Does it notice within 30 days that a project changed its rules?", noticed, "one change known in advance"],
        ["What do the rules say about AI and early contact?",
         f"{rules['all_projects']['agree']} of {rules['all_projects']['questions']} answers right",
         f"{rules['not_stated_to_everything_would_agree']} for always saying \"not stated\""],
    ]  # fmt: skip
    return table(["Question", "Trackr", "Compared with"], rows)


def forecast_models() -> str:
    held = result("forecast")["hold_out"]
    return table(
        ["Method", *(f"{text}" for text in STRATA.values())],
        [[name, *(f"{held[s]['brier'][m]:.3f}" for s in STRATA)] for m, name in MODELS.items()],
    )


def forecast_differences() -> str:
    held = result("forecast")["hold_out"]

    def cell(stratum: str, model: str) -> str:
        d = held[stratum]["comparisons"][model]
        met = d["high"] < 0 and -d["relative"] >= 0.02
        return f"{d['mean']:+.4f} ({d['low']:+.4f} to {d['high']:+.4f}), {verdict(met, d['low'] > 0)}"

    rows = [[m, *(cell(s, m) for s in STRATA)] for m in ("B3", "B2", "B1", "B0")]
    return table(["Version 2 minus", *STRATA.values()], rows)


def forecast_tools() -> str:
    tools = result("claims")["tools"]
    rows = []
    for key, name in TOOLS.items():
        for stratum, found in tools[key].items():
            measure = {"brier": "Brier score", "auc": "AUC"}[found["judged_by"]]
            rows.append(
                [name, STRATA[stratum], measure, f"{found['radar']:.3f}", f"{found['other']:.3f}",
                 verdict(found["claim_rule_met"], found["worse_by_the_same_rule"])]
            )  # fmt: skip
            name = ""
    return table(["Tool", "Organisations", "Judged by", "Trackr", "Tool's method", "Outcome"], rows)


def reliability() -> str:
    bins = result("forecast")["strata"]["incumbent"]["models"]["radar-v2"]["reliability"]
    rows = [
        [f"{b['bin'].split('-')[0]} to {b['bin'].split('-')[1]}", b["n"], percent(b["forecast"]), percent(b["observed"])]
        for b in bins
    ]  # fmt: skip
    return table(["Forecast between", "Cases", "Average forecast", "Took part again"], rows)


def themes() -> str:
    found = result("themes")
    names = {"themes-v1": "**Trackr**", "T1": "T1, how often the organisation had the theme", "T0": "T0, same as last year"}  # fmt: skip
    rows = [
        [name, f"{found['means'][m]['brier']:.4f}", percent(found["means"][m]["recall_top5"]),
         "" if m == "themes-v1" else f"{found['comparisons'][m]['years_better']} of {found['comparisons'][m]['years']}"]
        for m, name in names.items()
    ]  # fmt: skip
    return table(
        ["Method", "Brier score", "Real themes among the first five", "Years Trackr was better"], rows
    )


def newcomers() -> str:
    found, rates = result("repositories"), result("rates")["against_reference"]
    rows = []
    for repo, about in found["repositories"].items():
        g, same = about["group"], found["against_reference"][repo]["agree"]
        rows.append(
            [repo, g["size"], g["merged"], g["closed_unmerged"], g["still_open"], g["answered_by_maintainer"],
             "all five numbers" if all(same.values()) else ", ".join(k for k, v in same.items() if not v) + " differ",
             f"{rates[repo]['newcomers']}, {rates[repo]['rate']:.0%}"]
        )  # fmt: skip
    return table(
        ["Repository", "First pull requests", "Merged", "Closed", "Open", "Answered by a maintainer",
         "Agrees with the reference", "contrib-scout: first-timers, merge rate"],
        rows,
    )  # fmt: skip


def mapping() -> str:
    found = result("mapping")
    names = {"radar": "**Trackr**", "M1": "M1, repository name in the title, else the most used one", "M0": "M0, the organisation's most used repository"}  # fmt: skip
    rows = []
    for key, name in names.items():
        gain = found.get(f"top1_gain_over_{key}")
        change = "" if gain is None else f"{gain['mean']:+.1%} ({gain['low']:+.1%} to {gain['high']:+.1%})"
        rows.append([name, percent(found["top1"][key]), percent(found["top3"][key]), change])
    return table(
        ["Method", "First guess right", "Among the first three", "Trackr's gain on the first guess"], rows
    )


def interests() -> str:
    found = result("interests")
    names = {
        "radar": "**Trackr**",
        "projects": "past projects alone, as Trackr did before",
        "topics": "search in the names and topics of organisations",
    }
    rows = []
    for key, name in names.items():
        gain = found["gain_in_the_first_five"].get(key)
        change = "" if gain is None else f"{gain['mean']:+.1%} ({gain['low']:+.1%} to {gain['high']:+.1%})"
        rows.append([name, *(percent(found["among_the_first"][n][key]) for n in ("1", "5", "10")), change])
    head = [
        "Method",
        "First",
        "Among the first five",
        "Among the first ten",
        "Trackr's gain in the first five",
    ]
    return table(head, rows)


def policy_tools() -> str:
    tools = result("policy")["tools"]
    rows = []
    for name, t in tools.items():
        labels = f"{t['labels_agree']} of {t['labels']}" if t["labels"] else "gives no labels"
        rows.append(
            ["**Trackr**" if name == "gsoc-radar" else name, f"{t['passages_shown']} of {t['rules_in_the_key']}",
             f"{t['characters_per_project']:,}", labels, t["invented_quotations"]]
        )  # fmt: skip
    return table(
        ["Tool", "AI rules whose text it shows", "Characters printed per project", "Labels right (code, disclosure)",
         "Quotations not found at their address"],
        rows,
    )  # fmt: skip


def policy_topics() -> str:
    projects = result("policy")["projects"]
    rows = []
    for topic in TOPICS:
        answers = {name: p["topics"][topic] for name, p in projects.items()}
        wrong = [f"{n} ({a['radar']}, key: {a['key']})" for n, a in answers.items() if not a["agree"]]
        rows.append(
            [topic.replace("_", " "), f"{len(answers) - len(wrong)} of {len(answers)}", ", ".join(wrong)]
        )
    return table(["Question", "Right", "Wrong"], rows)


def agent_scales() -> str:
    found, averages = result("judging")["first_family"], average_scores()

    def less(part: str, arm: str) -> str:
        if arm not in found[part]:
            return ""
        d = found[part][arm]["both_judges"]
        return f"{d['mean']:+.2f} ({d['low']:+.2f} to {d['high']:+.2f})"

    rows = [
        [name, *(f"{found['scales'][arm][s]:.2f}" for s in SCALES), f"{averages[arm]:.2f}",
         less("all", arm), less("recommendations", arm)]
        for arm, name in ARMS.items()
    ]  # fmt: skip
    against = [f"Trackr minus it, {tasks}" for tasks in ("12 tasks", "6 recommendations")]
    return table(["Answers with", *map(str.capitalize, SCALES), "Average", *against], rows)


def agent_measures() -> str:
    found = result("measures")["by_arm"]
    rows = [
        [name, *(form.format(found[measure][arm]) for arm in ARMS)]
        for measure, (name, form) in MEASURES.items()
    ]
    return table(["Average per task", *ARMS.values()], rows)


def window() -> str:
    rows = []
    for r in result("window")["repositories"]:
        label = f" (label `{r['label']}`)" if r["label"] else ""
        quick, full = map(set, r["differences"].get("numbers", ((), ())))
        people = max(len(full - quick), len(quick - full))
        outcome = f"{people} of {r['first_pull_requests']} people differ" if r["differences"] else "the same"
        rows.append(
            [r["repository"] + label, f"{r['looked_through']:,}", r["read_in_full"], f"{r['seconds']:.0f}", outcome]
        )  # fmt: skip
    head = [
        "Repository",
        "Pull requests in the time",
        "Read in full",
        "Seconds",
        "Against reading all in full",
    ]
    return table(head, rows)


def founding() -> str:
    rows = []
    for r in result("founding")["repositories"]:
        first, label = r["first"], f" (label `{r['label']}`)" if r["label"] else ""
        change = " and ".join(f"{c['what']} since {c['since']}" for c in r["changes"])
        rows.append(
            [r["founding_rank"], r["repository"].split("/", 1)[1] if "." in r["repository"].split("/")[0] else r["repository"],
             first["opened"], first["merged"], first["closed_unmerged"], first["still_open"],
             curve(first["answered_within_7_days"], first["opened"]), curve(first["merged_within_30_days"], first["opened"]), change or "none"]
        )  # fmt: skip
        rows[-1][1] += label
    return table(
        ["Rank in the example", "Repository", "First pull requests", "Merged", "Closed", "Open", "Answered in 7 days",
         "Merged in 30 days", "Change alert"],
        rows,
    )  # fmt: skip


def leaves(value: Any, path: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Every single value of a result with the way to it."""
    if isinstance(value, dict | list):
        for key, part in value.items() if isinstance(value, dict) else enumerate(value):
            yield from leaves(part, (*path, str(key)))
    else:
        yield path, value


def rerun() -> str:
    rows = []
    for name in ("forecast", "claims", "themes", "repositories", "mapping", "interests"):
        first, again = (dict(leaves(result(n))) for n in (name, f"{name} again"))
        apart = sorted(p for p in first.keys() | again.keys() if first.get(p) != again.get(p))
        gaps = [abs(first[p] - again[p]) for p in apart if isinstance(first.get(p), float) and p in again]
        where = ", ".join(dict.fromkeys(p[0].replace("_", " ") for p in apart))
        largest = f", by {max(gaps):.3f} at most" if gaps else ""
        rows.append([name, f"{len(first):,}", len(apart) or "none", where + largest])
    return table(["Benchmark", "Values", "Different", "Which"], rows)


# Each table and the result files it is made from.
TABLES: dict[str, tuple[Callable[[], str], tuple[str, ...]]] = {
    "summary": (
        summary,
        ("judging", "forecast", "claims", "interests", "themes", "mapping", "repositories", "policy"),
    ),
    "agent-scales": (agent_scales, ("judging",)),
    "agent-measures": (agent_measures, ("measures",)),
    "window": (window, ("window",)),
    "forecast-models": (forecast_models, ("forecast",)),
    "forecast-differences": (forecast_differences, ("forecast",)),
    "forecast-tools": (forecast_tools, ("claims",)),
    "reliability": (reliability, ("forecast",)),
    "themes": (themes, ("themes",)),
    "newcomers": (newcomers, ("repositories", "rates")),
    "mapping": (mapping, ("mapping",)),
    "interests": (interests, ("interests",)),
    "policy-tools": (policy_tools, ("policy",)),
    "policy-topics": (policy_topics, ("policy",)),
    "founding": (founding, ("founding",)),
    "rerun": (
        rerun,
        (
            "forecast again",
            "claims again",
            "themes again",
            "repositories again",
            "mapping again",
            "interests again",
        ),
    ),
}


def rebuilt(path: Path) -> str:
    """The page with every table made again, each followed by links to its files."""
    folder = Path(os.path.relpath(RESULTS, path.parent)).as_posix()

    def make(found: re.Match[str]) -> str:
        content, names = TABLES[found[2]]
        data = ", ".join(f"[{name}]({folder}/{FILES[name]})" for name in names)
        return f"{found[1]}\n{content()}\n\nData: {data}\n\n{found[3]}"

    text = path.read_text(encoding="utf-8")
    return re.sub(r"(<!-- table ([\w-]+) -->\n).*?(<!-- end -->)", make, text, flags=re.S)


if __name__ == "__main__":
    for page in PAGES:
        page.write_text(rebuilt(page), encoding="utf-8", newline="\n")

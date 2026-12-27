"""Print the table of docs/RESULTS.md from result.json."""

import json
from pathlib import Path
from statistics import mean, median
from typing import Any

RESULT = json.loads((Path(__file__).parent / "result.json").read_text(encoding="utf-8"))


def column(version: str) -> dict[str, str]:
    """The totals of one version over all people."""
    runs: list[dict[str, Any]] = [r for r in RESULT["runs"] if r["version"] == version]
    links = [i for r in runs for i in r["issues"]]
    offers = [i for i in links if i["offered"]]
    organisations = sum(r["organisations"] for r in runs)
    repositories = sum(len(r["repositories"]) for r in runs)
    accepted = [i["accepted"] for i in RESULT[version]["inputs"].values()]

    def doubtful(issues: list[dict[str, Any]]) -> int:
        return sum(i["stranger_wrote_lately"] or i["silent_for_two_years"] for i in issues)

    return {
        "Answers within 120 seconds": f"{sum(r['seconds'] <= 120 for r in runs)} of {len(runs)}",
        "Answers within 300 seconds": f"{sum(r['seconds'] <= 300 for r in runs)} of {len(runs)}",
        "Time for an answer, median": f"{median(r['seconds'] for r in runs):.0f} s",
        "Organisations with a measured repository": f"{sum(r['measured'] for r in runs)} of {organisations}",
        "Offered issues that were free": f"{sum(i['free'] is True for i in offers)} of {len(offers)}",
        "Offered issues with something to clear up first": f"{doubtful(offers)} of {len(offers)}",
        "Repositories without a push for 90 days": f"{sum(len(r['no_push_for_90_days']) for r in runs)} of {repositories}",
        "Organisations with a sentence or page about 2027": f"{sum(r['about_2027'] for r in runs)} of {organisations}",
        "Organisations with a date or rule for first contact": f"{sum(r['contact_quoted'] for r in runs)} of {organisations}",
        "Organisations with a task before applying": f"{sum(r['task_quoted'] for r in runs)} of {organisations}",
        "Inputs accepted, of four that agents had lost": f"{sum(accepted)} of {len(accepted)}",
        "Length of an answer, mean": f"{mean(r['characters'] for r in runs):,.0f} characters",
        "All issue links in the answers, free": f"{sum(i['free'] is True for i in links)} of {len(links)}",
        "All issue links in the answers, with something to clear up": f"{doubtful(links)} of {len(links)}",
    }


if __name__ == "__main__":
    old, new = column("old"), column("new")
    print("| Eight people | Version of the comparison | Repaired version |\n|---|---:|---:|")
    print("\n".join(f"| {name} | {old[name]} | {new[name]} |" for name in old))

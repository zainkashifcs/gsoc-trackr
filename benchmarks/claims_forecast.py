"""Which forecast claims against other tools hold on the target years 2022 to 2026.

    uv run python benchmarks/claims_forecast.py benchmarks/results/forecast-2026-12-26T052558Z.json

Amendments 1 and 2 say that claims of a later version rest on these years only. The stored result compares
over all years a tool can be replayed for. This takes its yearly rows, keeps the hold-out years and applies
the claim rule of PROTOCOL.md section 3 again. Nothing is forecast here.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import ledger  # noqa: E402
from run_forecast import MINIMUM_AUC_GAIN  # noqa: E402

from gsoc_trackr.forecast.metrics import meets_claim_rule, paired_difference  # noqa: E402

FIRST_YEAR = 2022


def on_hold_out(found: Mapping[str, Any]) -> dict[str, Any]:
    """One tool on one group of organisations. A negative difference favours Trackr."""
    rows = [r for r in found["yearly"] if r["year"] >= FIRST_YEAR]
    measure = found["judged_by"]
    if measure == "brier" and found["brier_difference"]["years"] != len(found["yearly"]):
        raise ValueError("The tool states no chances in some years, so its Brier score needs a closer look.")
    sign = -1 if measure == "auc" else 1
    gap = paired_difference(
        [sign * r["radar"][measure] for r in rows], [sign * r["other"][measure] for r in rows]
    )
    if measure == "auc":
        better = gap["high"] < 0 and gap["mean"] <= -MINIMUM_AUC_GAIN
        worse = gap["low"] > 0 and gap["mean"] >= MINIMUM_AUC_GAIN
    else:
        better = meets_claim_rule(gap)
        worse = gap["low"] > 0 and gap["relative"] >= 0.02
    return {
        "years": [r["year"] for r in rows],
        "judged_by": measure,
        "radar": sum(r["radar"][measure] for r in rows) / len(rows),
        "other": sum(r["other"][measure] for r in rows) / len(rows),
        "difference": gap,
        "claim_rule_met": better,
        "worse_by_the_same_rule": worse,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", type=Path)
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    stored = json.loads(options.result.read_text(encoding="utf-8"))["result"]
    result = {
        "from": options.result.name,
        "from_sha256": ledger.freeze.digest(options.result),
        "tools": {
            tool: {stratum: on_hold_out(found) for stratum, found in strata.items() if found["years"]}
            for tool, strata in stored["tools"].items()
        },
    }
    sys.stdout.write(f"{ledger.record('forecast-claims', result)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

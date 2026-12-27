"""How Trackr v2 was designed: on target years up to 2021 only, as PROTOCOL.md section 3 asks.

    uv run python benchmarks/design_v2.py --cache CACHE.sqlite

Pages of later archive years are never opened. The table shows the mean yearly Brier score over the target
years 2017 to 2021 for every feature set of up to five features, and for the two models that were kept.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Mapping
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import combinations
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).parent))

from run_forecast import outcomes_of  # noqa: E402

from gsoc_trackr.forecast import models  # noqa: E402
from gsoc_trackr.forecast.history import DORMANT, INCUMBENT, History, read_history, rows_at  # noqa: E402
from gsoc_trackr.forecast.metrics import brier  # noqa: E402
from gsoc_trackr.forecast.past import past_before  # noqa: E402
from gsoc_trackr.net import Client  # noqa: E402
from gsoc_trackr.net.cache import ResponseCache  # noqa: E402
from gsoc_trackr.sources.archive import archived_years, fetch_year, load_overrides  # noqa: E402

LAST_DESIGN_YEAR = 2021
TARGETS = tuple(range(2017, LAST_DESIGN_YEAR + 1))
LARGEST = 5
Known = Mapping[int, tuple[History, frozenset[str]]]


def load(cache: Path) -> Known:
    client = Client(ResponseCache(str(cache)))
    years = [fetch_year(client, year) for year in archived_years() if year <= LAST_DESIGN_YEAR]
    links = load_overrides()
    archive = {t: past_before(t, years, links) for t in TARGETS}
    outcomes = outcomes_of(archive)
    return {t: (read_history(past.view), outcomes[t]) for t, past in archive.items()}


def score(known: Known, job: tuple[str, models._Setting]) -> float:
    stratum, setting = job
    yearly = []
    for target, (history, took_part) in known.items():
        fit = models._fit(history, stratum, target - 1, setting)
        rows = [r for r in rows_at(history, target - 1) if r.stratum == stratum]
        chances = [models.sigmoid(fit.linear(models._used(r, setting))[0]) for r in rows]
        yearly.append(brier(chances, [int(r.org in took_part) for r in rows]))
    return fmean(yearly)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, required=True)
    known = load(parser.parse_args().cache)
    jobs = [
        (stratum, models._Setting(kept.penalty, kept.half_life, chosen))
        for stratum, kept in models.V2_SETTINGS.items()
        for size in range(1, LARGEST + 1)
        for chosen in combinations(models.FEATURES[stratum], size)
    ]
    jobs += [
        (stratum, models._Setting(penalty, memory, kept.features))
        for stratum, kept in models.V2_SETTINGS.items()
        for penalty in (1.0, 3.0, 10.0, 30.0)
        for memory in (3.0, 6.0, math.inf)
    ]
    with ProcessPoolExecutor() as pool:
        found = sorted(zip(pool.map(partial(score, known), jobs, chunksize=8), jobs, strict=True), key=str)
    for stratum in (INCUMBENT, DORMANT):
        ours = sorted((value, job[1]) for value, job in found if job[0] == stratum)
        for value, setting in ours[:12] + [row for row in ours[12:] if row[1] == models.V2_SETTINGS[stratum]]:
            mark = "  <- kept" if setting == models.V2_SETTINGS[stratum] else ""
            sys.stdout.write(
                f"{stratum} {value:.5f} ridge {setting.penalty:g} memory {setting.half_life:g} "
                f"{', '.join(setting.features)}{mark}\n"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())

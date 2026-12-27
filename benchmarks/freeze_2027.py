"""Write the 2027 forecasts once, for the prospective test of PROTOCOL.md section 4.

    uv run python benchmarks/freeze_2027.py --cache CACHE.sqlite [--note TEXT]

Google publishes the 2027 list on 2027-02-18. The file holds, for every organisation that ever took part,
the forecast of Trackr v1 and of the baselines B0 to B3, the range for the share that returns, the number of
organisations expected for the first time, and the theme forecasts of section 5. It names the hash of every
archive page that was read, and of the identity links. It is never edited. A later version is a new file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

import ledger  # noqa: E402
from ledger import freeze  # noqa: E402
from run_forecast import BASELINES, TRACKR, real_years  # noqa: E402

from gsoc_trackr.forecast.history import read_history  # noqa: E402
from gsoc_trackr.forecast.models import MODELS, YearForecast, first_timer_count, retention_interval  # noqa: E402
from gsoc_trackr.forecast.themes import THEME_MODELS, read_themes  # noqa: E402
from gsoc_trackr.sources.archive import ArchiveYear, import_years, load_overrides  # noqa: E402
from gsoc_trackr.sources.calendar import forecast_as_of  # noqa: E402
from gsoc_trackr.store import AsOfView, EvidenceStore  # noqa: E402

TARGET = 2027
DIGITS = 9


def canonical_sha256(value: Any) -> str:
    """Hash of the value itself, so that spacing and key order do not matter."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def rounded(value: float) -> float:
    return round(value, DIGITS)


def candidates(view: AsOfView, made: dict[str, YearForecast]) -> list[dict[str, Any]]:
    """One row per organisation, the likeliest first."""
    chances = {name: {f.org: f.probability for f in done.forecasts} for name, done in made.items()}
    names: dict[str, dict[int, str]] = {}
    for row in view.select("participated"):
        names.setdefault(row.subject, {})[row.value["year"]] = row.value["name"]
    rows = [
        {
            "org": f.org,
            "name": names[f.org][max(names[f.org])],
            "stratum": f.stratum,
            "years": sorted(names[f.org]),
            TRACKR: {"p": rounded(f.probability), "low": rounded(f.low), "high": rounded(f.high)},
            **{name: rounded(chances[name][f.org]) for name in BASELINES},
        }
        for f in made[TRACKR].forecasts
    ]
    return sorted(rows, key=lambda row: (-row[TRACKR]["p"], row["org"]))


def themes(view: AsOfView) -> dict[str, Any]:
    """Every theme of every organisation of 2026, because the Brier score is taken over all of them."""
    known = read_themes(view)
    return {
        name: {
            org: {theme: round(p, 5) for theme, p in sorted(chances.items())}
            for org, chances in sorted(model(known, TARGET).chances.items())
        }
        for name, model in THEME_MODELS.items()
    }


def forecast(years: Iterable[ArchiveYear]) -> dict[str, Any]:
    years = list(years)
    store, links = EvidenceStore.open(":memory:"), load_overrides()
    import_years(store, [year for year in years if year.year < TARGET], links)
    view = store.as_of(forecast_as_of(TARGET))
    history = read_history(view)
    made = {name: MODELS[name](history, TARGET) for name in (*BASELINES, TRACKR)}
    returned, debuts = retention_interval(history, made[TRACKR]), first_timer_count(history)
    range_of = ("mean", "low", "high")
    return {
        "target_year": TARGET,
        "as_of": view.as_of,
        "organisations": candidates(view, made),
        "share_of_2026_that_returns": dict(zip(range_of, map(rounded, returned), strict=True)),
        "first_time_organisations": dict(zip(range_of, map(rounded, debuts), strict=True)),
        "settings": {name: dict(done.settings) for name, done in made.items()},
        "themes": themes(view),
    }


def inputs(years: Iterable[ArchiveYear]) -> dict[str, Any]:
    links = ROOT / "src" / "gsoc_trackr" / "data" / "identity_overrides.json"
    return {
        "archive_pages_sha256": {
            page.url: hashlib.sha256(page.body).hexdigest()
            for year in years
            for page in (year.org_page, year.project_page)
            if page
        },
        "identity_overrides_sha256": freeze.digest(links),
        "freeze_sha256": freeze.digest(freeze.FREEZE),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, required=True, help="response cache with the archive pages")
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started, years = time.monotonic(), real_years(options.cache)
    body = forecast(years)
    if canonical_sha256(body) != canonical_sha256(forecast(years)):
        raise SystemExit("Two runs on the same data gave different forecasts, so nothing was written.")
    path = ledger.record(
        f"forecast-{TARGET}", {"inputs": inputs(years), "forecast": body}, note=options.note,
        seconds=time.monotonic() - started, forecast_sha256=canonical_sha256(body),
    )  # fmt: skip
    sys.stdout.write(f"{path}\nforecast {canonical_sha256(body)}\nfile     {freeze.digest(path)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

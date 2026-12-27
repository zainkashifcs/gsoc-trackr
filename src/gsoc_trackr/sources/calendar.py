"""When each year's facts became public.

Dates marked ``timeline`` come from the official programme timeline or API. Dates marked ``latest``
are deliberately late: the fact was certainly public by then, so using them can only hide evidence
from a forecast, never leak it.
"""

from __future__ import annotations

from dataclasses import dataclass

FIRST_YEAR = 2009
FIRST_API_YEAR = 2016
LAST_ARCHIVED_YEAR = 2026
# The 2027 forecast is made on 25 December 2026. Backtests stand at the same point in the cycle.
FORECAST_MONTH_DAY = "12-25"


@dataclass(frozen=True, slots=True)
class YearDates:
    organisations_public: str
    projects_public: str
    basis: str
    source: str


_WAYBACK = "https://web.archive.org/web/{}/https://developers.google.com/open-source/gsoc/timeline"
_API = "https://summerofcode.withgoogle.com/api/program/?format=json"

_DATES = {
    **{
        year: YearDates(f"{year}-12-01", f"{year}-12-01", "latest", "season over by December")
        for year in range(FIRST_YEAR, FIRST_API_YEAR)
    },
    2016: YearDates("2016-10-04", "2016-10-04", "latest", "archive publication date in the API"),
    2017: YearDates("2017-02-27", "2017-09-21", "timeline", _WAYBACK.format("20170401000000")),
    2018: YearDates("2018-02-12", "2018-10-08", "timeline", _WAYBACK.format("20180301000000")),
    2019: YearDates("2019-02-26", "2019-10-04", "timeline", _WAYBACK.format("20190301000000")),
    2020: YearDates("2020-02-20", "2020-09-23", "timeline", _WAYBACK.format("20200301000000")),
    2021: YearDates("2021-03-09", "2021-10-15", "timeline", _WAYBACK.format("20210401000000")),
    2022: YearDates("2022-03-07", "2022-12-02", "timeline", _API),
    2023: YearDates("2023-02-22", "2023-11-17", "timeline", _API),
    2024: YearDates("2024-02-21", "2024-11-14", "timeline", _API),
    2025: YearDates("2025-02-27", "2025-11-19", "timeline", _API),
    2026: YearDates("2026-02-19", "2026-11-11", "timeline", _API),
}


def dates_for(year: int) -> YearDates:
    try:
        return _DATES[year]
    except KeyError:
        raise ValueError(f"no archive dates for {year}") from None


def forecast_as_of(target_year: int) -> str:
    """The moment a forecast for ``target_year`` is made: 25 December of the year before."""
    return f"{target_year - 1}-{FORECAST_MONTH_DAY}T00:00:00Z"

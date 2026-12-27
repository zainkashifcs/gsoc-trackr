"""The archive as somebody would have had it before one target year.

Dates alone do not keep the future out. Which records belong to the same organisation is decided from names
and websites, and a record of 2020 can join two older ones that nobody could have joined in 2018. An
organisation that is joined that way is one that came back, so its history would give away the answer.
Identities are therefore worked out again for each target year, from earlier records only. The target year is
scored with the records up to and including it, so that nothing later can move a return from one
organisation to another.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from gsoc_trackr.sources.archive import ArchiveYear, import_years
from gsoc_trackr.sources.calendar import forecast_as_of
from gsoc_trackr.store import AsOfView, EvidenceStore

END = "2100-01-01"


@dataclass(frozen=True, slots=True)
class Past:
    view: AsOfView  # all that a forecast may see
    truth: AsOfView  # the same with the target year added, for scoring only
    # Organisation in ``truth`` -> the one in ``view`` that it continues.
    continues: Mapping[str, str]

    def name_here(self, org: str) -> str:
        """Used to score only. An organisation without an earlier record gets a name no forecast can hold."""
        return self.continues.get(org, f"first-time:{org}")


def past_before(
    target: int,
    years: Iterable[ArchiveYear],
    overrides: Mapping[str, Any],
    scoring_overrides: Mapping[str, Any] | None = None,
) -> Past:
    """The archive before ``target``. ``scoring_overrides`` replaces ``overrides`` in the truth alone.

    If the target year joins several earlier organisations, the return is credited to the one that took
    part most recently.
    """
    years = list(years)
    before, after = EvidenceStore.open(":memory:"), EvidenceStore.open(":memory:")
    known = import_years(before, [y for y in years if y.year < target], overrides)
    done = import_years(
        after,
        [y for y in years if y.year <= target],
        overrides if scoring_overrides is None else scoring_overrides,
    )
    newest: dict[str, tuple[int, str]] = {}
    for record, here in known.org_ids.items():
        there = done.org_ids[record]
        newest[there] = max(newest.get(there, (0, "")), (record[0], here))
    continues = {there: here for there, (_, here) in newest.items()}
    return Past(before.as_of(forecast_as_of(target)), after.as_of(END), continues)

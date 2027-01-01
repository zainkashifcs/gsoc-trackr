"""A read-only window on the evidence that stops at one date."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gsoc_trackr.store.database import Evidence

# The whole time rule lives in this one predicate. ``valid_at`` is when a fact became publicly
# knowable. The table constraint stops a live observation from claiming an earlier ``valid_at``,
# so a page read today can never appear in a view of last year.
VISIBLE_SQL = "e.valid_at <= :as_of AND e.id NOT IN (SELECT evidence_id FROM retraction)"


class AsOfView:
    """Evidence knowable at ``as_of``. Forecasting code receives this and never the store."""

    __slots__ = ("__as_of", "__query")

    def __init__(self, as_of: str, query: Callable[[str, dict], list[Evidence]]) -> None:
        self.__as_of = as_of
        self.__query = query

    @property
    def as_of(self) -> str:
        return self.__as_of

    def select(
        self,
        predicate: str,
        subject: str | None = None,
        *,
        prefix: str | None = None,
        include_unverified: bool = False,
        year_from: int | None = None,
    ) -> list[Evidence]:
        clauses = [VISIBLE_SQL, "e.predicate = :predicate"]
        if subject is not None:
            clauses.append("e.subject = :subject")
        if prefix is not None:
            clauses.append("e.subject >= :prefix AND e.subject < :prefix_end")
        if not include_unverified:
            clauses.append("e.status = 'verified'")
        if year_from is not None:
            clauses.append("json_extract(e.value, '$.year') >= :year_from")
        return self.__query(
            " AND ".join(clauses),
            {
                "as_of": self.__as_of,
                "predicate": predicate,
                "year_from": year_from,
                "subject": subject,
                "prefix": prefix,
                "prefix_end": None if prefix is None else prefix + "\U0010ffff",
            },
        )

    def subjects(self, predicate: str) -> list[str]:
        return sorted({row.subject for row in self.select(predicate)})

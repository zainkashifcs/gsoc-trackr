"""UTC timestamps in one fixed text form, so that string order is time order."""

from __future__ import annotations

from datetime import UTC, date, datetime
from functools import lru_cache

FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now() -> str:
    return datetime.now(UTC).strftime(FORMAT)


@lru_cache(maxsize=65536)
def to_utc(value: str | date | datetime) -> str:
    """Normalise a date, datetime or ISO string to ``YYYY-MM-DDTHH:MM:SSZ``.

    A bare date means the start of that day. Naive datetimes are refused, because guessing their
    zone is how a future fact slips behind an ``as_of`` line.
    """
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        moment = datetime(value.year, value.month, value.day, tzinfo=UTC)
    elif len(value) == 10:
        moment = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC)
    else:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"timestamp has no time zone: {value!r}")
    return moment.astimezone(UTC).strftime(FORMAT)


@lru_cache(maxsize=65536)
def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(to_utc(value).replace("Z", "+00:00"))

"""Pull requests as dated events, so that any past day can be replayed."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from gsoc_trackr.timeutil import parse_utc

MAINTAINER_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})


@dataclass(frozen=True, slots=True)
class Response:
    """First words or action from another person."""

    at: str
    by: str
    kind: str  # comment, review, merge, close
    maintainer: bool


@dataclass(frozen=True, slots=True)
class PullRequest:
    number: int
    author: str
    author_is_bot: bool
    created_at: str
    merged_at: str | None
    closed_at: str | None
    draft: bool
    # What GitHub says about the author when read. It changes after a merge, so nothing may group by it.
    association_when_read: str
    merged_by: str | None
    responses: tuple[Response, ...]
    # True if this is the author's earliest pull request in the repository, None if not checked.
    first_by_author: bool | None = None
    labels: tuple[str, ...] = ()

    def as_seen(self, moment: str) -> PullRequest | None:
        """This pull request as it stood at ``moment``, or None if it did not exist yet."""
        if self.created_at > moment:
            return None
        merged = self.merged_at if self.merged_at and self.merged_at <= moment else None
        closed = self.closed_at if self.closed_at and self.closed_at <= moment else None
        return replace(
            self,
            merged_at=merged,
            closed_at=closed,
            merged_by=self.merged_by if merged else None,
            responses=tuple(r for r in self.responses if r.at <= moment),
        )

    @property
    def outcome(self) -> str:
        if self.merged_at:
            return "merged"
        return "closed" if self.closed_at else "open"

    def first_response(self, *, maintainer_only: bool) -> Response | None:
        return next((r for r in self.responses if r.maintainer or not maintainer_only), None)

    def as_value(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "author": self.author,
            "bot": self.author_is_bot,
            "created_at": self.created_at,
            "merged_at": self.merged_at,
            "closed_at": self.closed_at,
            "draft": self.draft,
            "association_when_read": self.association_when_read,
            "merged_by": self.merged_by,
            "first_by_author": self.first_by_author,
            "labels": list(self.labels),
            "responses": [[r.at, r.by, r.kind, r.maintainer] for r in self.responses],
        }

    @classmethod
    def from_value(cls, value: dict[str, Any]) -> PullRequest:
        return cls(
            number=value["number"],
            author=value["author"],
            author_is_bot=value["bot"],
            created_at=value["created_at"],
            merged_at=value["merged_at"],
            closed_at=value["closed_at"],
            draft=value["draft"],
            association_when_read=value["association_when_read"],
            merged_by=value["merged_by"],
            responses=tuple(Response(*r) for r in value["responses"]),
            first_by_author=value["first_by_author"],
            labels=tuple(value.get("labels", ())),
        )


def hours_between(start: str, end: str) -> float:
    return (parse_utc(end) - parse_utc(start)).total_seconds() / 3600

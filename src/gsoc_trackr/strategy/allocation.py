"""Split the hours before the proposal deadline over a first choice and fallbacks.

The chance that an organisation takes part comes from the backtested forecast. How hours turn into an accepted
proposal is not known from any public data, so that curve is an assumption. It is written down here, can be
changed, and the answer is always shown next to the answers under other assumptions.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

# Used only until Google's own rule has been read.
PROPOSAL_LIMIT = 2
STEP_HOURS = 5


@dataclass(frozen=True, slots=True)
class Target:
    name: str
    chance: float  # the organisation takes part
    fit: float  # from matching, 0 to 1
    preference: float = 1.0  # how much an acceptance here is worth to you, 0 to 1
    crowding: float | None = None  # newcomers per answering maintainer, if measured


@dataclass(frozen=True, slots=True)
class Curve:
    """Chance of acceptance after ``h`` hours, if the organisation takes part: ``top * (1 - exp(-h / hours))``."""

    top: float = 0.5
    hours: float = 60.0

    def after(self, spent: float, target: Target) -> float:
        # A crowded project divides its attention. Eight newcomers per maintainer halve the ceiling.
        crowd = 1.0 if target.crowding is None else 1 / (1 + target.crowding / 8)
        return self.top * target.fit * crowd * (1 - math.exp(-spent / self.hours))


ASSUMPTIONS = {
    "standard": Curve(),
    "quick to win over": Curve(hours=30.0),
    "slow to win over": Curve(hours=120.0),
    "hard to get in": Curve(top=0.25),
}


@dataclass(frozen=True, slots=True)
class Plan:
    hours: tuple[tuple[str, int], ...]
    value: float  # expected value of the best acceptance
    any_acceptance: float


def allocate(
    targets: Sequence[Target],
    hours: float,
    curve: Curve = ASSUMPTIONS["standard"],
    *,
    proposals: int = PROPOSAL_LIMIT,
) -> Plan:
    """Exact optimum on a grid of five hours, with at most ``proposals`` organisations.

    With several acceptances the contributor takes the one they prefer, so targets are added from the least to
    the most preferred: value = p * preference + (1 - p) * value of everything less preferred.
    """
    slots = max(int(hours // STEP_HOURS), 0)
    order = sorted(targets, key=lambda t: (t.preference, t.name))
    # best[k][s]: value with s slots and at most k proposals over the targets seen so far, and the split.
    empty: tuple[float, tuple[int, ...]] = (0.0, ())
    best = [[empty for _ in range(slots + 1)] for _ in range(proposals + 1)]
    for target in order:
        chances = [
            target.chance * curve.after(s * STEP_HOURS, target) if s else 0.0 for s in range(slots + 1)
        ]
        table = []
        for k in range(proposals + 1):
            row = []
            for s in range(slots + 1):
                value, split = best[k][s]
                chosen = (value, (*split, 0))
                if k:
                    for own in range(1, s + 1):
                        rest, other = best[k - 1][s - own]
                        gained = chances[own] * target.preference + (1 - chances[own]) * rest
                        if gained > chosen[0] + 1e-12:
                            chosen = (gained, (*other, own))
                row.append(chosen)
            table.append(row)
        best = table
    value, split = best[proposals][slots]
    spent = {t.name: s * STEP_HOURS for t, s in zip(order, split, strict=True)}
    none = math.prod(1 - t.chance * curve.after(spent[t.name], t) for t in targets)
    ranked = sorted(spent.items(), key=lambda x: (-x[1], x[0]))
    return Plan(tuple(ranked), value, 1 - none)


def under_each_assumption(
    targets: Sequence[Target], hours: float, *, proposals: int = PROPOSAL_LIMIT
) -> dict[str, Plan]:
    return {name: allocate(targets, hours, curve, proposals=proposals) for name, curve in ASSUMPTIONS.items()}


def stable_share(plans: dict[str, Plan], name: str) -> tuple[float, float]:
    """Lowest and highest share of the hours that ``name`` gets under the different assumptions."""
    shares = []
    for plan in plans.values():
        total = sum(h for _, h in plan.hours) or 1
        shares.append(dict(plan.hours)[name] / total)
    return min(shares), max(shares)

"""Say when evidence has changed enough to spend time elsewhere. Rules are fixed, listed and testable."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

LEVELS = ("keep", "hedge", "switch")
FALL = 0.15  # a drop in the chance of taking part that is worth acting on
MARGIN = 1.25  # how much better another target must be to be worth the cost of moving


@dataclass(frozen=True, slots=True)
class Reason:
    level: str
    text: str
    evidence: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Advice:
    target: str
    level: str
    reasons: tuple[Reason, ...]


def advise(
    target: str,
    before: Mapping[str, Any],
    now: Mapping[str, Any],
    *,
    uses_ai: str = "helper",
    others: Sequence[tuple[str, float]] = (),
) -> Advice:
    """Compare what was known when the target was chosen with what is known now.

    Both mappings may hold: ``announced`` (True, False or None before the announcement), ``chance``, ``score``,
    ``archived``, ``ai_code`` (policy stance), ``changes`` (from the signal detector), ``waiting_days`` and
    ``usual_days`` (own pull request against the median time to a first answer), ``evidence``.
    """
    reasons: list[Reason] = []
    source = tuple(now.get("evidence", ()))

    def add(level: str, text: str) -> None:
        reasons.append(Reason(level, text, source))

    if now.get("announced") is False:
        add("switch", "It is not on the published list of organisations for this year.")
    if now.get("archived"):
        add("switch", "The repository has been archived and takes no more changes.")
    stance = now.get("ai_code")
    if stance == "banned" and uses_ai != "none":
        add("switch" if uses_ai == "writes_code" else "hedge",
            "The project bans AI-made code. Work there without AI tools or choose another target.")  # fmt: skip
    elif stance in ("banned", "restricted") and before.get("ai_code") not in ("banned", "restricted", None):
        add("hedge", "The project has tightened its rules on AI use since you chose it.")
    old, new = before.get("chance"), now.get("chance")
    if now.get("announced") is None and old is not None and new is not None and old - new >= FALL:
        add("hedge", f"Its chance of taking part fell from {old:.0%} to {new:.0%}.")
    for change in now.get("changes", ()):
        if change["worse"]:
            add("hedge", f"{change['what'].capitalize()} since {change['since']}: {change['seen']} seen,"
                         f" {change['expected']} expected.")  # fmt: skip
    waited, usual = now.get("waiting_days"), now.get("usual_days")
    if waited is not None and usual is not None and waited > usual:
        add("hedge", f"Your pull request has waited {waited:.0f} days. Half of the newcomers there had an answer within"
                     f" {usual:.0f}.")  # fmt: skip
    score = now.get("score")
    better = [(name, s) for name, s in others if score and s > MARGIN * score]
    if better:
        name, value = max(better, key=lambda x: x[1])
        add("hedge", f"{name} now scores {value:.2f} against {score:.2f} here.")
    if sum(r.level == "hedge" for r in reasons) >= 3:
        add("switch", "Three separate warnings point the same way.")
    level = max((r.level for r in reasons), key=LEVELS.index, default="keep")
    if not reasons:
        reasons = [Reason("keep", "Nothing that you relied on has changed for the worse.", source)]
    return Advice(target, level, tuple(sorted(reasons, key=lambda r: -LEVELS.index(r.level))))

"""Who has an issue, by what people wrote under it.

What is said of one person changes nothing for the others. A sentence that can be read in two ways leaves the
issue with whoever has it, because work that is recommended to a second person is wasted.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from gsoc_trackr.repo.thread import (
    ASK,
    GIVEN,
    GIVES_UP,
    INTENDS,
    MINE,
    OFFERED,
    RELEASED,
    TAKE,
    UNASSIGNED,
    WANTS,
    WILL_TAKE,
    shorten,
)

_NAMED = re.compile(r"(?<![\w./-])@([a-z\d][\w-]*)(?![\w/-])", re.I)
_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")
# "Unassigned @a and assigned it to @b", "unassigning @a, @b go ahead"
_CLAUSE = re.compile(r",?\s+(?:and|but|so)\s+(?!@)|,\s+(?=@[\w-]+,? [^.!?\n]*\b(?:free|ahead|yours)\b)")
# A question, a condition or a plan changes nothing yet.
_PERHAPS = re.compile(
    r"\?\s*$|\b(?:if|unless|whether|would|otherwise|once|until|when|soon|tomorrow|next (?:week|month)"
    r"|in (?:an?|one|two|three|\d+) (?:days?|weeks?|months?))\b",
    re.I,
)


def _names(text: str) -> list[str]:
    return [who.lower() for who in _NAMED.findall(text)]


@dataclass(slots=True)
class Claims:
    """Who holds an issue and who asked for it, each with the words for the answer. Names in small letters."""

    held: dict[str, str] = field(default_factory=dict)
    asked: dict[str, str] = field(default_factory=dict)

    def read(self, by: str, maintainer: bool, text: str, day: str) -> None:
        """Take in one comment. ``text`` is without quotations and code."""
        me = by.lower()
        others = [who for who in _names(text) if who != me]
        gave_up = False
        for sentence in filter(None, _SENTENCE.split(text.strip())):
            for clause in _CLAUSE.split(sentence):
                if maintainer:
                    self._decide(me, clause, others, day)
                elif self._steps_back(me, clause, day):
                    gave_up = True
            self._plan(me, maintainer, sentence, gave_up, day)

    def _steps_back(self, me: str, clause: str, day: str) -> bool:
        """A visitor gives up what is theirs, sometimes for another person, and decides about nothing else."""
        about = [who for who in _names(clause) if who != me]
        for_somebody = bool(about) and bool(GIVEN.search(clause) or OFFERED.search(clause))
        if _PERHAPS.search(clause) or not (for_somebody or GIVES_UP.search(clause) or OFFERED.search(clause)):
            return False
        self._free([me])
        for who in about if for_somebody else ():
            self._ask(who, f"somebody left it to another person on {day}")
        return True

    def _plan(self, me: str, maintainer: bool, sentence: str, gave_up: bool, day: str) -> None:
        """What somebody says they do or want to do themselves."""
        loose = TAKE.search(sentence)
        if back := GIVES_UP.search(sentence):
            mine = WILL_TAKE.search(sentence, back.end())
        elif any(words.search(sentence) for words in (_PERHAPS, OFFERED, UNASSIGNED, RELEASED)):
            mine = MINE.search(sentence)
        else:
            mine = loose
        if maintainer:
            if mine and not GIVEN.search(sentence):
                self.held[me] = f"claimed by a maintainer on {day}"
            elif WANTS.search(sentence):
                self._ask(me, f"somebody asked for it on {day}")
        elif mine:
            self.held[me] = f"claimed in a comment on {day}"
        elif ASK.search(sentence) or (loose and not back and _PERHAPS.search(sentence)):
            self._ask(me, f"somebody asked for it on {day}")
        elif not gave_up and me not in self.asked and (found := INTENDS.search(sentence)):
            self._ask(me, f'somebody wrote on {day}: "{shorten(sentence[found.start() :], 100)}"')

    def _decide(self, me: str, clause: str, others: list[str], day: str) -> None:
        """A maintainer decides about whom the clause names, then whom the comment names, then everybody."""
        about = [who for who in _names(clause) if who != me]
        everybody = [*self.held, *self.asked]
        if GIVEN.search(clause) and not clause.rstrip().endswith("?"):
            asked = [who for who in others if who in self.asked] or [*self.asked]
            self._give(about or asked[-1:], clause, day)
        elif _PERHAPS.search(clause):
            return
        elif GIVES_UP.search(clause) and not about:
            self._free([me])
        elif OFFERED.search(clause):
            self._free(everybody)
            for who in about:
                self._ask(who, f"a maintainer offered it to somebody on {day}")
        elif UNASSIGNED.search(clause):
            self._free(about or others or everybody)
        elif RELEASED.search(clause):
            self._free(about)

    def _give(self, people: Iterable[str], clause: str, day: str) -> None:
        for who in people:
            if who in self.asked or who in self.held:
                self.held[who] = f"claimed, a maintainer agreed on {day}"
            elif "feel free" in clause.lower():
                self._ask(who, f"a maintainer offered it to somebody on {day}")
            else:
                self.held[who] = f"a maintainer gave it to somebody on {day}"

    def _ask(self, who: str, words: str) -> None:
        """The last one to ask stands last."""
        self.asked = {**{k: v for k, v in self.asked.items() if k != who}, who: words}

    def _free(self, people: Iterable[str]) -> None:
        gone = set(people)
        self.held = {k: v for k, v in self.held.items() if k not in gone}
        self.asked = {k: v for k, v in self.asked.items() if k not in gone}

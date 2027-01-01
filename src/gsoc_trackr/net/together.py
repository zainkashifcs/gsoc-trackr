"""Run reads that do not depend on each other side by side."""

from __future__ import annotations

import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from typing import TypeVar

WORKERS = 6
Item = TypeVar("Item")
Result = TypeVar("Result")


def as_they_finish(
    step: Callable[[Item], Result],
    items: Iterable[Item],
    *,
    workers: int = WORKERS,
    until: float | None = None,
) -> Iterator[tuple[int, Result]]:
    """The place and the result of each item, whichever is done first.

    ``until`` is a moment of ``time.monotonic``. What is not done by then is left out, and nothing new is begun.
    An answer that is ready does not wait for a step that is still at work. Give such a step a client that ends
    at the same moment, or it goes on for as long as the program runs.
    """
    todo = deque(enumerate(items))
    done: queue.SimpleQueue[tuple[int, Result | None, Exception | None]] = queue.SimpleQueue()

    def work() -> None:
        while until is None or time.monotonic() < until:
            try:
                place, item = todo.popleft()
            except IndexError:
                return
            try:
                done.put((place, step(item), None))
            except Exception as error:  # noqa: BLE001  raised again where the results are read
                done.put((place, None, error))

    left = len(todo)
    for _ in range(min(workers, left)):
        threading.Thread(target=work, daemon=True).start()
    try:
        while left:
            try:
                wait = None if until is None else min(max(until - time.monotonic(), 0), 86400.0)
                place, result, error = done.get(timeout=wait)
            except queue.Empty:
                return
            if error:
                raise error
            left -= 1
            yield place, result
    finally:
        todo.clear()


def side_by_side(
    step: Callable[[Item], Result], items: Iterable[Item], *, workers: int = WORKERS
) -> list[Result]:
    """``step`` for each item, several at a time. The results keep the order of the items."""
    items = list(items)
    if len(items) == 1:
        return [step(items[0])]
    found = dict(as_they_finish(step, items, workers=workers))
    return [found[place] for place in range(len(items))]

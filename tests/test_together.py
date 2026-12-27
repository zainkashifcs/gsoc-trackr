"""Independent reads run side by side, and an answer never waits for a read that takes too long."""

from __future__ import annotations

import threading
import time

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net import client as client_module
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.net.together import as_they_finish, side_by_side
from gsoc_trackr.services.context import Trackr


def test_results_keep_the_order_of_the_items():
    waits = [0.05, 0.0, 0.02]
    assert side_by_side(lambda wait: (time.sleep(wait), wait)[1], waits) == waits
    assert side_by_side(str, []) == []
    assert side_by_side(str, [7]) == ["7"]


def test_steps_really_run_at_the_same_time():
    meet = threading.Barrier(3, timeout=10)
    assert side_by_side(lambda _: meet.wait() >= 0, range(3), workers=3) == [True] * 3


def test_an_error_reaches_the_caller_and_stops_the_rest():
    started = []

    def step(number):
        started.append(number)
        if number == 0:
            raise ValueError("no")
        time.sleep(0.01)

    with pytest.raises(ValueError, match="no"):
        side_by_side(step, range(500), workers=2)
    time.sleep(0.05)
    assert len(started) < 50


def test_a_step_that_takes_too_long_is_left_behind():
    never = threading.Event()
    begun = time.monotonic()
    found = dict(as_they_finish(lambda n: never.wait(30) if n else "quick", range(2), until=begun + 0.3))
    assert found == {0: "quick"}
    assert time.monotonic() - begun < 5
    never.set()


def test_github_is_never_asked_too_much_at_once(monkeypatch):
    monkeypatch.setattr(client_module, "GITHUB_AT_ONCE", 3)
    lock, now, most = threading.Lock(), [0], [0]

    def transport(method, url, headers, body, timeout):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.01)
        with lock:
            now[0] -= 1
        return RawResponse(200, {}, b"{}")

    client = Client(transport=transport)
    side_by_side(lambda n: client.get(f"https://api.github.com/repos/a/b{n}"), range(20), workers=10)
    assert most[0] == 3


def test_threads_that_start_together_share_one_client(tmp_path):
    trackr = Trackr(tmp_path / "new", token="t0ken")
    start = threading.Barrier(6)

    def one(_):
        start.wait()
        return trackr.twin().client

    assert len({id(client) for client in side_by_side(one, range(6))}) == 1

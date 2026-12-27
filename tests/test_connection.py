"""The step from an address on a page to bytes: only checked addresses, and every failure as one kind of error."""

from __future__ import annotations

import gzip
import socket
import threading
import time
import urllib.request
from contextlib import closing

import pytest

from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.net import client as net
from gsoc_trackr.net.client import OutOfTimeError, RawResponse, urllib_transport
from gsoc_trackr.net.together import as_they_finish
from gsoc_trackr.services.context import Trackr

PUBLIC = "93.184.216.34"
LOOK_UP = socket.getaddrinfo


@pytest.fixture
def server():
    """Answers each connection with the bytes it was given, and keeps what it was asked."""
    with closing(socket.create_server(("127.0.0.1", 0))) as listening:
        answers, asked = [], []

        def serve():
            for answer in answers:
                connection, _ = listening.accept()
                with connection:
                    asked.append(connection.recv(65536))
                    connection.sendall(answer)

        def start(*given):
            answers.extend(given)
            threading.Thread(target=serve, daemon=True).start()
            return listening.getsockname()[1], asked

        yield start


def leads_to(*addresses):
    """A look-up that gives other addresses each time it is asked. Numbers are left alone."""
    waiting, asked = list(addresses), []

    def look_up(host, port, *args, **kwargs):
        if host[0].isdigit():
            return LOOK_UP(host, port, *args, **kwargs)
        asked.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (waiting.pop(0), port))]

    return look_up, asked


def test_the_checked_address_is_the_one_that_is_used(monkeypatch):
    look_up, asked = leads_to(PUBLIC, "127.0.0.1")
    opened = []

    def connect(where, timeout):
        opened.append(where)
        raise ConnectionRefusedError("far enough")

    monkeypatch.setattr(socket, "getaddrinfo", look_up)
    monkeypatch.setattr(socket, "create_connection", connect)
    with pytest.raises(FetchError, match="far enough"):
        urllib_transport("GET", "https://changing.example/x", {}, None, 5)
    assert (opened, asked) == ([(PUBLIC, 443)], ["changing.example"])


def test_one_local_address_among_public_ones_is_enough_to_refuse(monkeypatch):
    found = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 443)) for a in (PUBLIC, "10.0.0.7")]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: found)
    with pytest.raises(FetchError, match="not a public address"):
        urllib_transport("GET", "https://mixed.example/x", {}, None, 5)


@pytest.mark.parametrize(
    "address",
    [
        "0.0.0.0", "100.64.0.1", "224.0.0.1", "240.0.0.1", "255.255.255.255",
        "::1", "fe80::1%eth0", "fd00::1", "fec0::1", "ff02::1", "ff0e::1",
        # An IPv4 address inside one of IPv6 leads to the same computer.
        "::ffff:10.0.0.7", "64:ff9b::a00:7", "2002:a00:7::1",
    ],
)  # fmt: skip
def test_addresses_that_are_not_on_the_public_net_are_refused(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
    with pytest.raises(FetchError, match="not a public address"):
        net.public_addresses("named.example", 443)


@pytest.mark.parametrize("address", [PUBLIC, "2606:4700::1111", "64:ff9b::5db8:d822"])
def test_public_addresses_of_every_kind_are_used(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
    assert net.public_addresses("named.example", 443) == [address]


def test_a_proxy_may_be_local_but_what_it_is_asked_for_may_not(monkeypatch, server):
    port, asked = server(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
    proxy = urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{port}"})
    opener = urllib.request.build_opener(proxy, net._NoRedirect, net._Http, net._Https)
    monkeypatch.setattr(net, "_OPENER", opener)
    monkeypatch.setattr(socket, "getaddrinfo", leads_to("192.168.1.1", PUBLIC)[0])
    with pytest.raises(FetchError, match="not a public address"):
        urllib_transport("GET", "http://target.example/x", {}, None, 5)
    assert urllib_transport("GET", "http://target.example/x", {}, None, 5).body == b"ok"
    assert [line.split(b"\r\n")[0] for line in asked] == [b"GET http://target.example/x HTTP/1.1"]


@pytest.mark.parametrize(
    "answer",
    [
        b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\ncut",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n64\r\ncut",
        b"HTTP/1.1 404 Not Found\r\nContent-Length: 100\r\n\r\ncut",
        b"nonsense\r\n\r\n",
        b"",
    ],
)
def test_an_answer_that_breaks_off_is_an_error_and_not_a_short_page(monkeypatch, server, answer):
    port, _ = server(answer)
    monkeypatch.setattr(net, "public_addresses", lambda host, port: ["127.0.0.1"])
    with pytest.raises(FetchError, match=r"broken\.example"):
        urllib_transport("GET", f"http://broken.example:{port}/x", {}, None, 5)


def test_whole_answers_of_every_kind_arrive(monkeypatch, server):
    port, _ = server(
        b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\nETag: x\r\n\r\nfull",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n4\r\nfull\r\n0\r\n\r\n",
        b"HTTP/1.1 304 Not Modified\r\nContent-Length: 4\r\n\r\n",
        b"HTTP/1.1 200 OK\r\n\r\nuntil the end",
    )
    monkeypatch.setattr(net, "public_addresses", lambda host, port: ["127.0.0.1"])
    found = [urllib_transport("GET", f"http://whole.example:{port}/x", {}, None, 5) for _ in range(4)]
    assert [(r.status, r.body) for r in found] == [
        (200, b"full"), (200, b"full"), (304, b""), (200, b"until the end"),
    ]  # fmt: skip
    assert found[0].headers["etag"] == "x"


def packed(encoding, body):
    head = f"HTTP/1.1 200 OK\r\nContent-Encoding: {encoding}\r\nContent-Length: {len(body)}\r\n\r\n"
    return head.encode() + body


def test_a_compressed_answer_that_nobody_asked_for_is_unpacked(monkeypatch, server):
    port, _ = server(
        packed("gzip", gzip.compress(b"<p>rules</p>")), packed("identity", b"plain"), packed("gzip", b"")
    )
    monkeypatch.setattr(net, "public_addresses", lambda host, port: ["127.0.0.1"])
    found = [urllib_transport("GET", f"http://packed.example:{port}/x", {}, None, 5).body for _ in range(3)]
    assert found == [b"<p>rules</p>", b"plain", b""]


@pytest.mark.parametrize(
    "answer",
    [
        packed("gzip", b"junk"),
        packed("gzip", gzip.compress(b"rules" * 99)[:-20]),
        packed("br", b"\x0b\x02\x80"),
    ],
)
def test_an_answer_that_cannot_be_unpacked_is_an_error(monkeypatch, server, answer):
    port, _ = server(answer)
    monkeypatch.setattr(net, "public_addresses", lambda host, port: ["127.0.0.1"])
    with pytest.raises(FetchError, match=r"packed\.example"):
        urllib_transport("GET", f"http://packed.example:{port}/x", {}, None, 5)


def test_a_small_answer_that_unpacks_to_a_huge_one_is_refused(monkeypatch, server):
    port, _ = server(packed("gzip", gzip.compress(b"0" * 5000)))
    monkeypatch.setattr(net, "public_addresses", lambda host, port: ["127.0.0.1"])
    monkeypatch.setattr(net, "MAX_BODY_BYTES", 1000)
    with pytest.raises(FetchError, match="larger than 1000 bytes"):
        urllib_transport("GET", f"http://packed.example:{port}/x", {}, None, 5)


@pytest.mark.parametrize("url", ["http://a..b/", "http://example.org:99999/", "http://[bad/", "https://"])
def test_addresses_that_make_no_sense_are_errors_of_the_same_kind(url):
    with pytest.raises(FetchError):
        urllib_transport("GET", url, {}, None, 5)


# Work that has to end at a moment


def answers(calls, status=200, body=b"{}"):
    def transport(method, url, headers, body_sent, timeout):
        calls.append(timeout)
        return RawResponse(status, {}, body)

    return transport


def test_nothing_is_sent_after_the_moment_and_open_requests_end_with_it():
    calls = []
    client = Client(transport=answers(calls))
    with pytest.raises(OutOfTimeError):
        client.until(time.monotonic() - 1).get("https://example.org/a")
    assert calls == []
    client.until(time.monotonic() + 5).get("https://example.org/a")
    client.get("https://example.org/b")
    assert 0 < calls[0] <= 5
    assert calls[1] == 60
    assert client.requests_sent == 2


def test_a_pause_that_would_last_longer_than_the_time_left_is_not_begun():
    slept = []
    client = Client(transport=answers([], status=503), sleep=slept.append)
    with pytest.raises(OutOfTimeError):
        client.until(time.monotonic() + 0.5).get("https://example.org/a")
    assert slept == []


def test_an_answer_that_comes_too_late_is_neither_used_nor_kept():
    calls = []

    def slow(method, url, headers, body, timeout):
        calls.append(url)
        time.sleep(0.05)
        return RawResponse(200, {}, b"late")

    client = Client(transport=slow)
    with pytest.raises(OutOfTimeError):
        client.until(time.monotonic() + 0.01).get("https://example.org/a")
    assert not client.get("https://example.org/a", max_age=99).from_cache
    assert len(calls) == 2


def test_a_request_that_the_end_of_the_time_cut_off_is_no_page_that_failed():
    def cut(method, url, headers, body, timeout):
        time.sleep(0.05)
        raise FetchError("timed out")

    client = Client(transport=cut, retries=0)
    with pytest.raises(OutOfTimeError):
        client.until(time.monotonic() + 0.01).get("https://example.org/a")
    with pytest.raises(FetchError, match="timed out"):
        client.get("https://example.org/a")


def test_no_item_is_begun_after_the_time_is_up():
    begun = []

    def step(number):
        begun.append(number)
        time.sleep(0.2)

    assert list(as_they_finish(step, range(9), workers=2, until=time.monotonic() + 0.1)) == []
    time.sleep(0.3)
    # One item for each worker. On a busy computer a worker may start too late even for that.
    assert set(begun) <= {0, 1}


def test_the_moment_holds_for_everything_that_a_step_begins(tmp_path):
    calls = []
    trackr = Trackr(tmp_path, client=Client(transport=answers(calls)))
    bounded = trackr.twin(time.monotonic() - 1)
    with pytest.raises(OutOfTimeError):
        bounded.twin().client.get("https://example.org/a")
    trackr.twin().client.get("https://example.org/a")
    assert len(calls) == 1

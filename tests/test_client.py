"""The client must be unable to write, must keep its token at home, and must respect quotas."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

import gsoc_trackr
from gsoc_trackr.net import Client, FetchError, RateBudgetError, WriteRefusedError
from gsoc_trackr.net.cache import ResponseCache
from gsoc_trackr.net.client import GRAPHQL_URL, RawResponse, assert_read_only, urllib_transport

API = "https://api.github.com/repos/o/r"
TOKEN = "t0ken-value"


class FakeTransport:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls = [*self.calls, (method, url, dict(headers), body)]
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def reply(status=200, body=b"{}", **headers):
    return RawResponse(status, {k.replace("_", "-"): v for k, v in headers.items()}, body)


def client(transport, **options):
    options = {"sleep": lambda s: None, "clock": lambda: 1000.0, **options}
    return Client(transport=transport, **options)


# Read-only


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "post", "OPTIONS", "MERGE", ""])
def test_every_writing_method_is_refused_before_sending(method):
    transport = FakeTransport(reply())
    with pytest.raises(WriteRefusedError):
        client(transport, token=TOKEN)._send(method, f"{API}/issues", {}, None)
    assert transport.calls == []


@pytest.mark.parametrize(
    "document",
    ["mutation { addStar(input: {}) { clientMutationId } }", "query { a } mutation { b }", "", "nonsense ~"],
)
def test_graphql_mutations_are_refused_before_sending(document):
    transport = FakeTransport(reply())
    with pytest.raises(WriteRefusedError):
        client(transport, token=TOKEN).graphql(document)
    assert transport.calls == []


@pytest.mark.parametrize(
    "url",
    ["https://api.github.com/graphql/", "https://api.github.com/graphql?x=1", "https://evil.example/graphql"],
)
def test_graphql_post_is_only_allowed_to_the_exact_endpoint(url):
    with pytest.raises(WriteRefusedError):
        assert_read_only("POST", url, json.dumps({"query": "{ viewer { login } }"}).encode())


@pytest.mark.parametrize(
    "path",
    ["graphql", "%67raphql", "graphql/", "graphql/.", "graphql;x=1", "GraphQL", "graphql%2F", "a/../graphql"],
)
def test_a_mutation_over_get_is_refused_however_the_endpoint_is_spelt(path):
    url = f"https://gitlab.example/api/{path}?query="
    with pytest.raises(WriteRefusedError):
        assert_read_only("GET", f"{url}mutation%7Bx%7D", None)
    assert_read_only("GET", f"{url}%7Bx%7D", None)
    assert_read_only("GET", "https://pages.example/graphql-guide?query=mutation%7Bx%7D", None)


def test_get_with_a_body_is_refused():
    with pytest.raises(WriteRefusedError):
        assert_read_only("GET", API, b"{}")


def test_variables_cannot_smuggle_a_mutation():
    transport = FakeTransport(reply(body=b'{"data": {}}'))
    client(transport).graphql("query($q: String!) { search(query: $q) { x } }", {"q": "} mutation { x }"})
    sent = json.loads(transport.calls[0][3])
    assert sent["query"].startswith("query(")


def test_redirected_graphql_is_refused():
    transport = FakeTransport(reply(307, location="https://api.github.com/user/starred/o/r"))
    with pytest.raises(WriteRefusedError):
        client(transport, token=TOKEN).graphql("{ viewer { login } }")
    assert len(transport.calls) == 1


def test_no_other_module_opens_network_connections():
    """Only net/client.py may reach the network, so there is one gate to check."""
    forbidden = {
        "urllib.request",
        "http.client",
        "socket",
        "requests",
        "httpx",
        "aiohttp",
        "ftplib",
        "smtplib",
    }
    package = Path(gsoc_trackr.__file__).parent
    offenders = []
    for path in package.rglob("*.py"):
        if path.relative_to(package).as_posix() == "net/client.py":
            continue
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or "", *(f"{node.module}.{alias.name}" for alias in node.names)]
            offenders += [(path.name, n) for n in names if n in forbidden]
    assert offenders == []


def test_no_module_shells_out_to_gh_or_git_push():
    package = Path(gsoc_trackr.__file__).parent
    pattern = re.compile(r"""["']gh["']\s*,\s*["'](?!auth)|["']push["']""")
    assert [p.name for p in package.rglob("*.py") if pattern.search(p.read_text("utf-8"))] == []


# Token handling


def test_token_is_sent_only_to_the_github_api():
    transport = FakeTransport(reply())
    for url in [API, "https://example.org/x", "http://api.github.com/x", "https://api.github.com.evil.org/x"]:
        client(transport, token=TOKEN).get(url)
    assert ["Authorization" in headers for _, _, headers, _ in transport.calls] == [True, False, False, False]


def test_token_does_not_follow_a_redirect_off_github():
    transport = FakeTransport(reply(302, location="https://storage.example/x"), reply(200, b"ok"))
    client(transport, token=TOKEN).get(API)
    assert "Authorization" in transport.calls[0][2]
    assert "Authorization" not in transport.calls[1][2]


def test_https_is_not_downgraded_by_a_redirect():
    transport = FakeTransport(reply(302, location="http://example.org/x"), reply())
    with pytest.raises(FetchError, match="https"):
        client(transport).get("https://example.org/x")


def test_a_redirect_to_an_address_that_cannot_be_read_is_an_error():
    transport = FakeTransport(reply(302, location="https://[bad"), reply())
    with pytest.raises(FetchError, match="cannot be read"):
        client(transport).get("https://example.org/x")


def test_token_is_not_in_repr_or_errors():
    transport = FakeTransport(reply(404, b"missing"))
    subject = client(transport, token=TOKEN)
    with pytest.raises(FetchError) as caught:
        subject.get(API)
    assert TOKEN not in repr(subject) + str(caught.value) + str(vars(subject).keys())


@pytest.mark.parametrize(
    "answer",
    [
        reply(200, f'{{"you sent": "Bearer {TOKEN}"}}'.encode()),
        reply(400, f"bad header: Bearer {TOKEN}".encode()),
        reply(302, location=f"https://storage.example/{TOKEN}"),
        reply(200, link=f'<{API}?page=2&key={TOKEN}>; rel="next"'),
    ],
)
def test_an_answer_that_repeats_the_token_is_not_used(answer):
    transport = FakeTransport(answer)
    cache = ResponseCache(":memory:")
    with pytest.raises(FetchError, match="repeats the token") as caught:
        client(transport, token=TOKEN, cache=cache).get(API)
    assert TOKEN not in str(caught.value)
    assert {url for _, url, _, _ in transport.calls} == {API}
    assert cache.get(f"GET  {API}") is None


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/x",
        "http://localhost/x",
        "http://169.254.169.254/latest",
        "http://10.0.0.1",
        "http://[::1]/",
        "file:///etc/passwd",
        "https://user:pw@example.org/",
    ],
)
def test_local_targets_are_refused(url):
    with pytest.raises(FetchError):
        urllib_transport("GET", url, {}, None, 5)


# Cache and quota


def test_unchanged_page_is_revalidated_with_its_etag():
    transport = FakeTransport(reply(200, b"v1", etag='"1"'), reply(304))
    subject = client(transport)
    first, second = subject.get(API), subject.get(API)
    assert transport.calls[1][2]["If-None-Match"] == '"1"'
    assert (first.body, second.body) == (b"v1", b"v1")
    assert (first.from_cache, second.from_cache) == (False, True)


def test_a_late_not_modified_does_not_bring_an_older_page_back():
    cache = ResponseCache(":memory:")
    Client(cache, transport=FakeTransport(reply(200, b"old", etag='"1"'))).get(API)
    other = Client(cache, transport=FakeTransport(reply(200, b"new", etag='"2"')))

    def late(method, url, headers, body, timeout):
        other.get(API)  # what another thread reads while this answer is on its way
        return reply(304)

    assert Client(cache, transport=late).get(API).body == b"new"
    kept = other.get(API, max_age=3600)
    assert (kept.body, kept.headers["etag"]) == (b"new", '"2"')


def test_fresh_cache_answers_without_a_request():
    transport = FakeTransport(reply(200, b"v1"))
    subject = Client(transport=transport)
    subject.get(API)
    assert subject.get(API, max_age=3600).from_cache
    assert len(transport.calls) == 1


def test_failed_responses_are_not_cached():
    transport = FakeTransport(reply(404), reply(200, b"now"))
    subject = client(transport)
    with pytest.raises(FetchError):
        subject.get(API)
    assert subject.get(API, max_age=3600).body == b"now"


def test_a_stored_not_found_is_no_page_for_somebody_who_asked_for_one():
    transport = FakeTransport(reply(404, b"no such page"))
    subject = Client(transport=transport)
    assert subject.get(API, ok=(200, 404)).status == 404
    with pytest.raises(FetchError, match="returned 404"):
        subject.get(API, max_age=3600)
    assert len(transport.calls) == 1


def test_pages_follow_next_links():
    transport = FakeTransport(reply(200, b"1", link=f'<{API}?page=2>; rel="next"'), reply(200, b"2"))
    assert [p.body for p in client(transport).pages(API)] == [b"1", b"2"]


def test_quota_reserve_stops_requests_and_reports_reset():
    transport = FakeTransport(reply(200, b"1", x_ratelimit_remaining="200", x_ratelimit_reset="5000"))
    subject = client(transport, token=TOKEN, reserve=200)
    subject.get(API)
    with pytest.raises(RateBudgetError) as caught:
        subject.get(API)
    assert caught.value.resets_at == 5000
    assert len(transport.calls) == 1


def test_limits_say_what_to_do():
    used_up = reply(403, b"", x_ratelimit_remaining="0", x_ratelimit_reset="5000")
    with pytest.raises(RateBudgetError, match="60 requests an hour.*GSOC_TRACKR_GITHUB_TOKEN") as caught:
        client(FakeTransport(used_up)).get(API)
    assert "until 01:23 UTC" in str(caught.value)
    with pytest.raises(RateBudgetError, match="until 01:23 UTC") as caught:
        client(FakeTransport(used_up), token=TOKEN).get(API)
    assert "GSOC_TRACKR_GITHUB_TOKEN" not in str(caught.value)


def test_short_quota_wait_is_slept_through():
    waits = []
    transport = FakeTransport(reply(200, b"1", x_ratelimit_remaining="0", x_ratelimit_reset="1030"), reply())
    subject = client(transport, token=TOKEN, sleep=waits.append)
    subject.get(API)
    subject.get(API)
    assert waits == [31.0]


def test_retry_after_is_honoured():
    waits = []
    transport = FakeTransport(reply(429, retry_after="7"), reply(200, b"ok"))
    assert client(transport, sleep=waits.append).get(API).body == b"ok"
    assert waits == [7.0]


def test_plain_403_is_an_error_not_a_rate_limit():
    with pytest.raises(FetchError) as caught:
        client(FakeTransport(reply(403, b"blocked"))).get(API)
    assert not isinstance(caught.value, RateBudgetError)


def test_server_errors_are_retried_then_reported():
    transport = FakeTransport(reply(502))
    with pytest.raises(FetchError):
        client(transport, retries=2).get(API)
    assert len(transport.calls) == 3


def test_graphql_errors_are_raised():
    transport = FakeTransport(reply(200, b'{"errors": [{"message": "nope"}]}'))
    with pytest.raises(FetchError, match="nope"):
        client(transport).graphql("{ viewer { login } }")


def test_graphql_url_constant():
    assert GRAPHQL_URL == "https://api.github.com/graphql"

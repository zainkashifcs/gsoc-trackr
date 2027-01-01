"""HTTP client that can read and cannot write.

Every request leaves through ``Client._send``. It refuses any method except GET and HEAD, with one
exception: a POST to GitHub's GraphQL endpoint whose document contains only queries.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import http.client
import io
import ipaddress
import json
import os
import random
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache, wraps
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from gsoc_trackr import __version__
from gsoc_trackr.net.cache import CachedResponse, ResponseCache
from gsoc_trackr.net.graphql_guard import is_read_only
from gsoc_trackr.timeutil import FORMAT, parse_utc

GITHUB_API_HOST = "api.github.com"
GRAPHQL_URL = f"https://{GITHUB_API_HOST}/graphql"
USER_AGENT = f"gsoc-trackr/{__version__} (read-only)"
MAX_BODY_BYTES = 80 * 1024 * 1024
# GitHub allows 100 requests at once for everything a person runs. This leaves room for other programs.
GITHUB_AT_ONCE = 12
_KEPT_HEADERS = ("etag", "last-modified", "content-type", "link", "date")


class WriteRefusedError(PermissionError):
    """A request that could change something was refused before it left this process."""


class FetchError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class TLSVerificationError(FetchError):
    """The peer certificate could not be verified with the available trust roots."""


class OutOfTimeError(RuntimeError):
    """The answer that a request was for has been given, or has to be given now.

    This is no failure of a page. Whoever goes on without a page that failed must not go on after this, or the
    pages that were left out would look as if they said nothing.
    """

    def __init__(self, reason: str = "the time for this answer is over") -> None:
        super().__init__(reason)


class RateBudgetError(FetchError):
    """Stopped to protect a rate limit. Finished work is cached, so running again resumes."""

    def __init__(self, message: str, resets_at: float | None) -> None:
        super().__init__(message, 429)
        self.resets_at = resets_at


@dataclass(frozen=True, slots=True)
class RawResponse:
    status: int
    headers: dict[str, str]
    body: bytes


@dataclass(frozen=True, slots=True)
class Response:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes
    fetched_at: str
    from_cache: bool
    changed: bool = False

    @property
    def body_sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    @property
    def etag(self) -> str | None:
        return self.headers.get("etag")

    @property
    def last_modified(self) -> str | None:
        return self.headers.get("last-modified")

    def json(self) -> Any:
        return json.loads(self.body)

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    @property
    def next_url(self) -> str | None:
        for part in self.headers.get("link", "").split(","):
            target, _, parameters = part.partition(";")
            if 'rel="next"' in parameters:
                return target.strip().strip("<>")
        return None


Transport = Callable[[str, str, Mapping[str, str], bytes | None, float], RawResponse]


def assert_read_only(method: str, url: str, body: bytes | None) -> None:
    """Refuse anything that is not a read. This is the only gate, so keep it simple."""
    if method in {"GET", "HEAD"}:
        if body is not None:
            raise WriteRefusedError(f"{method} with a request body refused: {url}")
        parts = urlsplit(url)
        if _endpoint(parts.path) == "graphql":
            documents = parse_qs(parts.query).get("query", [])
            if not documents or not all(map(is_read_only, documents)):
                raise WriteRefusedError(f"GraphQL over GET without a plain query refused: {url[:200]}")
        return
    if method == "POST" and url == GRAPHQL_URL and body is not None:
        try:
            document = json.loads(body)["query"]
        except (ValueError, KeyError, TypeError) as error:
            raise WriteRefusedError("GraphQL request without a readable query") from error
        if isinstance(document, str) and is_read_only(document):
            return
        raise WriteRefusedError("GraphQL document contains something other than queries")
    raise WriteRefusedError(f"{method} refused: this client only reads ({url})")


def _endpoint(path: str) -> str:
    """The last part of a path as a server reads it."""
    parts = (part.partition(";")[0].lower() for part in reversed(unquote(path).split("/")))
    return next((part for part in parts if part not in {"", "."}), "")


_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _is_public(text: str) -> bool:
    address = ipaddress.ip_address(text.partition("%")[0])
    if address in _NAT64:  # leads to the IPv4 address in its last four bytes
        address = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    if isinstance(address, ipaddress.IPv6Address) and (address.is_site_local or address.sixtofour):
        return False
    return address.is_global and not address.is_multicast


def public_addresses(host: str, port: int) -> list[str]:
    """Where a name leads. Refused if any of it is local or private, because names come from untrusted pages."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise FetchError(f"cannot resolve {host}: {error}") from error
    addresses = [str(where[0]) for *_, where in found]
    if not all(map(_is_public, addresses)):
        raise FetchError(f"{host} is not a public address")
    return addresses


def assert_plain_address(url: str) -> None:
    """Refuse everything but a web address without a password in it."""
    parts = urlsplit(url)
    if parts.scheme not in {"https", "http"} or not parts.hostname:
        raise FetchError(f"unsupported URL: {url}")
    if parts.username or parts.password:
        raise FetchError("URLs with embedded credentials are refused")


def _connect(host: str, port: int, timeout: float) -> socket.socket:
    """Connect to an address that was checked. Looked up again, the name could lead to another one."""
    failure: OSError | None = None
    for address in public_addresses(host, port):
        try:
            found = socket.create_connection((address, port), timeout)
        except OSError as error:
            failure = error
        else:
            found.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return found
    raise failure or FetchError(f"cannot resolve {host}")


_CA_ENV = ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")
_CA_PATHS = (
    "/etc/ssl/cert.pem",
    "/opt/homebrew/etc/openssl@3/cert.pem",
    "/usr/local/etc/openssl@3/cert.pem",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
)
_KEYCHAIN = "/System/Library/Keychains/SystemRootCertificates.keychain"
_TLS_LOCK = threading.Lock()


def _build_tls_context() -> tuple[ssl.SSLContext, str]:
    """Use Python's defaults plus locally available trust roots, without changing global SSL settings."""
    ctx = ssl.create_default_context()
    empty = True
    with suppress(NotImplementedError):
        empty = not ctx.cert_store_stats()["x509_ca"]
    paths = ssl.get_default_verify_paths()
    checked = ["Python default trust store", *(p for p in (paths.cafile, paths.capath) if p)]
    supplement = empty or sys.platform == "darwin"
    with suppress(ImportError, OSError):
        import truststore

        native = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        native.load_default_certs()
        ctx = native
        checked.append("truststore")
        supplement = True
    with suppress(ImportError, OSError):
        import certifi

        bundle = certifi.where()
        checked.append(bundle)
        supplement = True
        ctx.load_verify_locations(cafile=bundle)
    if supplement and sys.platform != "win32":
        for path in _CA_PATHS:
            checked.append(path)
            if Path(path).is_file():
                with suppress(OSError):
                    ctx.load_verify_locations(cafile=path)
    if sys.platform == "darwin":
        checked.append(_KEYCHAIN)
        with suppress(OSError, subprocess.SubprocessError, UnicodeError, ValueError):
            roots = subprocess.run(  # noqa: S603 - fixed system executable and keychain
                ["/usr/bin/security", "find-certificate", "-a", "-p", _KEYCHAIN],
                capture_output=True,
                text=True,
                check=True,
                timeout=5,
            )
            if roots.stdout:
                ctx.load_verify_locations(cadata=roots.stdout)
    for name in _CA_ENV:
        if location := os.environ.get(name):
            checked.append(f"{name}={location}")
            try:
                if name == "SSL_CERT_DIR" or Path(location).is_dir():
                    ctx.load_verify_locations(capath=location)
                else:
                    ctx.load_verify_locations(cafile=location)
            except OSError as error:
                raise TLSVerificationError(
                    f"Cannot load {name}={location} ({error}). Check the path or set SSL_CERT_FILE "
                    "to a readable PEM bundle of trusted CA certificates."
                ) from error
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.check_hostname = True
    ctx.set_alpn_protocols(["http/1.1"])
    return ctx, ", ".join(checked)


@lru_cache(maxsize=1)
def _context_for(platform: str, locations: tuple[str | None, ...]) -> tuple[ssl.SSLContext, str]:
    return _build_tls_context()


def _tls_context_and_checked() -> tuple[ssl.SSLContext, str]:
    with _TLS_LOCK:
        return _context_for(sys.platform, tuple(os.environ.get(name) for name in _CA_ENV))


def _tls_context() -> ssl.SSLContext:
    return _tls_context_and_checked()[0]


def _verification_error(url: str, error: BaseException) -> TLSVerificationError:
    _, checked = _tls_context_and_checked()
    return TLSVerificationError(
        f"TLS certificate verification failed for {url} ({error}). Checked {checked}. "
        "Set SSL_CERT_FILE to the path of a trusted PEM CA bundle, including your organisation's "
        "root certificate if it inspects HTTPS."
    )


class _Plain(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = _connect(self.host, self.port, self.timeout)


class _Secure(http.client.HTTPSConnection):
    def connect(self) -> None:
        self.sock = self._context.wrap_socket(
            _connect(self.host, self.port, self.timeout), server_hostname=self.host
        )


class _Request(urllib.request.Request):
    """Knows whether a proxy from the user's settings carries it. That one may stand on a local address."""

    through_proxy = False

    def set_proxy(self, host: str, type: str) -> None:
        # The proxy looks the name up itself, so what is known here is the most that can be checked.
        parts = urlsplit(self.full_url)
        public_addresses(parts.hostname or "", parts.port or 443)
        self.through_proxy = True
        super().set_proxy(host, type)


class _Http(urllib.request.HTTPHandler):
    def http_open(self, request: _Request) -> http.client.HTTPResponse:
        return self.do_open(http.client.HTTPConnection if request.through_proxy else _Plain, request)


class _Https(urllib.request.HTTPSHandler):
    def https_open(self, request: _Request) -> http.client.HTTPResponse:
        kind = http.client.HTTPSConnection if request.through_proxy else _Secure
        return self.do_open(kind, request, context=_tls_context())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are followed by the client, which re-checks every hop."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect, _Http, _Https)


def urllib_transport(
    method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float
) -> RawResponse:
    """Send one request. Whatever goes wrong until the last byte is a ``FetchError``."""
    try:
        assert_plain_address(url)
        request = _Request(url, data=body, headers=dict(headers), method=method)
        try:
            reply = _OPENER.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            reply = error
        with reply:
            data = reply.read(MAX_BODY_BYTES + 1)
            left = getattr(reply, "length", None)
            status, kept = reply.status, {k.lower(): v for k, v in reply.headers.items()}
    except (OSError, http.client.HTTPException, ValueError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise _verification_error(url, reason) from error
        raise FetchError(f"{method} {url} failed: {error or type(error).__name__}") from error
    if left and len(data) <= MAX_BODY_BYTES:
        raise FetchError(f"{method} {url} failed: the answer ended {left} bytes early")
    data = _unpacked(url, data, kept.get("content-encoding", ""))
    if len(data) > MAX_BODY_BYTES:
        raise FetchError(f"{url} is larger than {MAX_BODY_BYTES} bytes")
    return RawResponse(status, kept, data)


def _unpacked(url: str, data: bytes, encoding: str) -> bytes:
    """Some servers compress although they were asked not to."""
    kind = encoding.strip().lower()
    if not data or kind in {"", "identity"}:
        return data
    if kind not in {"gzip", "x-gzip"}:
        raise FetchError(f"{url} answered in the encoding {kind}, which cannot be read")
    try:
        return gzip.GzipFile(fileobj=io.BytesIO(data)).read(MAX_BODY_BYTES + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise FetchError(f"{url} sent compressed text that cannot be read: {error}") from error


def _expect(url: str, reply: RawResponse | CachedResponse, ok: Iterable[int]) -> None:
    if reply.status not in set(ok):
        raise FetchError(f"GET {url} returned {reply.status}: {reply.body[:200]!r}", reply.status)


def _next_hop(here: str, location: str) -> str:
    """Where a redirect leads. After a secure address only another secure one is followed."""
    try:
        target = urljoin(here, location)
        secure = urlsplit(target).scheme == "https"
    except ValueError as error:
        raise FetchError(f"redirect from {here} to an address that cannot be read") from error
    if urlsplit(here).scheme == "https" and not secure:
        raise FetchError(f"redirect from https to {target} refused")
    return target


def _redact_errors(operation):
    """Protect errors from transports, validators and cache reads, including chained exceptions."""

    @wraps(operation)
    def protected(self, *args, **kwargs):
        try:
            return operation(self, *args, **kwargs)
        except Exception as error:
            self._redact(error)
            raise

    return protected


class Client:
    def __init__(
        self,
        cache: ResponseCache | None = None,
        *,
        token: str | None = None,
        transport: Transport = urllib_transport,
        reserve: int = 200,
        max_wait: float = 90.0,
        retries: int = 3,
        timeout: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._cache = cache or ResponseCache(":memory:")
        self.__token = token
        self._transport = transport
        self._reserve = reserve
        self._max_wait = max_wait
        self._retries = retries
        self._timeout = timeout
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.Lock()
        self._places = threading.BoundedSemaphore(GITHUB_AT_ONCE)
        self._quota: dict[str, tuple[int, float]] = {}
        self._sent = [0]
        self._stop: float | None = None
        self._anon_cache = False
        self._redirect_check: Callable[[str], bool] | None = None

    def __repr__(self) -> str:
        return f"Client(authenticated={self.authenticated})"

    def _redact(self, error: Exception) -> None:
        token = self.__token
        if not token:
            return
        if token in str(error):
            message = str(error).replace(token, "[redacted]")
            if isinstance(error, (FetchError, OutOfTimeError, WriteRefusedError)):
                error.args = (message,)
            else:
                raise FetchError(message) from None
        # A lower-level exception can echo a credential even when the wrapper doesn't.
        error.__cause__ = None
        error.__suppress_context__ = True

    @property
    def authenticated(self) -> bool:
        return self.__token is not None

    @property
    def requests_sent(self) -> int:
        return self._sent[0]

    def until(self, moment: float) -> Client:
        """The same client, cache and limits, for work that ends at a moment of ``time.monotonic``.

        Nothing is sent after it, and a request that is still open then is given up.
        """
        bounded = copy.copy(self)
        bounded._stop = moment if self._stop is None else min(self._stop, moment)
        return bounded

    def anonymous(self, *, redirect_check: Callable[[str], bool] | None = None) -> Client:
        """An unauthenticated view that never sends credentials and uses an isolated public cache namespace."""
        public = copy.copy(self)
        public.__token = None
        public._anon_cache = True
        public._redirect_check = redirect_check
        return public

    def with_retries(self, retries: int) -> Client:
        """A view of this client with a custom retry ceiling (e.g. 0 for instant rate-limit fallbacks)."""
        clone = copy.copy(self)
        clone._retries = max(0, int(retries))
        return clone

    # Reading

    @_redact_errors
    def get(
        self,
        url: str,
        *,
        accept: str | None = None,
        max_age: float = 0.0,
        ok: Iterable[int] = (200,),
    ) -> Response:
        """GET a URL. Within ``max_age`` seconds the cache answers; after that it is revalidated."""
        prefix = "ANON " if self._anon_cache else ""
        key = f"{prefix}GET {accept or ''} {url}"
        if self.__token and self.__token in key:
            raise FetchError("the request URL or Accept header contains the token")
        cached = self._read_cache(key)
        if cached and max_age > 0 and self._age(cached) < max_age:
            # Somebody who accepts "not found" may have left it there.
            _expect(url, cached, ok)
            return Response(url, cached.status, cached.headers, cached.body, cached.fetched_at, True)
        headers = {"Accept": accept} if accept else {}
        if cached and "etag" in cached.headers:
            headers = {**headers, "If-None-Match": cached.headers["etag"]}
        elif cached and "last-modified" in cached.headers:
            headers = {**headers, "If-Modified-Since": cached.headers["last-modified"]}
        raw = self._send("GET", url, headers, None)
        if raw.status == 304 and cached:
            with self._lock:
                validators = {k.lower(): v for k, v in raw.headers.items() if k.lower() in _KEPT_HEADERS}
                held = self._cache.confirm(key, cached, self.now, headers=validators)
            _expect(url, held, ok)
            return Response(url, held.status, held.headers, held.body, held.fetched_at, True)
        _expect(url, raw, ok)
        return self._store(key, url, raw, cached)

    def pages(self, url: str, *, limit: int | None = None, **options: Any) -> Iterator[Response]:
        """Follow ``Link: rel="next"``. Each page is cached, so an interrupted walk resumes."""
        following: str | None = url
        count = 0
        while following and (limit is None or count < limit):
            page = self.get(following, **options)
            yield page
            following = page.next_url
            count += 1

    def get_many(self, urls: Iterable[str], *, workers: int = 8, **options: Any) -> list[Response]:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(lambda url: self.get(url, **options), urls))

    @_redact_errors
    def graphql(
        self,
        query: str,
        variables: Mapping[str, Any] | None = None,
        *,
        max_age: float = 0.0,
        missing_ok: bool = False,
    ) -> Response:
        """Send a query. With ``missing_ok`` a field that GitHub cannot find comes back as null."""
        body = json.dumps({"query": query, "variables": dict(variables or {})}, sort_keys=True).encode()
        assert_read_only("POST", GRAPHQL_URL, body)
        key = f"GRAPHQL {hashlib.sha256(body).hexdigest()}"
        cached = self._read_cache(key)
        if cached and max_age > 0 and self._age(cached) < max_age:
            return Response(GRAPHQL_URL, 200, cached.headers, cached.body, cached.fetched_at, True)
        raw = self._send("POST", GRAPHQL_URL, {"Content-Type": "application/json"}, body)
        if raw.status != 200:
            raise FetchError(f"GraphQL returned {raw.status}: {raw.body[:200]!r}", raw.status)
        errors = json.loads(raw.body).get("errors") or []
        if missing_ok:
            errors = [e for e in errors if e.get("type") != "NOT_FOUND"]
        if errors:
            raise FetchError(f"GraphQL errors: {errors[0].get('message', errors[0])}")
        return self._store(key, GRAPHQL_URL, raw, cached)

    # Sending

    @_redact_errors
    def _send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> RawResponse:
        assert_read_only(method, url, body)
        hop = url
        for _ in range(6):
            raw = self._send_with_retries(method, hop, headers, body)
            if raw.status not in {301, 302, 303, 307, 308} or "location" not in raw.headers:
                return raw
            if method != "GET":
                raise WriteRefusedError(f"redirect of a {method} request refused: {url}")
            hop = _next_hop(hop, raw.headers["location"])
            if self._redirect_check is not None and not self._redirect_check(hop):
                raise FetchError(f"redirect from {url} to untrusted origin refused: {hop}")
        raise FetchError(f"too many redirects from {url}")

    def _send_with_retries(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> RawResponse:
        for attempt in range(self._retries + 1):
            assert_read_only(method, url, body)
            self._check_budget(url)
            last = attempt == self._retries
            place = self._places if urlsplit(url).netloc == GITHUB_API_HOST else nullcontext()
            try:
                with place:
                    raw = self._transport(
                        method, url, self._headers_for(url, headers), body, self._time_left()
                    )
            except (OutOfTimeError, TLSVerificationError):
                raise
            except ssl.SSLCertVerificationError as error:
                raise _verification_error(url, error) from error
            except urllib.error.URLError as error:
                if isinstance(error.reason, ssl.SSLCertVerificationError):
                    raise _verification_error(url, error.reason) from error
                raise FetchError(f"{method} {url} failed: {error}") from error
            except FetchError as error:
                if isinstance(error.__cause__, ssl.SSLCertVerificationError):
                    raise _verification_error(url, error.__cause__) from error
                self._time_left()  # what the end of the time cut off is no page that failed
                if last:
                    raise
                self._pause(2**attempt + random.random())  # noqa: S311
                continue
            with self._lock:
                self._sent[0] += 1
            self._refuse_repeated_token(raw)
            self._note_quota(url, raw)
            self._time_left()
            wait = self._retry_wait(raw, attempt)
            if wait is None:
                return raw
            if raw.status in {403, 429} and (last or wait > self._max_wait):
                raise self._limited(url, f"rate limited by {urlsplit(url).hostname}", self._clock() + wait)
            if last:
                return raw
            self._pause(wait)
        raise AssertionError("unreachable")

    def _time_left(self) -> float:
        """Seconds that a request may take. Ends the work if there are none."""
        if self._stop is None:
            return self._timeout
        left = self._stop - time.monotonic()
        if left <= 0:
            raise OutOfTimeError
        return min(self._timeout, left)

    def _pause(self, seconds: float) -> None:
        if self._stop is not None and time.monotonic() + seconds >= self._stop:
            raise OutOfTimeError(
                f"a wait of {seconds:.0f} seconds is longer than the time left for this answer"
            )
        self._sleep(seconds)

    def _headers_for(self, url: str, extra: Mapping[str, str]) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity", **extra}
        parts = urlsplit(url)
        # The token goes to GitHub's API over TLS and nowhere else, including after a redirect.
        if self.__token and parts.scheme == "https" and parts.netloc == GITHUB_API_HOST:
            headers = {**headers, "Authorization": f"Bearer {self.__token}"}
        return headers

    def _refuse_repeated_token(self, raw: RawResponse) -> None:
        """An answer that repeats the token would carry it into errors, the cache or the next address."""
        token = self.__token
        if token and (token.encode() in raw.body or any(token in value for value in raw.headers.values())):
            raise FetchError("the answer repeats the token, so it is not used")

    def _retry_wait(self, raw: RawResponse, attempt: int) -> float | None:
        if raw.status in {500, 502, 503, 504}:
            return self._retry_after(raw) or 2**attempt + random.random()  # noqa: S311
        if raw.status not in {403, 429}:
            return None
        retry_after = self._retry_after(raw)
        if retry_after is not None:
            return retry_after
        if raw.headers.get("x-ratelimit-remaining") == "0":
            return max(0.0, float(raw.headers.get("x-ratelimit-reset", 0)) - self._clock()) + 1
        if raw.status == 429 or b"secondary rate limit" in raw.body.lower():
            return 30.0 * (attempt + 1)
        return None

    def _retry_after(self, raw: RawResponse) -> float | None:
        value = raw.headers.get("retry-after")
        if value is None:
            return None
        if value.isdigit():
            return float(value)
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - self._clock())
        except (TypeError, ValueError):
            return None

    # Quota

    def _note_quota(self, url: str, raw: RawResponse) -> None:
        if urlsplit(url).netloc != GITHUB_API_HOST or "x-ratelimit-remaining" not in raw.headers:
            return
        resource = raw.headers.get("x-ratelimit-resource", "core")
        state = (int(raw.headers["x-ratelimit-remaining"]), float(raw.headers.get("x-ratelimit-reset", 0)))
        with self._lock:
            self._quota[resource] = state

    def _check_budget(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.netloc != GITHUB_API_HOST:
            return
        first = parts.path.strip("/").split("/")[0]
        resource = first if first in {"graphql", "search"} else "core"
        remaining, resets_at = self._quota.get(resource, (None, 0.0))
        if remaining is None or resets_at <= self._clock():
            return
        # The search limit is 30 a minute, so the reserve only makes sense for the hourly limits.
        floor = 1 if resource == "search" else self._reserve
        if remaining > floor or (self.__token is None and remaining > 0):
            return
        wait = resets_at - self._clock() + 1
        if wait <= self._max_wait:
            self._pause(wait)
            return
        reserve = f", and {floor} are kept for other programs" if self.__token else ""
        raise self._limited(url, f"{remaining} GitHub {resource} requests are left{reserve}", resets_at)

    def _limited(self, url: str, what: str, resets_at: float) -> RateBudgetError:
        text = f"{what}, until {datetime.fromtimestamp(resets_at, UTC):%H:%M} UTC"
        if self.__token is None and urlsplit(url).netloc == GITHUB_API_HOST:
            text += ". Without a token GitHub allows 60 requests an hour. Set GSOC_TRACKR_GITHUB_TOKEN to get 5,000"
        return RateBudgetError(text, resets_at)

    def quota(self) -> dict[str, tuple[int, float]]:
        with self._lock:
            return dict(self._quota)

    # Cache

    @property
    def now(self) -> str:
        return datetime.fromtimestamp(self._clock(), UTC).strftime(FORMAT)

    def _age(self, cached: CachedResponse) -> float:
        return self._clock() - parse_utc(cached.fetched_at).timestamp()

    def _read_cache(self, key: str) -> CachedResponse | None:
        with self._lock:
            return self._cache.get(key)

    def _write_cache(self, key: str, response: CachedResponse) -> None:
        with self._lock:
            self._cache.put(key, response)

    def _store(self, key: str, url: str, raw: RawResponse, previous: CachedResponse | None) -> Response:
        kept = {k.lower(): v for k, v in raw.headers.items() if k.lower() in _KEPT_HEADERS}
        cached = CachedResponse(raw.status, kept, raw.body, self.now)
        self._write_cache(key, cached)
        changed = previous is None or previous.body_sha256 != cached.body_sha256
        return Response(url, raw.status, kept, raw.body, cached.fetched_at, False, changed)

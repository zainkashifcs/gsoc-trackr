"""Offline checks for trust roots, error handling and durable HTTP responses."""

from __future__ import annotations

import hashlib
import sqlite3
import ssl
import subprocess
import traceback
import urllib.error
import zlib
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.net import client as net
from gsoc_trackr.net.cache import CachedResponse, ResponseCache
from gsoc_trackr.net.client import RawResponse, TLSVerificationError
from gsoc_trackr.services.context import Trackr, TrackrError

URL = "https://api.github.com/repos/example/test"
NOW = "2026-12-25T00:00:00Z"


@pytest.fixture
def clean_tls(monkeypatch):
    for name in net._CA_ENV:
        monkeypatch.delenv(name, raising=False)
    for name in ("truststore", "certifi"):
        monkeypatch.setitem(net.sys.modules, name, None)
    net._context_for.cache_clear()
    yield
    net._context_for.cache_clear()


def test_strict_tls_by_default(clean_tls):
    context, _ = net._build_tls_context()
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


@pytest.mark.parametrize("name", net._CA_ENV)
def test_environment_rebuilds_context(clean_tls, name, monkeypatch, tmp_path):
    factory = Mock(side_effect=lambda: Mock(cert_store_stats=lambda: {"x509_ca": 1}))
    monkeypatch.setattr(ssl, "create_default_context", factory)
    monkeypatch.setattr(net.sys, "platform", "linux")
    before = net._tls_context()
    path = str(tmp_path if name == "SSL_CERT_DIR" else tmp_path / "roots.pem")
    monkeypatch.setenv(name, path)
    after = net._tls_context()
    assert after is not before and after is net._tls_context()
    after.load_verify_locations.assert_called_once_with(
        **{"capath" if name == "SSL_CERT_DIR" else "cafile": path}
    )
    after.set_alpn_protocols.assert_called_once_with(["http/1.1"])
    assert after.verify_mode == ssl.CERT_REQUIRED and after.check_hostname


def test_macos_roots_are_loaded_without_a_shell(clean_tls, monkeypatch):
    ctx = Mock(cert_store_stats=lambda: {"x509_ca": 0})
    monkeypatch.setattr(ssl, "create_default_context", lambda: ctx)
    monkeypatch.setattr(net.sys, "platform", "darwin")
    runner = Mock(return_value=SimpleNamespace(stdout="root PEM"))
    monkeypatch.setattr(subprocess, "run", runner)
    assert net._build_tls_context()[0] is ctx
    assert runner.call_args.args[0] == ["/usr/bin/security", "find-certificate", "-a", "-p", net._KEYCHAIN]
    assert 0 < runner.call_args.kwargs["timeout"] <= 5
    ctx.load_verify_locations.assert_any_call(cadata="root PEM")
    runner.side_effect = subprocess.TimeoutExpired("security", 5)
    assert net._build_tls_context()[0].verify_mode == ssl.CERT_REQUIRED


def test_empty_store_and_optional_certifi(clean_tls, monkeypatch, tmp_path):
    monkeypatch.setattr(net.sys, "platform", "linux")
    ctx = Mock(cert_store_stats=lambda: {"x509_ca": 0})
    root = tmp_path / "cert.pem"
    root.touch()
    monkeypatch.setattr(net, "_CA_PATHS", (str(root),))
    monkeypatch.setattr(ssl, "create_default_context", lambda: ctx)
    monkeypatch.setitem(net.sys.modules, "certifi", SimpleNamespace(where=lambda: "extra.pem"))
    net._build_tls_context()
    ctx.load_verify_locations.assert_any_call(cafile="extra.pem")
    ctx.load_verify_locations.assert_any_call(cafile=str(root))


@pytest.mark.parametrize("wrapped", [True, False])
def test_peer_verification_never_retries(clean_tls, monkeypatch, wrapped):
    failure = ssl.SSLCertVerificationError("unknown issuer")
    send = Mock(side_effect=urllib.error.URLError(failure) if wrapped else failure)
    if wrapped:
        monkeypatch.setattr(net._OPENER, "open", send)
    pauses = []
    client = Client(transport=net.urllib_transport if wrapped else send, sleep=pauses.append)
    with pytest.raises(TLSVerificationError, match="Checked .*SSL_CERT_FILE"):
        client.get(URL)
    assert send.call_count == 1 and not pauses


def test_redaction_preserves_status_and_hides_nested_errors():
    token = "ghp_private_value"

    def transport(*args):
        try:
            raise OSError(f"unexpected {token}")
        except OSError as error:
            raise FetchError(f"rejected Bearer {token}", 403) from error

    client = Client(token=token, transport=transport, retries=0)
    with pytest.raises(FetchError) as caught:
        client.get(URL)
    assert caught.value.status == 403
    assert token not in "".join(traceback.format_exception(caught.value))
    with pytest.raises(FetchError) as caught:
        client.get(f"{URL}?token={token}")
    assert token not in str(caught.value)


def test_hash_and_validators_track_content_across_304_and_new_responses(tmp_path):
    send = Mock(
        side_effect=[
            RawResponse(200, {"etag": "v1", "last-modified": "Monday"}, b"old"),
            RawResponse(304, {"etag": "v2"}, b""),
            RawResponse(200, {"etag": "v3"}, b"old"),
            RawResponse(200, {"etag": "v4"}, b"new"),
        ]
    )
    with closing(ResponseCache(tmp_path / "http-cache.sqlite")) as cache:
        client = Client(cache, transport=send)
        first = client.get(URL)
        assert first.changed and first.body_sha256 == hashlib.sha256(b"old").hexdigest()
        assert first.etag == "v1" and first.last_modified == "Monday"
        assert not client.get(URL, max_age=100).changed
        held = client.get(URL)
        assert held.from_cache and not held.changed and held.etag == "v2"
        same = client.get(URL)
        assert not same.changed and not same.from_cache
        assert send.call_args.args[2]["If-None-Match"] == "v2"
        new = client.get(URL)
        assert new.changed and new.body_sha256 != first.body_sha256
        assert cache.get(f"GET  {URL}").body_sha256 == new.body_sha256
        assert cache._db.execute("SELECT body_sha256 FROM response").fetchone() == (new.body_sha256,)


def test_migration_and_confirmation_preserve_legacy_entries(tmp_path):
    path = tmp_path / "http-cache.sqlite"
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute("CREATE TABLE response(key TEXT PRIMARY KEY, status, headers, body, fetched_at)")
        db.execute("INSERT INTO response VALUES ('k', 200, '{}', ?, ?)", (zlib.compress(b"body"), NOW))
    with closing(ResponseCache(path)) as cache:
        known = cache.get("k")
        assert known.body == b"body"
        cache.confirm("k", known, NOW)
        assert cache._db.execute("SELECT body_sha256 FROM response").fetchone() == (known.body_sha256,)


def test_cache_filters_authorization_and_prunes_newest_first():
    with closing(ResponseCache(":memory:")) as cache:
        for key in "abc":
            cache.put(key, CachedResponse(200, {"AUTHORIZATION": "secret"}, key.encode(), NOW))
        assert "secret" not in str(cache._db.execute("SELECT headers FROM response").fetchall())
        assert cache.prune(max_entries=2) == 1 and cache.get("a") is None
        assert cache.prune(max_bytes=len(zlib.compress(b"c"))) == 1
        assert cache.get("b") is None and cache.get("c").body == b"c"
        assert cache.prune(max_bytes=0) == 1


def test_damaged_cache_is_quarantined_and_reusable(tmp_path):
    path = tmp_path / "http-cache.sqlite"
    path.write_bytes(b"not a sqlite database")
    with closing(ResponseCache(path)) as cache:
        assert cache.get("k") is None
        cache.put("k", CachedResponse(200, {}, b"ok", NOW))
        assert cache._db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert next(tmp_path.glob("http-cache.sqlite.corrupt.*")).read_bytes() == b"not a sqlite database"
    with closing(ResponseCache(path)) as cache:
        assert cache.get("k").body == b"ok"


def test_damage_detected_on_query_recovers_once(tmp_path, monkeypatch):
    path = tmp_path / "http-cache.sqlite"
    with closing(ResponseCache(path)) as cache:
        failure = sqlite3.DatabaseError("database disk image is malformed")
        failure.sqlite_errorcode = sqlite3.SQLITE_CORRUPT
        monkeypatch.setattr(cache, "_get", Mock(side_effect=[failure, None]))
        assert cache.get("k") is None
        assert list(tmp_path.glob("http-cache.sqlite.corrupt.*"))


def test_damaged_evidence_is_preserved_and_busy_writers_are_not_corruption(tmp_path, monkeypatch):
    path = tmp_path / "trackr.sqlite"
    path.write_bytes(b"damaged evidence database")
    with closing(Trackr(tmp_path)) as trackr:
        assert not trackr.has_archive
        db = trackr.store.connection
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA busy_timeout").fetchone()[0] > 0
    assert next(tmp_path.glob("trackr.sqlite.corrupt.*")).read_bytes() == b"damaged evidence database"
    monkeypatch.setattr(sqlite3, "connect", Mock(side_effect=sqlite3.OperationalError("database is locked")))
    with pytest.raises(TrackrError, match="locked"):
        _ = Trackr(tmp_path).store
    assert path.exists() and len(list(tmp_path.glob("trackr.sqlite.corrupt.*"))) == 1

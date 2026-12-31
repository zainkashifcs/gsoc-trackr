"""A first run against local fixtures only, including failures between the two pages of a year."""

from __future__ import annotations

import json
import threading
from collections import Counter
from contextlib import closing
from unittest.mock import Mock

import pytest

from gsoc_trackr.net import Client, FetchError, RateBudgetError
from gsoc_trackr.net.cache import ResponseCache
from gsoc_trackr.net.client import RawResponse, TLSVerificationError
from gsoc_trackr.services import organisations as service
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.sources.archive import API, MELANGE, archived_years, modern_years


class Archive:
    def __init__(self):
        self.failures = {}
        self.calls = []
        self.meet = None

    def __call__(self, method, url, headers, body, timeout):
        assert method == "GET" and 0 < timeout <= 25
        self.calls.append(url)
        if url in self.failures:
            raise self.failures[url]
        if url.startswith("https://web.archive.org/"):
            year = int(url.split("/")[-1])
            page = f'<a href="/archive/gsoc/{year}/orgs/ice">Ice</a>'
            return RawResponse(200, {}, page.encode())
        if "/api/archive/programs/" not in url:
            raise FetchError("programme temporarily unavailable")
        year, kind = url.strip("/").split("/")[-2:]
        if self.meet and year in {"2016", "2017"} and kind == "organizations":
            self.meet.wait(timeout=5)
        orgs = ["ice", "snow" if int(year) % 2 else "water"]
        if kind == "organizations":
            rows = [{"slug": key, "name": key.title(), "website_url": None} for key in orgs]
        else:
            rows = [{"id": year + key, "organization_slug": key, "title": "T"} for key in orgs]
        return RawResponse(200, {}, json.dumps(rows).encode())


@pytest.fixture
def archive():
    return Archive()


@pytest.fixture
def trackr(tmp_path, archive):
    with closing(Trackr(tmp_path, client=Client(transport=archive, retries=0), now="2026-12-30")) as trackr:
        yield trackr


def test_default_import_is_parallel_and_modern(trackr, archive):
    archive.meet = threading.Barrier(2)
    progress = []
    trackr.say = progress.append
    report = service.update(trackr, programme=False)["archive"]
    assert report["coverage"] == "modern" and report["years_loaded"] == list(range(2016, 2027))
    assert report["years_failed"] == report["warnings"] == []
    assert report["projects"] == 22 and report["organisations"] == 3
    assert len(archive.calls) == 22 and all("/api/archive/" in url for url in archive.calls)
    assert trackr.has_archive and "2016" in progress[0]


@pytest.mark.parametrize(
    "failure",
    [
        FetchError("unavailable", 503),
        TimeoutError(),
        RateBudgetError("limited", None),
        TLSVerificationError("certificate error"),
    ],
)
def test_wayback_is_best_effort_and_runs_after_google(trackr, archive, failure):
    archive.failures[MELANGE.format(year=2012)] = failure
    report = service.update(trackr, programme=False, full_history=True)["archive"]
    assert report["coverage"] == "partial"
    assert report["years_failed"] == report["failed_years"] == [2012]
    assert "2012" in report["warnings"][0]
    assert all("/api/archive/" in url for url in archive.calls[:22])
    assert set(service.find(trackr, "Ice").years) == set(archived_years()) - {2012}
    archive.failures.clear()
    assert service.update(trackr, programme=False, full_history=True)["archive"]["coverage"] == "full"


def test_interrupted_year_resumes_just_the_missing_page(tmp_path, archive):
    page = API.format(year=2022, kind="projects")
    archive.failures[page] = FetchError("offline")

    def run():
        with closing(ResponseCache(tmp_path / "http-cache.sqlite")) as cache:
            client = Client(cache, transport=archive, retries=0)
            with closing(Trackr(tmp_path, client=client, now="2026-12-30")) as trackr:
                return service.update(trackr, programme=False)["archive"]

    first = run()
    assert first["years_failed"] == [2022] and first["coverage"] == "partial"
    assert first["projects"] == 20
    archive.failures.clear()
    assert run()["projects"] == 22
    assert len(archive.calls) == 23 and Counter(archive.calls)[page] == 2


def test_bootstrap_runs_only_once_and_programme_failure_does_not_block(trackr, archive):
    with pytest.raises(service.NoArchiveError):
        service.cards_of(trackr)
    with pytest.raises(service.NoArchiveError):
        service.ensure_archive(trackr, allow_auto_update=False)
    assert not archive.calls
    trackr.say = Mock()
    service.ensure_archive(trackr)
    assert trackr.has_archive and trackr.say.called
    calls = list(archive.calls)
    service.ensure_archive(trackr)
    assert len(service.cards_of(trackr)) == 3 and archive.calls == calls


def test_opt_in_search_bootstraps(trackr):
    trackr.auto_update = True
    assert service.organisations(trackr, "ice")["total"] == 1
    assert trackr.twin().auto_update


def test_total_failure_is_actionable_and_does_not_recurse(trackr, archive):
    trackr.auto_update = True
    for year in modern_years():
        archive.failures[API.format(year=year, kind="organizations")] = TLSVerificationError("SSL_CERT_FILE")
    with pytest.raises(FetchError, match="SSL_CERT_FILE"):
        service.cards_of(trackr)
    assert not trackr.has_archive and len(archive.calls) == len(modern_years())


def test_modern_forecast_uses_archive_and_explains_coverage(trackr):
    service.update(trackr, programme=False)
    run = service.forecast_run(trackr)
    assert run["coverage"] == "modern" and run["model"] == service.DEFAULT_MODEL
    assert run["target_year"] == 2027 and len(run["chances"]) == 3
    assert run["retention"] and "2009" in run["coverage_note"] and "2015" in run["coverage_note"]
    assert run == service.forecast_run(trackr)
    assert run["coverage_note"] in service.forecast(trackr)["note"]

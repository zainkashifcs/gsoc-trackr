#!/usr/bin/env python3
"""Independent reference script for newcomer pull request measurements.

Finds each author's earliest pull request (by number) in a repository using the
GitHub REST API, keeps those created in the target UTC window, separates bots
and organisation members, and classifies outcomes and maintainer answers.

Requires Python 3.11+ and uses the standard library only.
Sends GET requests exclusively to https://api.github.com.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import re
import sys
import time
from typing import Any, Callable, Iterator, Protocol
import urllib.error
import urllib.parse
import urllib.request


API_HOST = "api.github.com"
API_BASE = f"https://{API_HOST}"

DEFAULT_REPOS: tuple[str, ...] = (
    "root-project/root",
    "lfortran/lfortran",
    "TheHPXProject/hpx",
    "vgvassilev/clad",
    "AIDASoft/podio",
    "p4lang/behavioral-model",
)

WINDOW_START = datetime(2026, 6, 1, 0, 0, 0, tzinfo=timezone.utc)
WINDOW_END = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)

MAINTAINER_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
LINK_NEXT_RE = re.compile(r'<([^>]+)>\s*;\s*[^,]*\brel="next"')
CONTROL_OR_SPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]")


class ApiSafetyError(ValueError):
    """Raised when a request violates the GET-only https://api.github.com rule."""


class ApiRequestError(RuntimeError):
    """Raised when an HTTP request fails unexpectedly."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes

    def header(self, name: str, default: str = "") -> str:
        target = name.lower()
        for key, value in self.headers.items():
            if key.lower() == target:
                return value
        return default


class HttpTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        timeout: float,
    ) -> HttpResponse: ...


def validate_github_api_request(method: str, url: str) -> str:
    """Validate that a request is a GET strictly to https://api.github.com."""
    if not isinstance(method, str) or method.upper() != "GET":
        raise ApiSafetyError(f"Refusing non-GET HTTP method: {method!r}")
    if not isinstance(url, str) or not url:
        raise ApiSafetyError("Refusing empty URL")
    if CONTROL_OR_SPACE_RE.search(url):
        raise ApiSafetyError("Refusing URL containing whitespace or control characters")

    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise ApiSafetyError(f"Refusing non-HTTPS URL scheme: {parsed.scheme!r}")
    if (parsed.hostname or "").lower() != API_HOST:
        raise ApiSafetyError(f"Refusing non-{API_HOST} host: {parsed.hostname!r}")
    if parsed.port not in (None, 443):
        raise ApiSafetyError(f"Refusing non-standard HTTPS port: {parsed.port!r}")
    if parsed.username is not None or parsed.password is not None:
        raise ApiSafetyError("Refusing URL containing embedded credentials")
    if parsed.fragment:
        raise ApiSafetyError("Refusing URL containing a fragment")
    return url


def parse_next_link(link_header: str) -> str | None:
    """Extract and validate the rel='next' URL from a GitHub Link header."""
    if not link_header:
        return None
    match = LINK_NEXT_RE.search(link_header)
    if not match:
        return None
    next_url = match.group(1)
    validate_github_api_request("GET", next_url)
    return next_url


class _StrictGitHubRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that refuses any redirect away from GET https://api.github.com."""

    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_307

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validate_github_api_request("GET", resolved)
        redirected = super().redirect_request(req, fp, code, msg, headers, resolved)
        if redirected is not None:
            validate_github_api_request(redirected.get_method(), redirected.full_url)
        return redirected


class UrllibTransport:
    """Standard-library HTTP transport restricted to GET https://api.github.com."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_StrictGitHubRedirectHandler())

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        timeout: float,
    ) -> HttpResponse:
        validate_github_api_request(method, url)
        req = urllib.request.Request(url=url, headers=headers, method="GET")
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                body = resp.read()
                resp_headers = {k: v for k, v in resp.headers.items()}
                return HttpResponse(status=int(resp.status), headers=resp_headers, body=body)
        except urllib.error.HTTPError as exc:
            body = exc.read() if exc.fp is not None else b""
            resp_headers = {k: v for k, v in exc.headers.items()} if exc.headers else {}
            return HttpResponse(status=int(exc.code), headers=resp_headers, body=body)


class GitHubApiClient:
    """GET-only GitHub REST API client with Search and Core rate-limit handling."""

    def __init__(
        self,
        transport: HttpTransport,
        token: str | None = None,
        *,
        time_fn: Callable[[], float] = time.time,
        sleep_fn: Callable[[float], None] = time.sleep,
        timeout: float = 30.0,
        max_rate_limit_retries: int = 5,
        max_transient_retries: int = 4,
    ) -> None:
        self._transport = transport
        self._token = token.strip() if token else ""
        self._is_authenticated = bool(self._token)
        self._time = time_fn
        self._sleep = sleep_fn
        self._timeout = timeout
        self._max_rate_limit_retries = max_rate_limit_retries
        self._max_transient_retries = max_transient_retries

        # Search API allows 30 req/min authenticated, 10 req/min unauthenticated.
        self._search_window_limit = 29 if self._is_authenticated else 9
        self._search_min_interval = 2.05 if self._is_authenticated else 6.1
        self._search_timestamps: list[float] = []
        self._search_reset_until: float = 0.0
        self._core_reset_until: float = 0.0

    def _build_headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "gsoc-trackr-reference-newcomers",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _build_url(self, path_or_url: str, params: dict[str, Any] | None = None) -> str:
        if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
            url = path_or_url
        else:
            if not path_or_url.startswith("/"):
                path_or_url = "/" + path_or_url
            url = API_BASE + path_or_url
        if params:
            encoded = urllib.parse.urlencode(params, doseq=True)
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{encoded}"
        return validate_github_api_request("GET", url)

    @staticmethod
    def _is_search_url(url: str) -> bool:
        path = urllib.parse.urlsplit(url).path
        return path.startswith("/search/")

    def _pace_before_request(self, is_search: bool) -> None:
        now = self._time()
        if is_search:
            if self._search_reset_until > now:
                self._sleep(self._search_reset_until - now)
                now = self._time()

            # Prune timestamps older than 60s.
            cutoff = now - 60.0
            self._search_timestamps = [t for t in self._search_timestamps if t > cutoff]

            if len(self._search_timestamps) >= self._search_window_limit:
                oldest = self._search_timestamps[0]
                wait = (oldest + 60.5) - now
                if wait > 0:
                    self._sleep(wait)
                    now = self._time()
                    cutoff = now - 60.0
                    self._search_timestamps = [t for t in self._search_timestamps if t > cutoff]

            if self._search_timestamps:
                elapsed = now - self._search_timestamps[-1]
                if elapsed < self._search_min_interval:
                    self._sleep(self._search_min_interval - elapsed)
                    now = self._time()

            self._search_timestamps.append(now)
        else:
            if self._core_reset_until > now:
                self._sleep(self._core_reset_until - now)

    def _update_rate_limit_state(self, is_search: bool, resp: HttpResponse) -> None:
        remaining = resp.header("X-RateLimit-Remaining")
        reset = resp.header("X-RateLimit-Reset")
        if remaining == "0" and reset.isdigit():
            reset_until = float(int(reset) + 1)
            if is_search:
                self._search_reset_until = max(self._search_reset_until, reset_until)
            else:
                self._core_reset_until = max(self._core_reset_until, reset_until)

    @staticmethod
    def _is_rate_limit_response(resp: HttpResponse) -> bool:
        if resp.status == 429:
            return True
        if resp.status != 403:
            return False
        if resp.header("Retry-After"):
            return True
        if resp.header("X-RateLimit-Remaining") == "0":
            return True
        lower_body = resp.body[:2048].decode("utf-8", errors="ignore").lower()
        return "rate limit" in lower_body or "abuse detection" in lower_body

    def _rate_limit_wait_seconds(self, resp: HttpResponse, attempt: int) -> float:
        retry_after = resp.header("Retry-After").strip()
        if retry_after.isdigit():
            return float(int(retry_after) + 1)
        reset = resp.header("X-RateLimit-Reset").strip()
        if reset.isdigit() and resp.header("X-RateLimit-Remaining") == "0":
            delta = float(int(reset)) - self._time()
            return max(1.0, delta + 1.0)
        return float(min(120, 15 * (2**attempt)))

    def get_json(
        self,
        path_or_url: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[int, Any, dict[str, str]]:
        """Send a GET request and return (status, parsed_json_or_none, headers)."""
        url = self._build_url(path_or_url, params)
        is_search = self._is_search_url(url)
        headers = self._build_headers()

        rate_attempts = 0
        transient_attempts = 0

        while True:
            self._pace_before_request(is_search)
            try:
                resp = self._transport.request("GET", url, headers, self._timeout)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if transient_attempts < self._max_transient_retries:
                    delay = float(2**transient_attempts)
                    transient_attempts += 1
                    self._sleep(delay)
                    continue
                raise ApiRequestError(f"Network error during GET request: {type(exc).__name__}") from None

            self._update_rate_limit_state(is_search, resp)

            if self._is_rate_limit_response(resp):
                if rate_attempts < self._max_rate_limit_retries:
                    wait = self._rate_limit_wait_seconds(resp, rate_attempts)
                    rate_attempts += 1
                    self._sleep(wait)
                    continue
                return resp.status, _try_parse_json(resp.body), resp.headers

            if resp.status in (500, 502, 503, 504):
                if transient_attempts < self._max_transient_retries:
                    delay = float(2**transient_attempts)
                    transient_attempts += 1
                    self._sleep(delay)
                    continue
                return resp.status, _try_parse_json(resp.body), resp.headers

            return resp.status, _try_parse_json(resp.body), resp.headers

    def iter_paginated(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> Iterator[list[dict[str, Any]]]:
        """Yield each page (as a JSON list) following GitHub Link rel='next' headers."""
        next_url: str | None = self._build_url(path, params)
        seen_urls: set[str] = set()

        while next_url is not None:
            if next_url in seen_urls:
                raise ApiRequestError("Detected pagination cycle")
            seen_urls.add(next_url)

            status, data, headers = self.get_json(next_url)
            if status != 200:
                raise ApiRequestError(
                    f"Unexpected HTTP {status} during paginated GET",
                    status=status,
                )
            if not isinstance(data, list):
                raise ApiRequestError("Expected JSON list from paginated endpoint", status=status)
            if not data:
                break
            yield data

            link_header = ""
            for k, v in headers.items():
                if k.lower() == "link":
                    link_header = v
                    break
            next_url = parse_next_link(link_header)


def _try_parse_json(body: bytes) -> Any:
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def parse_utc_timestamp(ts: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp string into an aware UTC datetime."""
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_utc_timestamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def in_window(
    created_at: datetime,
    window_start: datetime = WINDOW_START,
    window_end: datetime = WINDOW_END,
) -> bool:
    return window_start <= created_at < window_end


def is_deleted_or_ghost_user(user: Any) -> bool:
    if not isinstance(user, dict):
        return True
    login = user.get("login")
    if not isinstance(login, str) or not login.strip():
        return True
    return login.strip().lower() == "ghost"


def is_mannequin_user(user: Any) -> bool:
    if not isinstance(user, dict):
        return False
    return str(user.get("type", "")).lower() == "mannequin"


# Automation accounts that GitHub lists as ordinary users. Read from the shared list with
# --service-accounts, so that both measurements use the same stated rule.
SERVICE_LOGINS: set[str] = set()
SERVICE_SUFFIXES: tuple[str, ...] = ("[bot]",)


def read_service_accounts(path: str) -> None:
    global SERVICE_SUFFIXES
    with open(path, encoding="utf-8") as handle:
        listed = json.load(handle)
    SERVICE_LOGINS.update(login.lower() for login in listed["logins"])
    SERVICE_SUFFIXES = tuple(listed["suffixes"])


def is_bot_user(user: Any) -> bool:
    if not isinstance(user, dict):
        return False
    if str(user.get("type", "")).lower() == "bot":
        return True
    login = user.get("login")
    if isinstance(login, str):
        return login.lower().endswith(SERVICE_SUFFIXES) or login.lower() in SERVICE_LOGINS
    return False


def same_user(a: Any, b: Any) -> bool:
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    a_id = a.get("id")
    b_id = b.get("id")
    if a_id is not None and b_id is not None:
        return a_id == b_id
    a_login = a.get("login")
    b_login = b.get("login")
    if isinstance(a_login, str) and isinstance(b_login, str) and a_login and b_login:
        return a_login.lower() == b_login.lower()
    return False


def is_other_human(actor: Any, pr_author: Any) -> bool:
    """Return True if actor is a real, non-bot user different from pr_author."""
    if not isinstance(actor, dict):
        return False
    if is_deleted_or_ghost_user(actor) or is_mannequin_user(actor) or is_bot_user(actor):
        return False
    if same_user(actor, pr_author):
        return False
    return True


def is_maintainer_association(association: Any) -> bool:
    if not isinstance(association, str):
        return False
    return association.upper() in MAINTAINER_ASSOCIATIONS


def author_group_key(user: dict[str, Any]) -> tuple[str, Any]:
    user_id = user.get("id")
    if user_id is not None:
        return ("id", int(user_id))
    return ("login", str(user["login"]).lower())


def search_author_qualifier(login: str, is_bot: bool) -> str:
    """Build the GitHub search author: value, translating [bot] logins to app/<slug>."""
    if is_bot and login.lower().endswith("[bot]"):
        slug = login[:-5]
        return f"app/{slug}"
    return login


def _validate_repo_slug(repo: str) -> tuple[str, str]:
    if not REPO_NAME_RE.match(repo):
        raise ValueError(f"Invalid repository format (expected owner/name): {repo!r}")
    owner, name = repo.split("/", 1)
    return owner, name


def _fetch_org_public_members(
    client: GitHubApiClient,
    org_login: str,
) -> tuple[set[int], set[str]]:
    """Fetch public member IDs and lowercase logins for an organisation."""
    member_ids: set[int] = set()
    member_logins: set[str] = set()
    try:
        for page in client.iter_paginated(
            f"/orgs/{urllib.parse.quote(org_login, safe='')}/public_members",
            params={"per_page": 100},
        ):
            for member in page:
                if not isinstance(member, dict):
                    continue
                if member.get("id") is not None:
                    member_ids.add(int(member["id"]))
                login = member.get("login")
                if isinstance(login, str) and login:
                    member_logins.add(login.lower())
    except ApiRequestError:
        # Degrade gracefully to author_association checks if org listing is unavailable.
        return set(), set()
    return member_ids, member_logins


def _list_window_pulls(
    client: GitHubApiClient,
    owner: str,
    name: str,
    window_start: datetime = WINDOW_START,
    window_end: datetime = WINDOW_END,
) -> list[dict[str, Any]]:
    """List all pull requests created within [window_start, window_end)."""
    collected: dict[int, dict[str, Any]] = {}
    owner_q = urllib.parse.quote(owner, safe="")
    name_q = urllib.parse.quote(name, safe="")

    for page in client.iter_paginated(
        f"/repos/{owner_q}/{name_q}/pulls",
        params={
            "state": "all",
            "sort": "created",
            "direction": "desc",
            "per_page": 100,
        },
    ):
        saw_before_window = False
        for pr in page:
            if not isinstance(pr, dict) or "number" not in pr or "created_at" not in pr:
                continue
            created_at = parse_utc_timestamp(str(pr["created_at"]))
            if created_at < window_start:
                saw_before_window = True
                continue
            if created_at >= window_end:
                continue
            pr_num = int(pr["number"])
            if pr_num not in collected:
                collected[pr_num] = pr
        if saw_before_window:
            break

    return [collected[num] for num in sorted(collected)]


@dataclass(frozen=True)
class EarliestPrCheck:
    status: str  # "newcomer" | "not_newcomer" | "could_not_check"
    reason: str | None = None


def _extract_matching_pr_numbers(
    raw_items: list[dict[str, Any]],
    expected_user_id: int | None,
) -> list[int]:
    """Extract PR numbers from search items belonging to expected_user_id (if available)."""
    nums: list[int] = []
    for item in raw_items:
        if not isinstance(item, dict) or item.get("number") is None:
            continue
        item_user = item.get("user")
        if (
            expected_user_id is not None
            and isinstance(item_user, dict)
            and item_user.get("id") is not None
            and int(item_user["id"]) != expected_user_id
        ):
            continue
        nums.append(int(item["number"]))
    return nums


def _run_earliest_pr_search(
    client: GitHubApiClient,
    canonical_repo: str,
    qualifier: str,
    window_pr_number: int,
    expected_user_id: int | None,
    max_incomplete_retries: int = 2,
) -> tuple[int, list[dict[str, Any]], bool]:
    """Query Search API for an author's earliest PRs in canonical_repo."""
    query = f"repo:{canonical_repo} is:pr author:{qualifier}"
    for attempt in range(max_incomplete_retries + 1):
        status, data, _ = client.get_json(
            "/search/issues",
            params={
                "q": query,
                "sort": "created",
                "order": "asc",
                "per_page": 30,
            },
        )
        if status != 200 or not isinstance(data, dict):
            return status, [], False

        items = data.get("items")
        if not isinstance(items, list):
            items = []
        incomplete = bool(data.get("incomplete_results", False))

        # Even if incomplete, finding any PR earlier than window_pr_number is decisive.
        matched_numbers = _extract_matching_pr_numbers(items, expected_user_id)
        if any(num < window_pr_number for num in matched_numbers):
            return 200, items, incomplete

        if not incomplete or attempt >= max_incomplete_retries:
            return 200, items, incomplete

    return 200, [], True  # pragma: no cover


def _check_earliest_pr_via_search(
    client: GitHubApiClient,
    canonical_repo: str,
    author: dict[str, Any],
    window_pr_number: int,
    is_bot: bool,
) -> EarliestPrCheck:
    """Verify via Search API whether window_pr_number is author's earliest PR in repo."""
    login = str(author["login"])
    user_id = int(author["id"]) if author.get("id") is not None else None
    qualifier = search_author_qualifier(login, is_bot=is_bot)

    status, items, incomplete = _run_earliest_pr_search(
        client, canonical_repo, qualifier, window_pr_number, user_id
    )
    numbers = _extract_matching_pr_numbers(items, user_id)

    # Immediate decisive check: an earlier PR exists for this exact user.
    if any(num < window_pr_number for num in numbers):
        return EarliestPrCheck(status="not_newcomer")

    # If search failed with 422 or did not even return the known window PR,
    # check GET /user/{id} for a rename or deletion (for non-bots with numeric id).
    needs_rename_check = (status == 422) or (
        status == 200 and not incomplete and window_pr_number not in numbers
    )
    if needs_rename_check and not is_bot and user_id is not None:
        user_status, user_data, _ = client.get_json(f"/user/{user_id}")
        if user_status == 404:
            return EarliestPrCheck(
                status="could_not_check",
                reason="author_account_deleted",
            )
        if user_status == 200 and isinstance(user_data, dict):
            current_login = user_data.get("login")
            if isinstance(current_login, str) and current_login and current_login.lower() != login.lower():
                new_qualifier = search_author_qualifier(current_login, is_bot=False)
                status, items, incomplete = _run_earliest_pr_search(
                    client, canonical_repo, new_qualifier, window_pr_number, user_id
                )
                numbers = _extract_matching_pr_numbers(items, user_id)
                if any(num < window_pr_number for num in numbers):
                    return EarliestPrCheck(status="not_newcomer")

    if status != 200:
        if is_bot:
            return EarliestPrCheck(status="could_not_check", reason="bot_search_unverified")
        if status == 422:
            return EarliestPrCheck(
                status="could_not_check",
                reason="search_unsearchable_author",
            )
        return EarliestPrCheck(
            status="could_not_check",
            reason=f"search_http_error_{status}",
        )

    if incomplete:
        return EarliestPrCheck(
            status="could_not_check",
            reason="bot_search_unverified" if is_bot else "search_incomplete_results",
        )

    if window_pr_number not in numbers:
        return EarliestPrCheck(
            status="could_not_check",
            reason="bot_search_unverified" if is_bot else "search_missing_window_pr",
        )

    # No number < window_pr_number, complete results, and window_pr_number is present.
    return EarliestPrCheck(status="newcomer")


def _was_answered_by_maintainer(
    client: GitHubApiClient,
    owner: str,
    name: str,
    pr_number: int,
    pr_detail: dict[str, Any],
    pr_author: dict[str, Any],
    is_merged: bool,
) -> bool:
    """Return True if another non-bot user merged, closed, or reviewed/commented as maintainer."""
    # 1. Merged by another human (merging requires write/maintain/admin permission).
    if is_merged and is_other_human(pr_detail.get("merged_by"), pr_author):
        return True

    owner_q = urllib.parse.quote(owner, safe="")
    name_q = urllib.parse.quote(name, safe="")

    # 2. Submitted pull request reviews by OWNER / MEMBER / COLLABORATOR.
    for page in client.iter_paginated(
        f"/repos/{owner_q}/{name_q}/pulls/{pr_number}/reviews",
        params={"per_page": 100},
    ):
        for review in page:
            if not isinstance(review, dict):
                continue
            if str(review.get("state", "")).upper() == "PENDING":
                continue
            if is_other_human(review.get("user"), pr_author) and is_maintainer_association(
                review.get("author_association")
            ):
                return True

    # 3. Issue comments on the pull request conversation by OWNER / MEMBER / COLLABORATOR.
    if pr_detail.get("comments") != 0:
        for page in client.iter_paginated(
            f"/repos/{owner_q}/{name_q}/issues/{pr_number}/comments",
            params={"per_page": 100},
        ):
            for comment in page:
                if not isinstance(comment, dict):
                    continue
                if is_other_human(comment.get("user"), pr_author) and is_maintainer_association(
                    comment.get("author_association")
                ):
                    return True

    # 4. Inline pull request review comments by OWNER / MEMBER / COLLABORATOR.
    if pr_detail.get("review_comments") != 0:
        for page in client.iter_paginated(
            f"/repos/{owner_q}/{name_q}/pulls/{pr_number}/comments",
            params={"per_page": 100},
        ):
            for rc in page:
                if not isinstance(rc, dict):
                    continue
                if is_other_human(rc.get("user"), pr_author) and is_maintainer_association(
                    rc.get("author_association")
                ):
                    return True

    # 5. Historical merge/close events by another human (closing another user's PR requires triage+).
    for page in client.iter_paginated(
        f"/repos/{owner_q}/{name_q}/issues/{pr_number}/events",
        params={"per_page": 100},
    ):
        for event in page:
            if not isinstance(event, dict):
                continue
            if event.get("event") in ("merged", "closed") and is_other_human(event.get("actor"), pr_author):
                return True

    return False


def analyze_repository(
    client: GitHubApiClient,
    repo: str,
    *,
    window_start: datetime = WINDOW_START,
    window_end: datetime = WINDOW_END,
    now_fn: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Measure newcomer pull requests and outcomes for a single owner/name repository."""
    owner, name = _validate_repo_slug(repo)
    owner_q = urllib.parse.quote(owner, safe="")
    name_q = urllib.parse.quote(name, safe="")

    now_dt = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    read_at = format_utc_timestamp(now_dt)

    # Fetch repository metadata to resolve canonical name and organisation ownership.
    repo_status, repo_meta, _ = client.get_json(f"/repos/{owner_q}/{name_q}")
    if repo_status != 200 or not isinstance(repo_meta, dict):
        raise ApiRequestError(
            f"Failed to fetch repository metadata for {repo}: HTTP {repo_status}",
            status=repo_status,
        )

    canonical_repo = str(repo_meta.get("full_name") or repo)
    repo_owner = repo_meta.get("owner") if isinstance(repo_meta.get("owner"), dict) else {}
    is_org_owned = str(repo_owner.get("type", "")).lower() == "organization"
    org_login = str(repo_owner.get("login") or owner)

    org_member_ids: set[int] = set()
    org_member_logins: set[str] = set()
    if is_org_owned:
        org_member_ids, org_member_logins = _fetch_org_public_members(client, org_login)

    window_prs = _list_window_pulls(client, owner, name, window_start=window_start, window_end=window_end)

    could_not_check: list[dict[str, Any]] = []
    author_groups: dict[tuple[str, Any], list[dict[str, Any]]] = {}

    for pr in window_prs:
        pr_num = int(pr["number"])
        user = pr.get("user")
        if is_deleted_or_ghost_user(user):
            could_not_check.append({"number": pr_num, "reason": "deleted_account_author"})
            continue
        if is_mannequin_user(user):
            could_not_check.append({"number": pr_num, "reason": "mannequin_author"})
            continue
        key = author_group_key(user)
        author_groups.setdefault(key, []).append(pr)

    # Pick each author's earliest PR in the window (by number) and sort deterministically.
    candidates: list[dict[str, Any]] = [
        min(prs, key=lambda item: int(item["number"])) for prs in author_groups.values()
    ]
    candidates.sort(key=lambda item: int(item["number"]))

    newcomer_numbers: list[int] = []
    bot_numbers: list[int] = []
    member_numbers: list[int] = []
    merged_numbers: list[int] = []
    answered_numbers: list[int] = []
    closed_unmerged_count = 0
    still_open_count = 0

    for pr in candidates:
        pr_num = int(pr["number"])
        author = pr["user"]
        bot = is_bot_user(author)

        check = _check_earliest_pr_via_search(
            client=client,
            canonical_repo=canonical_repo,
            author=author,
            window_pr_number=pr_num,
            is_bot=bot,
        )
        if check.status == "not_newcomer":
            continue
        if check.status == "could_not_check":
            could_not_check.append({"number": pr_num, "reason": check.reason or "could_not_check"})
            continue

        if bot:
            bot_numbers.append(pr_num)
            continue

        # Fetch full pull request details to determine outcome, merged_by, and association.
        detail_status, pr_detail, _ = client.get_json(f"/repos/{owner_q}/{name_q}/pulls/{pr_num}")
        if detail_status != 200 or not isinstance(pr_detail, dict):
            could_not_check.append({"number": pr_num, "reason": f"pr_detail_http_error_{detail_status}"})
            continue

        is_merged = bool(pr_detail.get("merged")) or (pr_detail.get("merged_at") is not None)
        state = str(pr_detail.get("state", "")).lower()
        if not is_merged and state not in ("closed", "open"):
            could_not_check.append({"number": pr_num, "reason": "unknown_pr_state"})
            continue

        pr_author = pr_detail.get("user") if isinstance(pr_detail.get("user"), dict) else author

        try:
            answered = _was_answered_by_maintainer(
                client=client,
                owner=owner,
                name=name,
                pr_number=pr_num,
                pr_detail=pr_detail,
                pr_author=pr_author,
                is_merged=is_merged,
            )
        except ApiRequestError as exc:
            suffix = f"_{exc.status}" if exc.status is not None else ""
            could_not_check.append({"number": pr_num, "reason": f"interaction_fetch_error{suffix}"})
            continue

        newcomer_numbers.append(pr_num)
        if is_merged:
            merged_numbers.append(pr_num)
        elif state == "closed":
            closed_unmerged_count += 1
        else:
            still_open_count += 1

        if answered:
            answered_numbers.append(pr_num)

        # Organisation membership check (kept in newcomer group, also listed in members).
        assoc = str(pr_detail.get("author_association") or pr.get("author_association") or "").upper()
        author_id = pr_author.get("id")
        author_login = str(pr_author.get("login") or "").lower()
        is_org_member = assoc == "MEMBER" or (
            is_org_owned
            and (
                (author_id is not None and int(author_id) in org_member_ids)
                or (author_login in org_member_logins)
            )
        )
        if is_org_member:
            member_numbers.append(pr_num)

    newcomer_numbers.sort()
    bot_numbers.sort()
    member_numbers.sort()
    merged_numbers.sort()
    answered_numbers.sort()
    could_not_check.sort(key=lambda entry: (int(entry["number"]), str(entry["reason"])))

    result: dict[str, Any] = {
        "numbers": newcomer_numbers,
        "size": len(newcomer_numbers),
        "merged": len(merged_numbers),
        "closed_unmerged": closed_unmerged_count,
        "still_open": still_open_count,
        "answered_by_maintainer": len(answered_numbers),
        "bots": bot_numbers,
        "members": member_numbers,
        "could_not_check": could_not_check,
        "answered_numbers": answered_numbers,
        "merged_numbers": merged_numbers,
        "read_at": read_at,
    }

    assert result["size"] == len(result["numbers"])
    assert result["merged"] + result["closed_unmerged"] + result["still_open"] == result["size"]
    assert result["merged"] == len(result["merged_numbers"])
    assert result["answered_by_maintainer"] == len(result["answered_numbers"])
    return result


# ---------------------------------------------------------------------------
# Self-test suite (invented API responses only; zero network or token access)
# ---------------------------------------------------------------------------


class _FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += max(0.0, seconds)


class _FakeTransport:
    def __init__(self, handler: Callable[[str, str, dict[str, str]], HttpResponse]) -> None:
        self._handler = handler
        self.calls: list[tuple[str, str]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        timeout: float,
    ) -> HttpResponse:
        validate_github_api_request(method, url)
        self.calls.append((method, url))
        return self._handler(method, url, headers)


def _json_response(
    payload: Any,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> HttpResponse:
    body = json.dumps(payload).encode("utf-8")
    return HttpResponse(status=status, headers=headers or {}, body=body)


def _test_url_and_redirect_safety() -> None:
    # Valid URLs pass.
    assert (
        validate_github_api_request("GET", "https://api.github.com/repos/a/b/pulls")
        == "https://api.github.com/repos/a/b/pulls"
    )
    assert (
        validate_github_api_request("GET", "https://api.github.com:443/search/issues?q=test")
        == "https://api.github.com:443/search/issues?q=test"
    )

    bad_cases: list[tuple[str, str]] = [
        ("POST", "https://api.github.com/repos/a/b/pulls"),
        ("DELETE", "https://api.github.com/repos/a/b/pulls"),
        ("HEAD", "https://api.github.com/repos/a/b/pulls"),
        ("GET", "http://api.github.com/repos/a/b/pulls"),
        ("GET", "https://github.com/a/b"),
        ("GET", "https://api.github.com.evil.example/repos/a/b"),
        ("GET", "https://user:pass@api.github.com/repos/a/b"),
        ("GET", "https://api.github.com:8443/repos/a/b"),
        ("GET", "https://api.github.com/repos/a/b#frag"),
        ("GET", "https://api.github.com/repos/a/b\r\nInjected: 1"),
        ("GET", ""),
    ]
    for method, url in bad_cases:
        try:
            validate_github_api_request(method, url)
        except ApiSafetyError:
            pass
        else:
            raise AssertionError(f"Expected ApiSafetyError for ({method!r}, {url!r})")

    # Redirect handler must refuse off-host or downgrade redirects.
    handler = _StrictGitHubRedirectHandler()
    orig_req = urllib.request.Request("https://api.github.com/repos/a/b", method="GET")
    for bad_target in (
        "https://evil.example/steal",
        "http://api.github.com/repos/a/b",
        "https://github.com/a/b",
    ):
        try:
            handler.redirect_request(orig_req, None, 302, "Found", {}, bad_target)
        except ApiSafetyError:
            pass
        else:
            raise AssertionError(f"Redirect handler failed to block {bad_target!r}")

    ok_redir = handler.redirect_request(
        orig_req, None, 301, "Moved", {}, "https://api.github.com/repositories/123"
    )
    assert ok_redir is not None and ok_redir.full_url == "https://api.github.com/repositories/123"

    # Link header parser must refuse off-host rel="next".
    try:
        parse_next_link('<https://evil.example/next>; rel="next"')
    except ApiSafetyError:
        pass
    else:
        raise AssertionError("parse_next_link failed to reject off-host URL")

    assert (
        parse_next_link('<https://api.github.com/repos/a/b/pulls?page=2>; rel="next"')
        == "https://api.github.com/repos/a/b/pulls?page=2"
    )


def _test_rate_limiting_and_retries() -> None:
    clock = _FakeClock()
    attempts = {"search": 0, "flaky": 0}

    def handler(method: str, url: str, headers: dict[str, str]) -> HttpResponse:
        parsed = urllib.parse.urlsplit(url)
        if parsed.path == "/search/issues":
            attempts["search"] += 1
            if attempts["search"] == 1:
                return _json_response(
                    {"message": "secondary rate limit"},
                    status=403,
                    headers={"Retry-After": "4"},
                )
            if attempts["search"] == 2:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 10}]},
                    status=200,
                    headers={
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(int(clock.now) + 12),
                    },
                )
            return _json_response(
                {"total_count": 1, "incomplete_results": False, "items": [{"number": 11}]},
                status=200,
                headers={"X-RateLimit-Remaining": "29"},
            )
        if parsed.path == "/repos/org/flaky":
            attempts["flaky"] += 1
            if attempts["flaky"] == 1:
                return _json_response({"message": "service unavailable"}, status=503)
            if attempts["flaky"] == 2:
                return _json_response(
                    {"message": "too many requests"},
                    status=429,
                    headers={"Retry-After": "3"},
                )
            return _json_response({"full_name": "org/flaky"}, status=200)
        return _json_response({}, status=404)

    transport = _FakeTransport(handler)
    client = GitHubApiClient(
        transport,
        token="invented-test-value",
        time_fn=clock.time,
        sleep_fn=clock.sleep,
    )

    st1, data1, _ = client.get_json("/search/issues", params={"q": "repo:org/r is:pr author:u1"})
    assert st1 == 200 and data1["items"][0]["number"] == 10
    # First search hit 403 Retry-After: 4 -> slept 5s (4 + 1).
    assert any(s >= 5.0 for s in clock.sleeps), f"Expected Retry-After sleep, got {clock.sleeps}"

    # Next search must wait until X-RateLimit-Reset (+1s) before sending.
    before_sleeps = len(clock.sleeps)
    st2, data2, _ = client.get_json("/search/issues", params={"q": "repo:org/r is:pr author:u2"})
    assert st2 == 200 and data2["items"][0]["number"] == 11
    assert any(s >= 12.0 for s in clock.sleeps[before_sleeps:]), (
        f"Expected reset sleep, got {clock.sleeps[before_sleeps:]}"
    )

    # Another immediate search must be paced by >= 2.05s.
    before_sleeps = len(clock.sleeps)
    st3, _, _ = client.get_json("/search/issues", params={"q": "repo:org/r is:pr author:u3"})
    assert st3 == 200
    assert any(s >= 2.0 for s in clock.sleeps[before_sleeps:]), (
        f"Expected search pacing sleep, got {clock.sleeps[before_sleeps:]}"
    )

    # Core endpoint retries 503 and 429 and succeeds on 3rd attempt.
    st4, data4, _ = client.get_json("/repos/org/flaky")
    assert st4 == 200 and data4["full_name"] == "org/flaky"
    assert attempts["flaky"] == 3


def _test_full_org_and_personal_repo_analysis() -> None:
    # Invented users (we will also verify NONE of these logins appear in output JSON).
    u_alice = {"id": 101, "login": "alice_dev", "type": "User"}  # newcomer, merged by maintainer
    u_bob_veteran = {"id": 102, "login": "bob_veteran", "type": "User"}  # had earlier PR #50
    u_carol_member = {"id": 103, "login": "carol_org", "type": "User"}  # org member via assoc, self-merged!
    u_dan_pubmem = {
        "id": 104,
        "login": "dan_pubmem",
        "type": "User",
    }  # org member via public_members, answered by review comment
    u_eve_open = {
        "id": 105,
        "login": "eve_unanswered",
        "type": "User",
    }  # open, only non-maintainer + bot + pending review
    u_frank_closed = {"id": 106, "login": "frank_selfclose", "type": "User"}  # closed by self
    u_grace_closed = {"id": 107, "login": "grace_mclose", "type": "User"}  # closed by maintainer
    u_heidi_botmerge = {
        "id": 108,
        "login": "heidi_botmerge",
        "type": "User",
    }  # merged by bot, no human review
    u_ivan_reopen = {
        "id": 109,
        "login": "ivan_reopened",
        "type": "User",
    }  # closed by maintainer then reopened -> still_open & answered
    u_judy_review = {
        "id": 110,
        "login": "judy_reviewed",
        "type": "User",
    }  # open, CHANGES_REQUESTED by COLLABORATOR
    u_kevin_comment = {"id": 111, "login": "kevin_commented", "type": "User"}  # open, issue comment by OWNER
    u_old_bot = {
        "id": 201,
        "login": "oldhelper[bot]",
        "type": "Bot",
    }  # bot with earlier PR #10 -> neither numbers nor bots
    u_new_bot = {"id": 202, "login": "freshci[bot]", "type": "Bot"}  # newcomer bot -> bots, not numbers
    u_bad_bot = {"id": 203, "login": "mystery[bot]", "type": "Bot"}  # bot failing search -> could_not_check
    u_ghost = {"id": 10137, "login": "ghost", "type": "User"}  # deleted/ghost -> could_not_check
    u_mannequin = {"id": 301, "login": "migrated_user", "type": "Mannequin"}  # mannequin -> could_not_check
    u_renamed_vet_old = {
        "id": 401,
        "login": "zoe_before",
        "type": "User",
    }  # renamed to zoe_after; had earlier PR #20
    u_renamed_new_old = {
        "id": 402,
        "login": "yuri_before",
        "type": "User",
    }  # renamed to yuri_after; earliest PR is in window!
    u_deleted_mid = {"id": 403, "login": "vanished_mid", "type": "User"}  # 422 on search, 404 on /user/403
    u_missing_search = {
        "id": 404,
        "login": "unindexed_u",
        "type": "User",
    }  # search returns 0 items, /user/404 unchanged
    u_incomplete = {"id": 405, "login": "slow_search_u", "type": "User"}  # search incomplete_results=True
    u_incomplete_vet = {
        "id": 406,
        "login": "slow_vet_u",
        "type": "User",
    }  # incomplete_results=True BUT earlier PR #9 found!
    u_recycled_login = {
        "id": 407,
        "login": "recycled_name",
        "type": "User",
    }  # renamed to recycled_real; stranger took recycled_name
    u_botmerge_reviewed = {
        "id": 408,
        "login": "liam_botmerge_rev",
        "type": "User",
    }  # merged by bot, but approved by human maintainer
    u_detail_err = {
        "id": 409,
        "login": "maya_detail_404",
        "type": "User",
    }  # PR detail fetch returns 404 -> could_not_check

    # Maintainers & non-maintainers for interaction checks:
    m_owner = {"id": 900, "login": "repo_owner", "type": "User"}
    m_member = {"id": 901, "login": "core_maint", "type": "User"}
    m_collab = {"id": 902, "login": "triage_collab", "type": "User"}
    ext_contrib = {"id": 950, "login": "random_contrib", "type": "User"}
    ci_bot = {"id": 960, "login": "mergify[bot]", "type": "Bot"}

    all_invented_logins = [
        u["login"]
        for u in (
            u_alice,
            u_bob_veteran,
            u_carol_member,
            u_dan_pubmem,
            u_eve_open,
            u_frank_closed,
            u_grace_closed,
            u_heidi_botmerge,
            u_ivan_reopen,
            u_judy_review,
            u_kevin_comment,
            u_old_bot,
            u_new_bot,
            u_bad_bot,
            u_ghost,
            u_mannequin,
            u_renamed_vet_old,
            u_renamed_new_old,
            u_deleted_mid,
            u_missing_search,
            u_incomplete,
            u_incomplete_vet,
            u_recycled_login,
            u_botmerge_reviewed,
            u_detail_err,
            m_owner,
            m_member,
            m_collab,
            ext_contrib,
            ci_bot,
        )
    ] + ["zoe_after", "yuri_after", "recycled_real"]

    # PR list pages sorted by created_at DESC.
    page1 = [
        # Outside window (exact exclusive end -> excluded).
        {
            "number": 999,
            "created_at": "2026-12-20T00:00:00Z",
            "state": "open",
            "user": u_alice,
            "author_association": "CONTRIBUTOR",
        },
        # Inside window (last second of 2026-12-19 -> included); second PR by alice (should deduplicate to earliest #100).
        {
            "number": 250,
            "created_at": "2026-12-19T23:59:59Z",
            "state": "open",
            "user": u_alice,
            "author_association": "CONTRIBUTOR",
        },
        {
            "number": 248,
            "created_at": "2026-12-15T10:00:00Z",
            "state": "open",
            "user": u_detail_err,
            "author_association": "NONE",
        },
        {
            "number": 246,
            "created_at": "2026-12-14T10:00:00Z",
            "state": "closed",
            "user": u_botmerge_reviewed,
            "author_association": "CONTRIBUTOR",
        },
        {
            "number": 244,
            "created_at": "2026-12-12T10:00:00Z",
            "state": "open",
            "user": u_recycled_login,
            "author_association": "NONE",
        },
        {
            "number": 240,
            "created_at": "2026-12-10T10:00:00Z",
            "state": "open",
            "user": u_incomplete_vet,
            "author_association": "NONE",
        },
        {
            "number": 235,
            "created_at": "2026-12-05T10:00:00Z",
            "state": "open",
            "user": u_incomplete,
            "author_association": "NONE",
        },
        {
            "number": 230,
            "created_at": "2026-12-01T10:00:00Z",
            "state": "open",
            "user": u_missing_search,
            "author_association": "NONE",
        },
        {
            "number": 225,
            "created_at": "2026-11-20T10:00:00Z",
            "state": "open",
            "user": u_deleted_mid,
            "author_association": "NONE",
        },
        {
            "number": 220,
            "created_at": "2026-11-15T10:00:00Z",
            "state": "open",
            "user": u_renamed_new_old,
            "author_association": "NONE",
        },
        {
            "number": 215,
            "created_at": "2026-11-10T10:00:00Z",
            "state": "open",
            "user": u_renamed_vet_old,
            "author_association": "NONE",
        },
        {
            "number": 210,
            "created_at": "2026-11-05T10:00:00Z",
            "state": "open",
            "user": u_mannequin,
            "author_association": "MANNEQUIN",
        },
        {
            "number": 205,
            "created_at": "2026-11-01T10:00:00Z",
            "state": "closed",
            "user": u_ghost,
            "author_association": "NONE",
        },
        {
            "number": 204,
            "created_at": "2026-10-25T10:00:00Z",
            "state": "closed",
            "user": None,
            "author_association": "NONE",
        },
    ]
    page2 = [
        # Duplicate of #204 simulating live shift across pages.
        {
            "number": 204,
            "created_at": "2026-10-25T10:00:00Z",
            "state": "closed",
            "user": None,
            "author_association": "NONE",
        },
        {
            "number": 195,
            "created_at": "2026-10-20T10:00:00Z",
            "state": "open",
            "user": u_bad_bot,
            "author_association": "NONE",
        },
        {
            "number": 190,
            "created_at": "2026-10-15T10:00:00Z",
            "state": "closed",
            "user": u_new_bot,
            "author_association": "NONE",
        },
        {
            "number": 185,
            "created_at": "2026-10-10T10:00:00Z",
            "state": "closed",
            "user": u_old_bot,
            "author_association": "NONE",
        },
        {
            "number": 180,
            "created_at": "2026-10-01T10:00:00Z",
            "state": "open",
            "user": u_kevin_comment,
            "author_association": "NONE",
        },
        {
            "number": 170,
            "created_at": "2026-09-20T10:00:00Z",
            "state": "open",
            "user": u_judy_review,
            "author_association": "NONE",
        },
        {
            "number": 160,
            "created_at": "2026-09-10T10:00:00Z",
            "state": "open",
            "user": u_ivan_reopen,
            "author_association": "NONE",
        },
        {
            "number": 150,
            "created_at": "2026-08-25T10:00:00Z",
            "state": "closed",
            "user": u_heidi_botmerge,
            "author_association": "CONTRIBUTOR",
        },
        {
            "number": 140,
            "created_at": "2026-08-15T10:00:00Z",
            "state": "closed",
            "user": u_grace_closed,
            "author_association": "NONE",
        },
        {
            "number": 130,
            "created_at": "2026-08-05T10:00:00Z",
            "state": "closed",
            "user": u_frank_closed,
            "author_association": "NONE",
        },
        {
            "number": 120,
            "created_at": "2026-07-20T10:00:00Z",
            "state": "open",
            "user": u_eve_open,
            "author_association": "NONE",
        },
    ]
    page3 = [
        {
            "number": 115,
            "created_at": "2026-07-10T10:00:00Z",
            "state": "open",
            "user": u_dan_pubmem,
            "author_association": "NONE",
        },
        {
            "number": 110,
            "created_at": "2026-07-01T10:00:00Z",
            "state": "closed",
            "user": u_carol_member,
            "author_association": "MEMBER",
        },
        {
            "number": 105,
            "created_at": "2026-06-15T10:00:00Z",
            "state": "open",
            "user": u_bob_veteran,
            "author_association": "FIRST_TIME_CONTRIBUTOR",
        },
        # Exact inclusive start of window -> included! (And author_association is CONTRIBUTOR at read time!)
        {
            "number": 100,
            "created_at": "2026-06-01T00:00:00Z",
            "state": "closed",
            "user": u_alice,
            "author_association": "CONTRIBUTOR",
        },
        # Exact second before window -> excluded, and must stop pagination before page 4!
        {
            "number": 99,
            "created_at": "2026-05-31T23:59:59Z",
            "state": "closed",
            "user": u_bob_veteran,
            "author_association": "CONTRIBUTOR",
        },
    ]

    page4_fetched = {"flag": False}
    search_counts: dict[str, int] = {}

    pr_details: dict[int, dict[str, Any]] = {
        100: {
            "number": 100,
            "state": "closed",
            "merged": True,
            "merged_at": "2026-06-03T00:00:00Z",
            "merged_by": m_member,
            "user": u_alice,
            "author_association": "CONTRIBUTOR",
            "comments": 0,
            "review_comments": 0,
        },
        110: {
            "number": 110,
            "state": "closed",
            "merged": True,
            "merged_at": "2026-07-02T00:00:00Z",
            "merged_by": u_carol_member,
            "user": u_carol_member,
            "author_association": "MEMBER",
            "comments": 1,
            "review_comments": 0,
        },
        115: {
            "number": 115,
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": u_dan_pubmem,
            "author_association": "NONE",
            "comments": 0,
            "review_comments": 1,
        },
        120: {
            "number": 120,
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": u_eve_open,
            "author_association": "NONE",
            "comments": 2,
            "review_comments": 0,
        },
        130: {
            "number": 130,
            "state": "closed",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": u_frank_closed,
            "author_association": "NONE",
            "comments": 0,
            "review_comments": 0,
        },
        140: {
            "number": 140,
            "state": "closed",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": u_grace_closed,
            "author_association": "NONE",
            "comments": 0,
            "review_comments": 0,
        },
        150: {
            "number": 150,
            "state": "closed",
            "merged": True,
            "merged_at": "2026-08-26T00:00:00Z",
            "merged_by": ci_bot,
            "user": u_heidi_botmerge,
            "author_association": "CONTRIBUTOR",
            "comments": 0,
            "review_comments": 0,
        },
        160: {
            "number": 160,
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": u_ivan_reopen,
            "author_association": "NONE",
            "comments": 0,
            "review_comments": 0,
        },
        170: {
            "number": 170,
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": u_judy_review,
            "author_association": "NONE",
            "comments": 0,
            "review_comments": 0,
        },
        180: {
            "number": 180,
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": u_kevin_comment,
            "author_association": "NONE",
            "comments": 1,
            "review_comments": 0,
        },
        220: {
            "number": 220,
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": {"id": 402, "login": "yuri_after", "type": "User"},
            "author_association": "NONE",
            "comments": 0,
            "review_comments": 0,
        },
        244: {
            "number": 244,
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merged_by": None,
            "user": {"id": 407, "login": "recycled_real", "type": "User"},
            "author_association": "NONE",
            "comments": 0,
            "review_comments": 0,
        },
        246: {
            "number": 246,
            "state": "closed",
            "merged": True,
            "merged_at": "2026-12-15T00:00:00Z",
            "merged_by": ci_bot,
            "user": u_botmerge_reviewed,
            "author_association": "CONTRIBUTOR",
            "comments": 0,
            "review_comments": 0,
        },
    }

    reviews_by_pr: dict[int, list[dict[str, Any]]] = {
        120: [{"user": m_member, "author_association": "MEMBER", "state": "PENDING"}],
        170: [{"user": m_collab, "author_association": "COLLABORATOR", "state": "CHANGES_REQUESTED"}],
        246: [{"user": m_member, "author_association": "MEMBER", "state": "APPROVED"}],
    }
    issue_comments_by_pr: dict[int, list[dict[str, Any]]] = {
        110: [{"user": u_carol_member, "author_association": "MEMBER"}],  # self-comment does not count
        120: [
            {"user": ext_contrib, "author_association": "CONTRIBUTOR"},
            {"user": ci_bot, "author_association": "MEMBER"},  # bot does not count even with MEMBER
        ],
        180: [{"user": m_owner, "author_association": "OWNER"}],
    }
    review_comments_by_pr: dict[int, list[dict[str, Any]]] = {
        115: [{"user": m_owner, "author_association": "OWNER"}],
    }
    events_by_pr: dict[int, list[dict[str, Any]]] = {
        110: [{"event": "merged", "actor": u_carol_member}, {"event": "closed", "actor": u_carol_member}],
        130: [{"event": "closed", "actor": u_frank_closed}],
        140: [{"event": "closed", "actor": m_collab}],
        150: [{"event": "merged", "actor": ci_bot}, {"event": "closed", "actor": ci_bot}],
        160: [{"event": "closed", "actor": m_member}, {"event": "reopened", "actor": u_ivan_reopen}],
    }

    def handler(method: str, url: str, headers: dict[str, str]) -> HttpResponse:
        parsed = urllib.parse.urlsplit(url)
        qs = urllib.parse.parse_qs(parsed.query)
        path = parsed.path

        # Org-owned test repo: acme/widget
        if path == "/repos/acme/widget":
            return _json_response(
                {
                    "full_name": "acme/widget",
                    "owner": {"login": "acme", "type": "Organization"},
                }
            )
        if path == "/orgs/acme/public_members":
            return _json_response([{"id": u_dan_pubmem["id"], "login": u_dan_pubmem["login"]}])
        if path == "/repos/acme/widget/pulls":
            pg = qs.get("page", ["1"])[0]
            if pg == "1":
                return _json_response(
                    page1,
                    headers={"Link": '<https://api.github.com/repos/acme/widget/pulls?page=2>; rel="next"'},
                )
            if pg == "2":
                return _json_response(
                    page2,
                    headers={"Link": '<https://api.github.com/repos/acme/widget/pulls?page=3>; rel="next"'},
                )
            if pg == "3":
                return _json_response(
                    page3,
                    headers={"Link": '<https://api.github.com/repos/acme/widget/pulls?page=4>; rel="next"'},
                )
            page4_fetched["flag"] = True
            return _json_response([])

        if path == "/search/issues":
            q = qs["q"][0]
            search_counts[q] = search_counts.get(q, 0) + 1
            if "repo:personal/tool" in q and "author:alice_dev" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 5, "user": u_alice}]}
                )
            # Match author qualifier for acme/widget
            if "author:alice_dev" in q:
                return _json_response(
                    {
                        "total_count": 2,
                        "incomplete_results": False,
                        "items": [{"number": 100, "user": u_alice}, {"number": 250, "user": u_alice}],
                    }
                )
            if "author:bob_veteran" in q:
                return _json_response(
                    {
                        "total_count": 2,
                        "incomplete_results": False,
                        "items": [{"number": 50}, {"number": 105}],
                    }
                )
            if "author:carol_org" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 110}]}
                )
            if "author:dan_pubmem" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 115}]}
                )
            if "author:eve_unanswered" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 120}]}
                )
            if "author:frank_selfclose" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 130}]}
                )
            if "author:grace_mclose" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 140}]}
                )
            if "author:heidi_botmerge" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 150}]}
                )
            if "author:ivan_reopened" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 160}]}
                )
            if "author:judy_reviewed" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 170}]}
                )
            if "author:kevin_commented" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 180}]}
                )
            if "author:app/oldhelper" in q:
                return _json_response(
                    {
                        "total_count": 2,
                        "incomplete_results": False,
                        "items": [{"number": 10}, {"number": 185}],
                    }
                )
            if "author:app/freshci" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 190}]}
                )
            if "author:app/mystery" in q:
                return _json_response({"message": "Validation Failed"}, status=422)
            if "author:zoe_before" in q:
                return _json_response({"message": "Validation Failed"}, status=422)
            if "author:zoe_after" in q:
                return _json_response(
                    {
                        "total_count": 2,
                        "incomplete_results": False,
                        "items": [{"number": 20}, {"number": 215}],
                    }
                )
            if "author:yuri_before" in q:
                return _json_response({"total_count": 0, "incomplete_results": False, "items": []})
            if "author:yuri_after" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": False, "items": [{"number": 220}]}
                )
            if "author:vanished_mid" in q:
                return _json_response({"message": "Validation Failed"}, status=422)
            if "author:unindexed_u" in q:
                return _json_response({"total_count": 0, "incomplete_results": False, "items": []})
            if "author:slow_search_u" in q:
                return _json_response(
                    {"total_count": 1, "incomplete_results": True, "items": [{"number": 235}]}
                )
            if "author:slow_vet_u" in q:
                return _json_response(
                    {
                        "total_count": 2,
                        "incomplete_results": True,
                        "items": [
                            {"number": 9, "user": u_incomplete_vet},
                            {"number": 240, "user": u_incomplete_vet},
                        ],
                    }
                )
            if "author:recycled_name" in q:
                # Another user (id 9999) took over recycled_name and opened PR #3 earlier!
                return _json_response(
                    {
                        "total_count": 1,
                        "incomplete_results": False,
                        "items": [{"number": 3, "user": {"id": 9999, "login": "recycled_name"}}],
                    }
                )
            if "author:recycled_real" in q:
                return _json_response(
                    {
                        "total_count": 1,
                        "incomplete_results": False,
                        "items": [{"number": 244, "user": {"id": 407, "login": "recycled_real"}}],
                    }
                )
            if "author:liam_botmerge_rev" in q:
                return _json_response(
                    {
                        "total_count": 1,
                        "incomplete_results": False,
                        "items": [{"number": 246, "user": u_botmerge_reviewed}],
                    }
                )
            if "author:maya_detail_404" in q:
                return _json_response(
                    {
                        "total_count": 1,
                        "incomplete_results": False,
                        "items": [{"number": 248, "user": u_detail_err}],
                    }
                )
            return _json_response({"total_count": 0, "incomplete_results": False, "items": []})

        if path == "/user/401":
            return _json_response({"id": 401, "login": "zoe_after", "type": "User"})
        if path == "/user/402":
            return _json_response({"id": 402, "login": "yuri_after", "type": "User"})
        if path == "/user/403":
            return _json_response({"message": "Not Found"}, status=404)
        if path == "/user/404":
            return _json_response({"id": 404, "login": "unindexed_u", "type": "User"})
        if path == "/user/407":
            return _json_response({"id": 407, "login": "recycled_real", "type": "User"})

        m_pr = re.match(r"^/repos/acme/widget/pulls/(\d+)$", path)
        if m_pr:
            num = int(m_pr.group(1))
            if num not in pr_details:
                return _json_response({"message": "Not Found"}, status=404)
            return _json_response(pr_details[num])
        m_rev = re.match(r"^/repos/acme/widget/pulls/(\d+)/reviews$", path)
        if m_rev:
            return _json_response(reviews_by_pr.get(int(m_rev.group(1)), []))
        m_rc = re.match(r"^/repos/acme/widget/pulls/(\d+)/comments$", path)
        if m_rc:
            return _json_response(review_comments_by_pr.get(int(m_rc.group(1)), []))
        m_ic = re.match(r"^/repos/acme/widget/issues/(\d+)/comments$", path)
        if m_ic:
            return _json_response(issue_comments_by_pr.get(int(m_ic.group(1)), []))
        m_ev = re.match(r"^/repos/acme/widget/issues/(\d+)/events$", path)
        if m_ev:
            return _json_response(events_by_pr.get(int(m_ev.group(1)), []))

        # Personal-owned test repo: personal/tool (must NOT query /orgs/personal/public_members)
        if path == "/repos/personal/tool":
            return _json_response(
                {
                    "full_name": "personal/tool",
                    "owner": {"login": "personal", "type": "User"},
                }
            )
        if path == "/orgs/personal/public_members":
            raise AssertionError("Should not fetch /orgs/.../public_members for a User-owned repo")
        if path == "/repos/personal/tool/pulls":
            return _json_response(
                [
                    {
                        "number": 5,
                        "created_at": "2026-07-01T12:00:00Z",
                        "state": "open",
                        "user": u_alice,
                        "author_association": "NONE",
                    }
                ]
            )
        if path == "/repos/personal/tool/pulls/5":
            return _json_response(
                {
                    "number": 5,
                    "state": "open",
                    "merged": False,
                    "merged_at": None,
                    "merged_by": None,
                    "user": u_alice,
                    "author_association": "NONE",
                    "comments": 0,
                    "review_comments": 0,
                }
            )
        if path in (
            "/repos/personal/tool/pulls/5/reviews",
            "/repos/personal/tool/issues/5/events",
        ):
            return _json_response([])

        return _json_response({"message": f"Unhandled path {path}"}, status=404)

    clock = _FakeClock()
    transport = _FakeTransport(handler)
    client = GitHubApiClient(
        transport,
        token="invented-test-value",
        time_fn=clock.time,
        sleep_fn=clock.sleep,
    )

    fixed_now = lambda: datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    org_res = analyze_repository(client, "acme/widget", now_fn=fixed_now)
    personal_res = analyze_repository(client, "personal/tool", now_fn=fixed_now)

    assert not page4_fetched["flag"], "Pagination did not stop after passing WINDOW_START"

    # Alice opened 2 PRs in window (#100 and #250); search must run only once for her.
    assert search_counts.get("repo:acme/widget is:pr author:alice_dev") == 1

    # Verify exact 12 output keys.
    expected_keys = {
        "numbers",
        "size",
        "merged",
        "closed_unmerged",
        "still_open",
        "answered_by_maintainer",
        "bots",
        "members",
        "could_not_check",
        "answered_numbers",
        "merged_numbers",
        "read_at",
    }
    assert set(org_res.keys()) == expected_keys
    assert set(personal_res.keys()) == expected_keys

    assert org_res["numbers"] == [100, 110, 115, 120, 130, 140, 150, 160, 170, 180, 220, 244, 246], org_res
    assert org_res["size"] == 13
    assert org_res["merged_numbers"] == [100, 110, 150, 246]
    assert org_res["merged"] == 4
    assert org_res["closed_unmerged"] == 2  # 130, 140
    assert org_res["still_open"] == 7  # 115, 120, 160, 170, 180, 220, 244
    assert org_res["answered_numbers"] == [100, 115, 140, 160, 170, 180, 246], org_res["answered_numbers"]
    assert org_res["answered_by_maintainer"] == 7
    assert org_res["bots"] == [190]
    assert org_res["members"] == [110, 115]
    assert org_res["could_not_check"] == [
        {"number": 195, "reason": "bot_search_unverified"},
        {"number": 204, "reason": "deleted_account_author"},
        {"number": 205, "reason": "deleted_account_author"},
        {"number": 210, "reason": "mannequin_author"},
        {"number": 225, "reason": "author_account_deleted"},
        {"number": 230, "reason": "search_missing_window_pr"},
        {"number": 235, "reason": "search_incomplete_results"},
        {"number": 248, "reason": "pr_detail_http_error_404"},
    ], org_res["could_not_check"]
    assert org_res["read_at"] == "2026-12-26T12:00:00Z"

    assert personal_res["numbers"] == [5]
    assert personal_res["size"] == 1
    assert personal_res["still_open"] == 1
    assert personal_res["members"] == []

    # Verify zero login names leak anywhere into the JSON output.
    serialized = json.dumps({"acme/widget": org_res, "personal/tool": personal_res})
    for login in all_invented_logins:
        assert login not in serialized, f"Login {login!r} leaked into output JSON!"


def _test_cli_parsing() -> None:
    parser = build_arg_parser()

    args_default = parser.parse_args(["--out", "out.json"])
    assert args_default.out == "out.json"
    assert resolve_repos(args_default.repo) == list(DEFAULT_REPOS)

    args_multi_flags = parser.parse_args(["--out", "out.json", "--repo", "a/b", "--repo", "c/d"])
    assert resolve_repos(args_multi_flags.repo) == ["a/b", "c/d"]

    args_multi_vals = parser.parse_args(["--out", "out.json", "--repo", "a/b", "c/d", "a/b"])
    assert resolve_repos(args_multi_vals.repo) == ["a/b", "c/d"]

    args_selftest = parser.parse_args(["--self-test"])
    assert args_selftest.self_test is True
    assert args_selftest.out is None


def run_self_tests() -> None:
    _test_url_and_redirect_safety()
    _test_rate_limiting_and_retries()
    _test_full_org_and_personal_repo_analysis()
    _test_cli_parsing()


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Reference newcomer pull request counter using GET requests to https://api.github.com only."
        )
    )
    parser.add_argument(
        "--out",
        metavar="FILE",
        help="Path to write JSON output (required unless --self-test is passed).",
    )
    parser.add_argument(
        "--repo",
        action="extend",
        nargs="+",
        metavar="OWNER/NAME",
        help=(
            "Repository or repositories to measure. May be repeated or given "
            "multiple values. Defaults to the six benchmark repositories."
        ),
    )
    parser.add_argument(
        "--service-accounts",
        metavar="FILE",
        help="JSON file with 'logins' and 'suffixes' of automation accounts to leave out.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in tests against invented API responses without network access.",
    )
    return parser


def resolve_repos(raw_repos: list[str] | None) -> list[str]:
    repos = raw_repos if raw_repos else list(DEFAULT_REPOS)
    seen: set[str] = set()
    ordered: list[str] = []
    for repo in repos:
        _validate_repo_slug(repo)
        if repo not in seen:
            seen.add(repo)
            ordered.append(repo)
    return ordered


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        run_self_tests()
        print("All self-tests passed.")
        return 0

    if args.service_accounts:
        read_service_accounts(args.service_accounts)

    if not args.out:
        parser.error("--out FILE is required unless --self-test is specified.")

    try:
        repos = resolve_repos(args.repo)
    except ValueError as exc:
        parser.error(str(exc))

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print(
            "Warning: GITHUB_TOKEN is not set; using unauthenticated rate limits.",
            file=sys.stderr,
        )

    client = GitHubApiClient(transport=UrllibTransport(), token=token)
    results: dict[str, Any] = {}
    for repo in repos:
        results[repo] = analyze_repository(client, repo)

    out_path = os.path.abspath(args.out)
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
        fh.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

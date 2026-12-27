from __future__ import annotations

import json

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.sources.programme import (
    collect_programme,
    contact_first,
    milestones,
    near_countries,
    parse_stipends,
    proposal_limit,
    stipend_for,
)

LANDS = [f"Land {i}" for i in range(116)] + ["*Canada", "Turkey", "Congo, Dem. Rep.", "Bahamas, The"]
ROWS = "".join(f"<tr><td>{land}</td><td>$750</td><td>$1,500</td><td>$3000</td></tr>" for land in LANDS)
STIPENDS = f"<title>Contributor Stipends for 2027 | x</title><table><tr><th>Country</th></tr>{ROWS}</table>"
FAQ = "<p>Do not Use AI to write your proposal, many mentors will reject it.</p><p>18+ years old at registration</p>"
FAQ += "<p>Most projects require you to talk to them BEFORE opening any PRs.</p>"
ADVICE = (
    "<p>You can only submit a maximum of two proposals.</p>"
    "<p>NEVER submit a pull request without first contacting the org.</p>"
)
PROGRAMMES = [
    {"slug": "2027", "milestones": [
        {"name": "b", "label": "Proposal Deadline", "datetime": "2027-03-30T18:00:00Z"},
        {"name": "a", "label": "Accepted Orgs Announced", "datetime": "2027-02-18T18:00:00Z"}]},
]  # fmt: skip


def transport(method, url, headers, body, timeout):
    if "api/program" in url:
        return RawResponse(200, {}, json.dumps(PROGRAMMES).encode())
    page = STIPENDS if "stipend" in url else ADVICE if "advice" in url else FAQ
    return RawResponse(200, {}, page.encode())


def test_official_facts_are_stored(store):
    counts = collect_programme(Client(transport=transport), store)
    assert counts == {"milestone": 2, "stipend": 120, "rule": 4, "policy": 1}
    view = store.as_of("2100-01-01")
    assert [m["label"] for m in milestones(view, 2027)] == ["Accepted Orgs Announced", "Proposal Deadline"]
    assert stipend_for(view, "land 7")["medium"] == 1500
    assert stipend_for(view, "Atlantis") is None
    for said, listed in (("Türkiye", "Turkey"), ("canada", "Canada"), ("The Bahamas", "Bahamas, The"),
                         ("DR Congo", "Congo, Dem. Rep.")):  # fmt: skip
        assert stipend_for(view, said)["country"] == listed
    assert near_countries(view, "Turkiya") == ["Turkey"]
    rule = proposal_limit(view)
    assert (rule["count"], rule["evidence"]) == (
        2,
        next(r.id for r in view.select("rule") if r.value["name"] == "proposal_limit"),
    )
    assert rule["quote"] == "You can only submit a maximum of two proposals."
    assert rule["url"].endswith("/student-advice")
    assert contact_first(view)["quote"].startswith("Most projects require you to talk to them")
    assert contact_first(store.as_of("2020-01-01")) is None
    [rule] = view.select("policy")
    assert (rule.value["topic"], rule.value["stance"]) == ("proposal", "banned")


def test_a_changed_page_is_an_error_not_a_guess():
    with pytest.raises(ValueError, match="year"):
        parse_stipends("<table></table>")
    with pytest.raises(ValueError, match="0 rows"):
        parse_stipends("Contributor Stipends for 2027")

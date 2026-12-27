from __future__ import annotations

import json

import pytest

from gsoc_trackr.sources.archive import (
    RawPage,
    build_year,
    import_years,
    parse_melange,
    parse_organisations,
    parse_projects,
)
from gsoc_trackr.sources.calendar import dates_for, forecast_as_of

NOW = "2026-12-25T00:00:00Z"


def org(slug, name, **extra):
    return {"slug": slug, "name": name, "website_url": f"https://{slug}.org", **extra}


def project(ident, slug, title="T", **extra):
    return {
        "id": ident,
        "organization_slug": slug,
        "title": title,
        "contributor_display_name": "Private Person",
        "mentor_names": ["Private Mentor"],
        **extra,
    }


def year(number, orgs, projects):
    def page(kind, data):
        return RawPage(f"https://archive.test/{number}/{kind}", json.dumps(data).encode(), NOW)

    return build_year(number, page("orgs", orgs), page("projects", projects))


def test_import_links_years_and_counts_projects(store):
    import_years(
        store,
        [
            year(2021, [org("555", "The Example Project")], [project("1", "555"), project("2", "555")]),
            year(2022, [org("example", "Example"), org("b", "B")], [project("3", "b")]),
        ],
        overrides={},
    )
    view = store.as_of("2026-12-25")
    assert view.subjects("participated") == ["org:b", "org:example"]
    assert [r.value["year"] for r in view.select("participated", "org:example")] == [2021, 2022]
    counts = view.select("project_count", "org:example")
    assert [(r.value["year"], r.value["count"]) for r in counts] == [(2021, 2), (2022, 0)]


def test_facts_appear_on_their_public_dates(store):
    import_years(store, [year(2021, [org("5", "A")], [project("1", "5")])], overrides={})
    assert store.as_of("2021-03-08").select("participated") == []
    assert len(store.as_of("2021-03-09").select("participated")) == 1
    assert store.as_of("2021-10-14").select("project_count") == []
    assert len(store.as_of("2021-10-15").select("project_count")) == 1


def test_target_year_is_never_visible_at_forecast_time():
    for target in range(2010, 2027):
        assert dates_for(target).organisations_public > forecast_as_of(target)[:10]
        assert dates_for(target - 1).projects_public <= forecast_as_of(target)[:10]


def test_personal_names_are_not_stored(store):
    import_years(store, [year(2024, [org("a", "A")], [project("1", "a")])], overrides={})
    dump = "\n".join(store.connection.iterdump())
    assert "Private" not in dump


def test_importing_twice_changes_nothing(store):
    data = [year(2024, [org("a", "A")], [project("1", "a")])]
    import_years(store, data, overrides={})
    before = store.count("evidence")
    import_years(store, data, overrides={})
    assert store.count("evidence") == before


def test_schema_change_is_an_error_not_an_empty_import():
    with pytest.raises(ValueError, match="schema changed"):
        parse_organisations(2024, json.dumps([{"id": 1, "title": "x"}]).encode())
    with pytest.raises(ValueError, match="non-empty"):
        parse_projects(2024, b"[]")


def test_projects_of_unlisted_organisations_are_an_error():
    with pytest.raises(ValueError, match="not listed"):
        year(2024, [org("a", "A")], [project("1", "ghost")])


def test_melange_page_keeps_the_text_link_and_ignores_the_logo_link():
    body = b"""
      <a href="/archive/gsoc/2012/orgs/abc"><img src="x"></a>
      <a class="n" href="/archive/gsoc/2012/orgs/abc">A &amp; B</a>
      <a href="/archive/gsoc/2011/orgs/other">Other year</a>
    """
    assert [(o.key, o.name) for o in parse_melange(2012, body)] == [("abc", "A & B")]


def test_melange_layout_change_is_an_error():
    with pytest.raises(ValueError, match="did not parse"):
        parse_melange(2012, b"<html>Sign in</html>")

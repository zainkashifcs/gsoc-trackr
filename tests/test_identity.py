from __future__ import annotations

import pytest

from gsoc_trackr.identity import OrgRecord, canonical_name, resolve, website_key


def rec(year, name, slug=None, website=None):
    return OrgRecord(year=year, key=slug or f"{year}-{name}", name=name, slug=slug, website=website)


def org_of(result, record):
    return result.org_ids[(record.year, record.key)]


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("The Apache Software Foundation", "Apache Software Foundation"),
        ("CRIU (Checkpoint/Restore in User-space)", "CRIU"),
        ("52° North GmbH", "52°North GmbH"),
        ("MetaBrainz Foundation Inc.", "MetaBrainz Foundation"),
        ("Joomla!", "Joomla"),
        ("FreeBSD Project", "The FreeBSD Project"),
        ("Haskell.org", "Haskell.Org"),
    ],
)
def test_name_variants_share_a_canonical_name(a, b):
    assert canonical_name(a) == canonical_name(b)


@pytest.mark.parametrize(
    ("a", "b"), [("GNOME", "GNU Project"), ("Python", "Python Hydra"), ("Mozilla", "MoinMoin")]
)
def test_different_organisations_stay_different(a, b):
    assert canonical_name(a) != canonical_name(b)


def test_website_key_uses_the_owner_on_shared_hosts():
    assert website_key("https://www.llvm.org/foo") == "llvm.org"
    assert website_key("https://github.com/JavaPathfinder/jpf-core") == "github.com/javapathfinder"
    assert website_key("https://github.com") is None
    assert website_key("") is None
    assert website_key("not a url") is None


def test_same_slug_links_across_a_rename():
    a, b = rec(2022, "Old", "x"), rec(2023, "Completely New", "x")
    result = resolve([a, b])
    assert org_of(result, a) == org_of(result, b) == "org:x"


def test_same_website_links_a_rename():
    a = rec(2016, "XBMC", website="https://kodi.tv")
    b = rec(2021, "Kodi", website="https://www.kodi.tv/about")
    result = resolve([a, b])
    assert org_of(result, a) == org_of(result, b)
    assert [link.rule for link in result.links] == ["website"]


def test_two_organisations_in_one_year_are_never_merged():
    a = rec(2022, "TensorFlow", "tensorflow", "https://tensorflow.org")
    b = rec(2022, "Responsible AI", "responsible-ai", "https://tensorflow.org")
    result = resolve([a, b])
    assert org_of(result, a) != org_of(result, b)


def test_a_website_shared_within_a_year_is_not_used_at_all():
    a = rec(2021, "GRR", website="https://github.com/google/grr")
    b = rec(2021, "FHIR SDK", website="https://github.com/google/android-fhir")
    c = rec(2023, "GCP Scanner", website="https://github.com/google/gcp_scanner")
    ids = {org_of(resolve([a, b, c]), r) for r in (a, b, c)}
    assert len(ids) == 3


def test_overrides_link_and_separate():
    a, b = rec(2016, "Alpha"), rec(2020, "Beta")
    c, d = rec(2016, "Same Name"), rec(2022, "Same Name", "same-name")
    result = resolve(
        [a, b, c, d],
        overrides={
            "link": [{"names": ["Alpha", "Beta"], "reason": "renamed"}],
            "separate": [
                {"names": ["Same Name"], "years": [[2016, 2016], [2022, 2022]], "reason": "different"}
            ],
        },
    )
    assert org_of(result, a) == org_of(result, b)
    assert org_of(result, c) != org_of(result, d)


def test_result_does_not_depend_on_input_order():
    records = [
        rec(2016, "The LLVM Compiler Infrastructure", website="http://llvm.org"),
        rec(2019, "LLVM Compiler Infrastructure", website="https://llvm.org"),
        rec(2024, "LLVM Compiler Infrastructure", "llvm-compiler-infrastructure", "https://llvm.org"),
        rec(2024, "GNOME Foundation", "gnome-foundation", "https://gnome.org"),
        rec(2012, "GNOME"),
    ]
    assert resolve(records).org_ids == resolve(records[::-1]).org_ids

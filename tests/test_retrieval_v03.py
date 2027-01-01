"""Synthetic retrieval, ranking and exclusion checks. No archive or network required."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from gsoc_trackr.retrieval import BM25, CHALLENGERS, Retrieval, expand, rrf, tokens
from gsoc_trackr.strategy.matching import Candidate, PastProject, Topics, explain_match, match, what_if
from gsoc_trackr.strategy.profile import Profile, ProfileError, parse_profile, profile_from_inline


def org(name, title="", tags=(), chance=0.9, description=""):
    project = PastProject(name, 2024, title, "", tags, 42)
    return Candidate(f"org:{name}", chance, tags, description, (project,) if title else (), 2)


def test_bm25_length_normalisation_and_limits():
    texts = ["kernel", "kernel scheduler virtual memory device drivers"]
    scores = BM25(texts).scores({"kernel": 1})
    assert scores[0] > scores[1] > 0
    same = BM25(texts, b=0).scores({"kernel": 1})
    assert same[0] == same[1]
    with pytest.raises(ValueError):
        BM25(texts, k1=-1)
    with pytest.raises(ValueError):
        BM25(texts, b=1.1)
    assert not BM25([]).scores({"kernel": 1})


@pytest.mark.parametrize("phrase", ["machine learning", "low latency", "static analysis"])
def test_phrases_break_unigram_ties(phrase):
    index = Retrieval([org("right", phrase), org("wrong", " ".join(reversed(phrase.split())))])
    basic = index.near(phrase, method="bm25")
    assert basic["org:right"][0] == basic["org:wrong"][0]
    for method in CHALLENGERS[1:]:
        result = index.near(phrase, method=method)
        assert result["org:right"][0] > result["org:wrong"][0]


@pytest.mark.parametrize(
    ("query", "related"),
    [
        ("quant dev", "simd"),
        ("ml systems", "cuda"),
        ("backend", "caching"),
        ("graphics", "shaders"),
        ("embedded", "firmware"),
        ("security", "fuzzing"),
        ("edtech", "education"),
        ("scientific computing", "simulation"),
        ("cpp", "c++"),
        ("nlp", "natural language processing"),
        ("k8s", "kubernetes"),
    ],
)
def test_ontology_is_one_hop_and_weaker_than_exact(query, related):
    weights = expand(tokens(query))
    assert weights and all(0 < weight < 1 for weight in weights.values())
    found = Topics([org("literal", query), org("related", related)]).near(query)
    assert found["org:literal"][0] > found["org:related"][0] > 0
    assert "sql" not in expand(tokens("web"))


def test_rare_compounds_and_normalised_unicode():
    index = Retrieval([org("fuzzy", "packetfilter"), org("unicode", "Café 東京")])
    assert not index.near("packetfiltersuite", method="bm25")["org:fuzzy"][0]
    assert index.near("packetfiltersuite")["org:fuzzy"][0] > 0
    assert index.near("Cafe\u0301")["org:unicode"][0] > 0
    assert index.near("東京")["org:unicode"][0] > 0
    assert index.near("cafe")["org:unicode"][0] == 0


def test_fields_fusion_and_recent_evidence():
    candidate = org("a", tags=("Vulkan",), description="Ocean modelling")
    projects = tuple(PastProject(str(i), 2020 + i, "Ocean", "", (), i) for i in range(4))
    topics = Topics([candidate, replace(org("b"), projects=projects)])
    assert topics.near("vulkan")["org:a"][0] > 0
    ocean = topics.near("ocean")
    assert ocean["org:a"][0] > 0 and not ocean["org:a"][1]
    assert [p.evidence for p in ocean["org:b"][1]] == [3, 2, 1]
    assert ocean == topics.near("ocean")
    assert Topics([]).near("data") == {}


def test_rrf_does_not_break_ties_or_vote_for_zero():
    scores = rrf([(1, {"a": 2, "b": 2, "c": 0})])
    assert scores["a"] == scores["b"] == pytest.approx(1 / 11.5)
    assert not scores["c"]
    assert rrf([(1, {"a": 2}), (2, {"b": 1})])["b"] == pytest.approx(2 / 11)


def test_profile_aliases_negation_and_inline_override():
    who = parse_profile(
        {
            "about": {
                "required_languages": ["CPP"],
                "exclude_orgs": ["Org:Acme"],
                "interests": "graphics, no Java",
                "domains": "web, graphics",
                "os_name": "Linux",
                "hardware": "GPU",
                "career_goal": "quant dev",
                "difficulty": "advanced",
            }
        }
    )
    assert who.required_languages == ("c++",)
    assert who.interests == "graphics"
    assert who.exclude_languages == ("java",)
    assert who.domains == ("web", "graphics")
    assert "exclude orgs: org:acme" in who.read_back
    changed = profile_from_inline(base=who, interests="Python, no C#", exclude_languages="java")
    assert changed.languages == {"python": 2}
    assert changed.exclude_languages == ("c#", "java")
    assert changed.os_name == "Linux" and changed.hardware == "GPU"
    assert changed.difficulty == "advanced" and changed.career_goal == "quant dev"
    assert not changed.not_used
    assert profile_from_inline(interests="no Java").languages == {}
    assert profile_from_inline(interests="JavaScript, no Java").languages == {"javascript": 2}
    assert profile_from_inline(interests="go to a conference").languages == {}
    with pytest.raises(ProfileError, match="domains"):
        parse_profile({"domains": 5})


def test_hard_filters_survive_unrelated_positive_signals_and_aliases():
    best = replace(org("best", "backend", ("java",), 1), newcomers=1, review=1, projects_last_year=100)
    mixed = org("mixed", "backend", ("java", "cpp"), 0.2)
    candidates = [best, mixed, org("blocked", "backend", ("c++",)), org("unknown", "backend")]
    who = profile_from_inline(interests="backend, no Java", exclude_orgs="BLOCKED")
    assert {m.org for m in match(candidates, who)} == {"org:mixed", "org:unknown"}
    who = replace(who, required_languages=("C++",))
    assert [m.org for m in match(candidates, who)] == ["org:mixed"]
    assert not match(candidates, replace(who, required_languages=("java",)))
    assert not match(candidates, replace(who, required_languages=("c++", "rust")))
    assert not match(candidates, replace(who, required_languages=("ruts",)))
    assert not match(candidates, replace(who, exclude_orgs=("org:mixed", "org:blocked")))


def test_excluded_only_project_cannot_be_recommended_in_a_mixed_org():
    mixed = org("mixed", "frontend", ("python",))
    java = org("other", "backend", ("java",)).projects[0]
    mixed = replace(mixed, projects=(*mixed.projects, java))
    [result] = match([mixed], profile_from_inline(interests="backend, no Java"))
    assert not result.similar and not result.score


def test_umbrella_and_missing_measurements():
    specialist = org("focused", "low latency concurrency SIMD", ("c++",), 0.65)
    large = replace(org("big", "web server", ("c++",), 1), projects_last_year=80, newcomers=1, review=1)
    who = Profile(languages={"c++": 3}, interests="low latency concurrency SIMD")
    first, second = match([large, specialist], who)
    assert first.org == specialist.org
    assert first.parts["newcomers"] is None
    assert second.parts["room"] == match([replace(large, projects_last_year=5)], who)[0].parts["room"]


def test_mmr_changes_near_duplicates_only_after_the_best():
    candidates = [
        org("a", "kernel", ("python",), 1),
        org("b", "kernel", ("python",), 0.99),
        org("c", "ocean", ("python",), 0.95),
    ]
    candidates = [replace(c, description=c.projects[0].title) for c in candidates]
    who = Profile(languages={"python": 2})
    assert [m.org for m in match(candidates, who, diverse=False)] == ["org:a", "org:b", "org:c"]
    ranked = match(candidates, who)
    assert [m.org for m in ranked] == ["org:a", "org:c", "org:b"]
    assert ranked == match(list(reversed(candidates)), who)
    why = explain_match(ranked[1], ranked, who)
    assert why["next_alternative"]["advantages"] == ["shortlist diversity"]


def test_explain_match_and_soft_preferences():
    who = profile_from_inline(
        languages="python",
        required_languages="python",
        domains="backend",
        hardware="GPU",
        os_name="Linux",
        difficulty="advanced",
    )
    candidates = [
        org("gpu", "backend GPU Linux advanced", ("python", "rust")),
        org("other", "photo album", ("python",)),
    ]
    ranked = match(candidates, who)
    why = explain_match(ranked[0], ranked, who)
    assert len(why) == 9 and why["rank"] == 1
    assert why["constraints"]["required_languages"] == ("python",)
    assert set(why["constraints"]["preferences_seen"]) == {"GPU", "Linux", "advanced"}
    assert why["missing_skills"] == ["rust"] and "rust" in why["what_would_change"]
    assert why["evidence"][0]["evidence"] == 42
    assert why["next_alternative"]["org"] == "org:other"
    assert explain_match(ranked[1], ranked, who)["next_alternative"] is None
    json.dumps(why)


@pytest.mark.parametrize("query", ["", "  ", "the and with", "???", "🧊", "zzzzzzzz", "R"])
def test_no_evidence_no_strong_recommendation(query):
    who = Profile(interests=query)
    ranked = match([org("a", "rendering", ("python",), 1)], who)
    assert ranked[0].score == 0
    assert explain_match(ranked[0], ranked, who)["why"] == "no strong recommendation"


def test_what_if_is_a_diff_and_keeps_the_original_profile():
    candidates = [org("one", "frontend", ("python",), 0.7), org("two", "graphics", ("rust",), 1)]
    who = Profile(languages={"python": 2})
    diff = what_if(candidates, who, add_language="rust")
    assert diff["before"][0] == "org:one" and diff["after"][0] == "org:two"
    assert diff["changes"] and who.languages == {"python": 2}
    assert what_if(candidates, who, drop_top=True)["after"] == ["org:two"]
    assert what_if(candidates, who, domain="graphics")["after"][0] == "org:two"
    hours = what_if(candidates, who, extra_hours=5)
    assert hours["hours_per_week_summer"] == 35 and not hours["changes"]
    with pytest.raises(ProfileError):
        what_if(candidates, who, typo="rust")

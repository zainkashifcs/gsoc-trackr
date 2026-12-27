"""Forms of one word count as one where a person's interests are compared with projects."""

from __future__ import annotations

import pytest

from gsoc_trackr.text import Corpus, clip, cosine, stem


def test_a_long_quote_is_cut_at_a_word_and_shows_it():
    assert clip("Pull requests are closed.", 25) == "Pull requests are closed."
    assert clip("Pull requests are closed.", 16) == "Pull requests …"


@pytest.mark.parametrize(
    "forms",
    [
        ("compiler", "compilers", "compile", "compiling", "compilation"),
        ("database", "databases"),
        ("query", "queries", "querying"),
        ("optimise", "optimize", "optimisation", "optimizing", "optimizer"),
        ("visualisation", "visualization", "visualizations", "visualising"),
        ("parser", "parsers", "parsing", "parse"),
        ("simulation", "simulator", "simulate"),
        ("network", "networks", "networking"),
        ("model", "models", "modeling", "modelling"),
        ("class", "classes"),
        ("install", "installing", "installation"),
        ("library", "libraries"),
        ("map", "maps", "mapping", "mapped"),
        ("log", "logs", "logging", "logger"),
        ("call", "calls", "calling", "called"),
        ("diff", "diffs", "diffing"),
    ],
)
def test_forms_of_a_word_share_a_stem(forms):
    assert len({stem(form) for form in forms}) == 1


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("engine", "engineering"),
        ("server", "service"),
        ("graph", "graphics"),
        ("test", "text"),
        ("bus", "bug"),
        ("rust", "rest"),
        ("string", "stream"),
    ],
)
def test_other_words_stay_apart(one, other):
    assert stem(one) != stem(other)


def test_short_words_and_names_with_digits_are_left_alone():
    assert [stem(w) for w in ("go", "c++", "gpu", "gpus", "x86", "http2")] == [
        "go",
        "c++",
        "gpu",
        "gpu",
        "x86",
        "http2",
    ]


def test_an_interest_finds_a_project_that_uses_another_form():
    texts = ["Faster queries for a database", "A theme for the web page"]
    wanted = "databases, query processing"
    plain, folded = Corpus(texts), Corpus(texts, stems=True)
    assert cosine(plain.vector(wanted), plain.vector(texts[0])) == 0
    assert cosine(folded.vector(wanted), folded.vector(texts[0])) > 0.4
    assert cosine(folded.vector(wanted), folded.vector(texts[1])) == 0

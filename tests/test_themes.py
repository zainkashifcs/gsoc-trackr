"""Theme forecasts on made-up projects."""

from __future__ import annotations

import json
import random
import re
from importlib import resources

import pytest

from gsoc_trackr.forecast.themes import (
    THEME_MODELS,
    global_rate,
    read_themes,
    score_themes,
    themes_of,
    vocabulary,
)
from gsoc_trackr.sources.calendar import dates_for, forecast_as_of

TEXTS = {"compilers": "A new compiler pass", "games": "Godot game engine work", "android": "Android app"}


def add_project(store, source, org, year, text, number):
    store.add_evidence(
        subject=org, predicate="project",
        value={"year": year, "id": f"{org}{year}{number}", "title": text, "summary": "", "tech_tags": [],
               "topic_tags": [], "code_url": None},
        valid_at=dates_for(year).projects_public, observed_at="2026-12-25", source=source,
        dated_by="official_archive", method="synthetic/1", confidence=1.0,
    )  # fmt: skip


@pytest.fixture
def projects(store):
    rng = random.Random(3)
    source = store.add_source(url="https://s.test", kind="t", observed_at="2026-12-25", body=b"x")
    names = sorted(TEXTS)
    for year in range(2016, 2021):
        for i in range(24):
            usual = names[i % 3]
            for n in range(1 + i % 4):
                theme = usual if rng.random() < 0.85 else rng.choice(names)
                add_project(store, source, f"org:o{i}", year, TEXTS[theme], n)
    return store


@pytest.mark.parametrize(
    "text",
    [
        "ROS2 and ros 2 drivers", "CI/CD, cicd", "K8s", "P2P, peer-to-peer", "node.js", "NodeJS back-end", "frontend",
        "matrices", "Parallelising", "i18n", "LLMs", "GPT-2", "web interface", "WiFi", "wi-fi", "Ray tracing",
        "raytracer", "indexing", "charts", "maps", "R package", "VSCode", "command-line", "nonprofit", "file system",
        "an ordinary sentence about nothing",
    ],
)  # fmt: skip
def test_themes_are_what_the_patterns_say(text):
    raw = json.loads(resources.files("gsoc_trackr.data").joinpath("themes.json").read_text(encoding="utf-8"))
    said = {
        name for name, patterns in raw["themes"].items() if any(re.search(p, text, re.I) for p in patterns)
    }
    assert themes_of(text) == said
    assert bool(said) == (text != "an ordinary sentence about nothing")


def test_vocabulary_matches_text():
    assert len(vocabulary()) == 44
    assert "compilers" in themes_of("Improve the COMPILER back end")
    assert themes_of("") == frozenset()


@pytest.mark.parametrize("name", sorted(THEME_MODELS))
def test_a_theme_forecast_cannot_see_the_target_year(projects, name):
    history = read_themes(projects.as_of(forecast_as_of(2019)))
    before = THEME_MODELS[name](history, 2019)
    source = projects.add_source(url="https://f.test", kind="t", observed_at="2026-12-25", body=b"f")
    for i in range(24):
        add_project(projects, source, f"org:o{i}", 2019, "Vulkan ray tracing", 99)
    assert THEME_MODELS[name](read_themes(projects.as_of(forecast_as_of(2019))), 2019) == before


def test_wrong_target_year_is_refused(projects):
    history = read_themes(projects.as_of(forecast_as_of(2019)))
    with pytest.raises(ValueError, match="2021"):
        THEME_MODELS["T1"](history, 2021)


def test_scores_and_baselines(projects):
    history = read_themes(projects.as_of(forecast_as_of(2020)))
    truth = read_themes(projects.as_of("2020-12-25"))
    assert global_rate(history, 2019)["android"] > 0.2
    scores = {name: score_themes(model(history, 2020), truth) for name, model in THEME_MODELS.items()}
    assert {s["organisations"] for s in scores.values()} == {24}
    assert scores["themes-v1"]["brier"] < scores["T0"]["brier"]
    assert all(0 <= s["recall_top5"] <= 1 for s in scores.values())
    chance = THEME_MODELS["T0"](history, 2020).chances["org:o0"]
    assert set(chance.values()) == {0.95, 0.05}

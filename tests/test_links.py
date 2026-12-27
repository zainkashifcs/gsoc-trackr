from __future__ import annotations

import pytest

from gsoc_trackr.repo.links import advice_links, guide_links, place_of, policy_links

HERE = "https://github.com/acme/tool/blob/HEAD/CONTRIBUTING.md"
PLACE = place_of("acme/tool", ["https://tool.example.org/start"])


@pytest.mark.parametrize(
    ("address", "own"),
    [
        ("https://github.com/acme/other/wiki", True),
        ("https://raw.githubusercontent.com/acme/tool/HEAD/x.md", True),
        ("https://github.com/someone/tool/blob/main/AI.md", False),
        ("https://docs.example.org/ai", True),
        ("https://acme.dev/ai", True),
        ("https://en.wikipedia.org/wiki/AI_slop", False),
        ("http://127.0.0.1:8080/ai-policy", False),
    ],
)
def test_a_page_belongs_to_the_project_or_it_does_not(address, own):
    assert PLACE.owns(address) is own


@pytest.mark.parametrize(
    ("repo", "address", "own"),
    [
        # Many projects have a team and a repository called core.
        ("team/core", "https://unrelatedcore.example/ai", False),
        ("team/core", "https://core.trac.wordpress.org/ai", False),
        ("django/django", "https://docs.djangoproject.com/ai", True),
        ("servo/servo", "https://book.servo.org/ai", True),
        ("servo/servo", "https://myservo.example/ai", False),
        ("sc/lang", "https://scala.example/ai", False),
        ("ste-llar/hpx", "https://hpx.ste-llar.org/ai", True),
    ],
)
def test_a_name_inside_another_name_proves_nothing(repo, address, own):
    assert place_of(repo).owns(address) is own


def test_neighbours_on_shared_hosting_are_strangers():
    place = place_of("x1/y2", ["https://one.github.io/docs"])
    assert place.owns("https://one.github.io/ai-policy")
    assert not place.owns("https://two.github.io/ai-policy")


def test_only_the_projects_own_ai_rules_are_followed():
    body = """
Read our [rules on LLM use](docs/AI-GUIDELINES.md) and see https://tool.example.org/dev/#use-of-ai.
We reject [AI slop](https://en.wikipedia.org/wiki/AI_slop).
Our text was inspired by the [AI policy](https://other.test/ai-policy) of Other.
All contributors must follow the [Foundation AI policy](https://foundation.test/ai).

.. _AI rules: https://docs.example.org/rules/ai.html

[llm]: https://tool.example.org/llm-usage
"""
    assert policy_links(HERE, body, PLACE) == [
        "https://github.com/acme/tool/blob/HEAD/docs/AI-GUIDELINES.md",
        "https://tool.example.org/dev/",
        "https://foundation.test/ai",
        "https://docs.example.org/rules/ai.html",
        "https://tool.example.org/llm-usage",
    ]


def test_guides_on_the_projects_site_are_followed_but_not_its_contributor_list():
    body = """<a href="https://docs.example.org/contributing/">How to help</a>
<a href="https://docs.example.org/contributors.html">People</a>
<a href="https://github.com/acme/tool/graphs/contributors">Graph</a>
<a href="https://elsewhere.test/contributing/">Another project</a>
<a href="https://docs.example.org/apply.html">Guide for applicants</a>"""
    assert guide_links(HERE, body, PLACE) == ["https://docs.example.org/contributing/"]
    assert advice_links(HERE, body, PLACE) == []
    ideas = "https://tool.example.org/gsoc-2026.html"
    assert advice_links(ideas, body + '<a href="apply/">Proposal template</a>', PLACE) == [
        "https://docs.example.org/apply.html",
        "https://tool.example.org/apply/",
    ]


def test_a_page_can_be_about_gsoc_without_saying_so_in_its_address():
    ideas, body = "https://tool.example.org/projects.html", "[How to apply](https://tool.example.org/apply)"
    assert advice_links(ideas, body, PLACE) == []
    known = place_of("acme/tool", gsoc=[f"{ideas}#top"])
    assert advice_links(ideas, body, known) == ["https://tool.example.org/apply"]


def test_pages_of_single_ideas_are_not_advice_and_their_rules_are_not_the_projects():
    site = "https://tool.example.org/gsoc/2026"
    ideas = "".join(
        f"[An idea]({site}/proposal_{name}.html)\n" for name in ("Fast", "LLM-use", "Small", "Wide")
    )
    rest = f"[Guidelines]({site}/guidelines.html) [AI policy]({site}/ai-policy.html)"
    old = "".join(f"[Older](https://tool.example.org/gsoc/2025/{n})" for n in range(9))
    assert advice_links(f"{site}/index.html", ideas + rest + old, PLACE) == [
        f"{site}/guidelines.html",
        f"{site}/ai-policy.html",
    ]
    assert policy_links(f"{site}/index.html", ideas + rest, PLACE) == [f"{site}/ai-policy.html"]
    threads = "".join(f"[Idea](https://forum.example.org/t/gsoc-idea-{n}/{n})" for n in range(9))
    assert advice_links(f"{site}/index.html", threads, PLACE) == []
    both = "".join(
        f"[Idea](https://forum.example.org/t/gsoc-{y}-{n}/{n})" for y in (2025, 2026) for n in range(9)
    )
    assert advice_links("https://tool.example.org/gsoc/ideas", both, PLACE) == []
    few = "[Plans](https://tool.example.org/gsoc/2026/plans) [People](https://tool.example.org/gsoc/2026/people)"
    assert len(advice_links(f"{site}/index.html", few, PLACE)) == 2


def test_a_broken_address_is_skipped():
    assert policy_links(HERE, "[AI rules](http://[broken/ai-policy)", PLACE) == []


def test_letters_outside_ascii_are_encoded():
    assert policy_links(HERE, "[AI rules](https://docs.example.org/ai/r\u00e8gles)", PLACE) == [
        "https://docs.example.org/ai/r%C3%A8gles"
    ]


def test_issues_front_pages_and_blogs_are_not_rules():
    body = """[AI policy](https://github.com/acme/tool/issues/5) [LLM rules](https://github.com/acme/llm-rules)
[our LLM chat bot](https://tool.example.org/llm-bot) [AI usage in 2025](https://tool.example.org/blog/ai-usage)"""
    assert policy_links(HERE, body, PLACE) == []


def test_only_the_newest_year_of_yearly_pages_is_followed():
    body = """[2024](https://tool.example.org/gsoc-2024) [2027](https://tool.example.org/gsoc-2027)
[How to apply](https://tool.example.org/gsoc/apply)"""
    assert advice_links("https://tool.example.org/gsoc", body, PLACE) == [
        "https://tool.example.org/gsoc-2027",
        "https://tool.example.org/gsoc/apply",
    ]

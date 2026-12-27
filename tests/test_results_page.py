"""The results page and the README show what the result files hold."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

DOCS = Path(__file__).parents[1] / "docs"


def test_no_table_was_typed_by_hand():
    spec = importlib.util.spec_from_file_location("results_page", DOCS / "results_page.py")
    page = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(page)
    used = set()
    for path in page.PAGES:
        text = path.read_text(encoding="utf-8")
        used |= set(re.findall(r"<!-- table ([\w-]+) -->", text))
        assert page.rebuilt(path) == text
    assert used == set(page.TABLES)

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "import_founding", Path(__file__).parent.parent / "tools" / "import_founding.py"
)
founding = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(founding)


@pytest.fixture
def folder(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    metrics = {
        "generated_at_utc": "2026-12-25T21:57:06Z",
        "repositories": [
            {
                "repo": "Example/Tool",
                "stars": 5,
                "description": "x",
                "pull_requests": {"open_total": 3, "active_reviewers_on_external": [{"login": "someone"}]},
            }
        ],
    }
    (data / "iter1_github_metrics.json").write_text(json.dumps(metrics))
    row = {"repo": "Example/Tool (part)", **dict.fromkeys(founding.SCORES, 1)}
    (data / "final_scoring_matrix.json").write_text(json.dumps({"ranked_top_15": [row]}))
    return tmp_path


def test_founding_rows_are_unverified_and_hidden_by_default(store, folder):
    assert founding.import_founding(store, folder) == 3
    view = store.as_of("2026-12-26")
    assert view.select("founding.stars") == []
    [stars] = view.select("founding.stars", include_unverified=True)
    assert (stars.subject, stars.value, stars.status) == ("repo:github.com/example/tool", 5, "unverified")


def test_founding_import_drops_logins(store, folder):
    founding.import_founding(store, folder)
    assert "someone" not in "\n".join(store.connection.iterdump())


def test_non_github_hosts_keep_their_host():
    assert founding.subject_for("gitlab.com/nsnam/ns-3-dev") == "repo:gitlab.com/nsnam/ns-3-dev"

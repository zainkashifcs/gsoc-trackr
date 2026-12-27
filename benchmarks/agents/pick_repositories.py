"""Choose the repositories of task D1 by the rule in PROTOCOL.md section 8.

uv run python benchmarks/agents/pick_repositories.py --home RADAR_HOME
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import ledger  # noqa: E402
import run_mapping  # noqa: E402

from gsoc_trackr.repo.facts import RepoFacts, with_roots  # noqa: E402
from gsoc_trackr.services.context import Trackr  # noqa: E402

LANGUAGES = frozenset(["C", "C++", "Java", "Go", "Python", "Rust"])
MIN_PROJECTS = 3
MAX_KILOBYTES = 60 * 1024
COUNT = 3


def choose(repositories: Iterable[str], facts: Mapping[str, RepoFacts]) -> list[str]:
    """Lower-case names, one per project. Order is by hash, so nobody can pick favourites."""
    uses = Counter(repositories)
    fitting = [
        name
        for name, projects in uses.items()
        if projects >= MIN_PROJECTS
        and facts[name].language in LANGUAGES
        and facts[name].disk_kb < MAX_KILOBYTES
        and not facts[name].archived
    ]
    return sorted(fitting, key=lambda name: hashlib.sha256(name.encode()).hexdigest())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    trackr = Trackr(options.home)
    trackr.need_token("Following project links")
    pairs = run_mapping.archived_links(trackr)
    roots = with_roots(trackr.client, {name for _, name in pairs}, max_age=30 * 86400)
    facts = {f.name.lower(): f for f in roots.values() if f}
    linked = [f.name.lower() for _, name in pairs if (f := roots[name.lower()])]
    ranked = choose(linked, facts)
    result = {"fitting": len(ranked), "chosen": ranked[:COUNT], "next": ranked[COUNT : COUNT + 5]}
    sys.stdout.write(f"{ledger.record('d1-repositories', result)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

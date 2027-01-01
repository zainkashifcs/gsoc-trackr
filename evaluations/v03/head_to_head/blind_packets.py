"""Anonymize and shuffle multi-arm Phase M responses for strict blinded dual-judge evaluation."""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
ARM_FILES = {
    "unaided_sol": HERE / "arm_unaided.json",
    "v02_aided_sol": HERE / "arm_v02.json",
    "v03_aided_sol": HERE / "arm_v03.json",
    "competitor_git_into_gsoc": HERE / "arm_competitor.json",
}
PROFILES_FILE = HERE.parent / "profiles_24.json"
SEED = 20261231

_REDACT = [
    (re.compile(r"⟦data:\s*([^⟧]*)⟧"), r'"\1"'),
    (re.compile(r"\bgsoc[-_]trackr\b", re.I), "the research workflow"),
    (re.compile(r"\bgit[-_]into[-_]gsoc\b", re.I), "the directory"),
    (re.compile(r"\bcontrib[-_]scout\b", re.I), "the directory"),
    (re.compile(r"\[(?:verified free|unverified|BAN|WARN|OK|UNK)\]"), ""),
    (re.compile(r"\s*\[evidence\s+\d+\]", re.I), ""),
]


def _sanitize(text: str) -> str:
    cleaned = text
    for pattern, repl in _REDACT:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned.strip()


def main() -> int:
    loaded: dict[str, dict[str, Any]] = {}
    for arm_name, path in ARM_FILES.items():
        if not path.exists():
            print(f"MISSING arm file: {path}", file=sys.stderr)
            return 1
        loaded[arm_name] = json.loads(path.read_text(encoding="utf-8"))

    profiles_by_id = {
        p["id"]: p for p in json.loads(PROFILES_FILE.read_text(encoding="utf-8"))["profiles"]
    }
    common_ids = sorted(
        set.intersection(*(set(data["answers"].keys()) for data in loaded.values()))
    )
    if not common_ids:
        print("No overlapping profile IDs across arm files.", file=sys.stderr)
        return 1

    rng = random.Random(SEED)
    labels = ["Option A", "Option B", "Option C", "Option D"]
    sealed_key: dict[str, dict[str, str]] = {}
    packets: list[dict[str, Any]] = []

    for pid in common_ids:
        arm_names = list(ARM_FILES.keys())
        rng.shuffle(arm_names)
        mapping = dict(zip(labels, arm_names, strict=True))
        sealed_key[pid] = mapping
        pmeta = profiles_by_id.get(pid, {})
        options = {
            label: _sanitize(loaded[arm]["answers"][pid]["text"])
            for label, arm in mapping.items()
        }
        packets.append(
            {
                "profile_id": pid,
                "category": pmeta.get("category", "unknown"),
                "is_negative_case": bool(pmeta.get("is_negative_case", False)),
                "prompt": pmeta.get("prompt", ""),
                "expected_behavior": pmeta.get("expected_behavior", {}),
                "options": options,
            }
        )

    (HERE / "sealed_key.json").write_text(
        json.dumps({"seed": SEED, "profiles": sealed_key}, indent=2) + "\n", encoding="utf-8"
    )
    (HERE / "blinded_packets.json").write_text(
        json.dumps({"profiles": packets}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Blinded {len(packets)} profiles × {len(labels)} arms -> blinded_packets.json (key sealed).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

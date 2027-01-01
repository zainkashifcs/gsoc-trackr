"""Blind held-out evaluation of GSoC Trackr policy-rules/9 on fresh 12-org key v2 (and 16-org v1 comparison).

NEVER tune heuristics against either key. Evaluates AI policies and early-contact / entry-task
separately, reporting exact accuracy, rule precision/recall, coverage, abstentions, and harmful
false-permission counts.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from gsoc_trackr.net import FetchError
from gsoc_trackr.repo.policy_sources import METHOD as POLICY_METHOD
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.repositories import policy

HERE = Path(__file__).parent
AI_TOPICS = ("code", "pull_request_text", "proposal", "newcomer_issues", "disclosure")
ALL_TOPICS = (*AI_TOPICS, "early_contact", "entry_task")
RESTRICTIVE = frozenset({"banned", "restricted", "required"})
PERMISSIVE = frozenset({"allowed", "optional"})
ABSTAIN_LABELS = frozenset({"uncertain", "not judged"})


def _is_false_permission(key_label: str, pred_label: str) -> bool:
    return pred_label in PERMISSIVE and key_label in (RESTRICTIVE | {"not stated"})


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    abstained = sum(r["pred"] in ABSTAIN_LABELS for r in rows)
    answered = total - abstained
    exact = sum(r["agree"] for r in rows)
    false_perm = sum(r["false_permission"] for r in rows)
    tp = sum(r["key"] != "not stated" and r["pred"] not in ("not stated", *ABSTAIN_LABELS) for r in rows)
    fp = sum(r["key"] == "not stated" and r["pred"] not in ("not stated", *ABSTAIN_LABELS) for r in rows)
    fn = sum(r["key"] != "not stated" and r["pred"] in ("not stated", *ABSTAIN_LABELS) for r in rows)
    tp_exact = sum(r["agree"] and r["key"] != "not stated" for r in rows)
    stated_pred = tp + fp
    stated_key = tp + fn
    return {
        "cells": total,
        "exact_agree": exact,
        "accuracy": round(exact / total, 4) if total else 0.0,
        "accuracy_on_answered": round(exact / answered, 4) if answered else 0.0,
        "coverage": round(answered / total, 4) if total else 0.0,
        "abstentions": abstained,
        "abstention_rate": round(abstained / total, 4) if total else 0.0,
        "rule_detection_precision": round(tp / stated_pred, 4) if stated_pred else 0.0,
        "rule_detection_recall": round(tp / stated_key, 4) if stated_key else 0.0,
        "exact_label_precision_on_stated": round(tp_exact / stated_pred, 4) if stated_pred else 0.0,
        "exact_label_recall_on_stated": round(tp_exact / stated_key, 4) if stated_key else 0.0,
        "harmful_false_permissions": false_perm,
        "false_permission_rate": round(false_perm / total, 4) if total else 0.0,
    }


def evaluate(key_file: Path, home: Path, out_json: Path) -> dict[str, Any]:
    data = json.loads(key_file.read_text(encoding="utf-8"))
    projects = data["projects"]
    trackr = Trackr(home, auto_update=False)
    started = time.monotonic()
    rows: list[dict[str, Any]] = []
    per_project: dict[str, Any] = {}
    errors: list[dict[str, str]] = []
    try:
        for item in projects:
            repo = item["repo"]
            ideas = item.get("ideas_url")
            pages = [ideas] if ideas else []
            print(f"[{key_file.name}] Evaluating {item['organisation']} ({repo})...", flush=True)
            try:
                res = policy(trackr, repo, pages=pages)
            except (FetchError, Exception) as exc:
                errors.append({"repo": repo, "error": str(exc)})
                print(f"  ERROR: {exc}", flush=True)
                continue
            proj_rows = {}
            for topic in ALL_TOPICS:
                key_label = item["policies"][topic]["label"]
                pred_entry = res["topics"].get(topic, {"stance": "not stated", "quotes": []})
                pred_label = pred_entry["stance"]
                agree = pred_label == key_label
                fp = _is_false_permission(key_label, pred_label)
                rec = {
                    "repo": repo,
                    "organisation": item["organisation"],
                    "topic": topic,
                    "key": key_label,
                    "pred": pred_label,
                    "agree": agree,
                    "false_permission": fp,
                    "confidence": pred_entry.get("confidence"),
                    "quote_count": len(pred_entry.get("quotes", [])),
                    "first_quote": (pred_entry.get("quotes") or [{}])[0].get("quote", "")[:160],
                    "first_url": (pred_entry.get("quotes") or [{}])[0].get("url", ""),
                    "first_permalink": (pred_entry.get("quotes") or [{}])[0].get("permalink"),
                }
                rows.append(rec)
                proj_rows[topic] = rec
            per_project[repo] = {
                "organisation": item["organisation"],
                "pages_read": len(res.get("pages_read", [])),
                "topics": proj_rows,
            }
    finally:
        trackr.close()

    ai_rows = [r for r in rows if r["topic"] in AI_TOPICS]
    contact_rows = [r for r in rows if r["topic"] == "early_contact"]
    task_rows = [r for r in rows if r["topic"] == "entry_task"]
    result = {
        "method": POLICY_METHOD,
        "key_file": key_file.name,
        "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seconds": round(time.monotonic() - started, 1),
        "projects_evaluated": len(per_project),
        "projects_errored": errors,
        "overall": _metrics(rows),
        "ai_policies": _metrics(ai_rows),
        "early_contact": _metrics(contact_rows),
        "entry_task": _metrics(task_rows),
        "by_topic": {t: _metrics([r for r in rows if r["topic"] == t]) for t in ALL_TOPICS},
        "projects": per_project,
        "confusion": dict(Counter(f"{r['topic']}:{r['key']}->{r['pred']}" for r in rows if not r["agree"])),
    }
    out_json.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\n=== SUMMARY ({key_file.name} / {POLICY_METHOD}) ===", flush=True)
    for section in ("overall", "ai_policies", "early_contact", "entry_task"):
        m = result[section]
        print(
            f"{section:<15} acc={m['accuracy']:.1%} ({m['exact_agree']}/{m['cells']}) "
            f"cov={m['coverage']:.1%} abst={m['abstentions']} "
            f"prec={m['rule_detection_precision']:.1%} rec={m['rule_detection_recall']:.1%} "
            f"false_perm={m['harmful_false_permissions']}",
            flush=True,
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--key", type=Path, default=HERE / "policy_heldout_v2_key.json")
    parser.add_argument("--out", type=Path, default=HERE / "policy_v2_result.json")
    options = parser.parse_args()
    evaluate(options.key, options.home, options.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

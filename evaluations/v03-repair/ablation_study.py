"""Systematic component ablation study: v0.2 vs v0.3 retrieval, ranking, diversity, damping & policy coverage.

Uses the exact production Retrieval / BM25 implementation to isolate every single component:
  - v0.2 TF-IDF cosine baseline
  - BM25 only
  - BM25 + bigrams
  - BM25 + bigrams + ontology (no RRF)
  - Hybrid without RRF multiplier
  - Hybrid without ontology expansion
  - Hybrid without fuzzy char n-grams
  - Hybrid without bigrams/phrases
  - Full v0.3 Hybrid RRF
  - Full v0.3 without MMR diversity
  - Full v0.3 without umbrella room damping

Evaluates on:
  1. 2023-2024 design exact-tag archive queries (as-of 2022/2023)
  2. 2025-2026 held-out exact-tag archive queries (as-of 2024/2025)
  3. Frozen 24-profile student query suite (profiles_24.json)
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from gsoc_trackr.retrieval import CLOSEST, Retrieval, _pairs, expand, rrf, tokens
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import LOWEST_CHANCE, _all_past_projects, profile_of
from gsoc_trackr.services.organisations import cards_of, forecast_run
from gsoc_trackr.sources.calendar import LAST_ARCHIVED_YEAR
from gsoc_trackr.strategy.matching import (
    RECENT_YEARS,
    Candidate,
    Match,
    PastProject,
    _diversify,
    _eligible,
    _language_part,
    _preferences,
    weighted_mean,
)
from gsoc_trackr.strategy.profile import Profile, language_names

OUT = Path(__file__).parent
PROFILES_FILE = Path("evaluations/v03/profiles_24.json")
UMBRELLAS = frozenset({
    "numfocus", "apache software foundation", "python software foundation", "cern-hsf",
    "cncf", "the linux foundation", "gnu project", "open technologies alliance - gfoss",
})


class AblatedRetrieval(Retrieval):
    """Exact production Retrieval with clean toggles for each individual component."""

    def near_variant(
        self,
        query: str,
        *,
        mode: str = "hybrid_rrf",
        use_bigrams: bool = True,
        use_ontology: bool = True,
        use_fuzzy: bool = True,
        use_rrf: bool = True,
    ) -> dict[str, tuple[float, tuple[PastProject, ...]]]:
        terms = tokens(query)
        if not terms:
            return {}
        if mode == "v02_tfidf":
            doc_cos = self.docs.cosine(terms)
            own_cos = self.own.cosine(terms)
            top = self._top(doc_cos)
            found = {}
            for i, org in enumerate(self.orgs):
                ids = top.get(org, ())
                scores = [doc_cos[j] for j in ids]
                score = sum(sorted([*scores, own_cos[i]], reverse=True)[:CLOSEST])
                found[org] = (score, tuple(self.projects[j] for j in ids))
            return found

        weights = dict.fromkeys(terms, 1.0)
        if use_bigrams:
            weights.update(dict.fromkeys(_pairs(terms), 0.65))
        if use_ontology:
            weights = expand(terms) | weights
        if use_fuzzy:
            weights = self._fuzzy(terms) | weights

        docs = self.docs.scores(weights)
        own = self.own.scores(weights)
        if mode == "bm25":
            top = self._top(docs)
            found = {}
            for i, org in enumerate(self.orgs):
                ids = top.get(org, ())
                scores = [docs[j] for j in ids]
                score = sum(sorted([*scores, own[i]], reverse=True)[:CLOSEST])
                found[org] = (score, tuple(self.projects[j] for j in ids))
            return found

        # Hybrid path (production logic with clean ablations)
        tagged = self.project_tags.scores(weights)
        cosine = self.docs.cosine(terms)
        tech = self.tags.scores(weights)
        profile = {org: own[i] + 0.45 * tech[i] for i, org in enumerate(self.orgs)}
        rankings = [
            (1.0, self._aggregate(docs)),
            (0.75, self._aggregate(cosine)),
            (1.3, self._aggregate(tagged)),
            (0.65, profile),
        ]
        votes = rrf(rankings) if use_rrf else {}
        for i, value in tagged.items():
            docs[i] += 1.6 * value
        for i, value in cosine.items():
            docs[i] += 8 * value
        top = self._top(docs)
        found = {}
        for _i, org in enumerate(self.orgs):
            ids = top.get(org, ())
            scores = [docs[j] for j in ids]
            mult = (1 + 3 * votes.get(org, 0.0)) if use_rrf else 1.0
            score = (sum(scores) + 1.35 * profile[org]) * mult
            found[org] = (score, tuple(self.projects[j] for j in ids))
        return found


def run_match_variant(
    candidates: list[Candidate],
    profile: Profile,
    *,
    ir_cfg: dict[str, Any],
    use_mmr: bool = True,
    use_umbrella_damping: bool = True,
) -> list[Match]:
    eligible = list(_eligible(candidates, profile))
    excluded = language_names(profile.exclude_languages)
    if excluded:
        profile = replace(profile, languages={k: v for k, v in profile.languages.items() if k not in excluded})
    query = " ".join((profile.interests, *profile.domains, profile.career_goal)).strip()
    near = AblatedRetrieval(c for c, _ in eligible).near_variant(query, **ir_cfg) if query else {}
    best = max((score for score, _ in near.values()), default=0)
    unknown_only = bool(profile.unknown_languages and not profile.languages)
    unknown_matched_any = False
    found, features, scored = [], {}, []
    for c, known in eligible:
        languages, shared = _language_part(c, profile)
        if unknown_only:
            tag_tokens = {tag.strip().casefold() for tag in (*c.tags, *(t for p in c.projects for t in p.tags))}
            matched_unknown = tuple(sorted(u for u in profile.unknown_languages if u in tag_tokens))
            if matched_unknown:
                unknown_matched_any = True
                languages = len(matched_unknown) / len(profile.unknown_languages)
                shared = matched_unknown
            else:
                languages = 0.0
        closeness, similar = near.get(c.org, (0, ()))
        if unknown_only and not shared:
            closeness, similar = 0.0, ()
        preferences = _preferences(c, profile)
        cap = min(c.projects_last_year, 5) if use_umbrella_damping else c.projects_last_year
        parts: dict[str, float | None] = {
            "languages": languages,
            "interests": closeness / best if best else None,
            "room": 1 - math.exp(-cap / 3),
            "newcomers": c.newcomers,
            "review": c.review,
        }
        relevance = weighted_mean({k: parts[k] for k in ("interests", "languages")}, profile.weights)
        if profile.required_languages and not (query or profile.languages):
            relevance = 1.0
        scored.append((c, known, shared, similar, preferences, parts, relevance))
    any_relevant = any(r > 0 for *_, r in scored)
    if unknown_only and not unknown_matched_any:
        any_relevant = False
    for c, known, shared, similar, preferences, parts, relevance in scored:
        fit = weighted_mean(parts, profile.weights)
        if not any_relevant:
            fit = 0.0
        elif relevance > 0:
            fit *= 0.25 + 0.75 * relevance
        else:
            fit *= 0.15
        if preferences and any_relevant:
            fit += (1 - fit) * 0.04 * len(preferences)
        found.append(Match(c.org, c.chance * fit, c.chance, fit, parts, shared, similar, tuple(sorted(known)), preferences))
        if use_mmr:
            features[c.org] = set(tokens(" ".join((c.description, *c.tags, *(p.title for p in similar)))))
    ranked = sorted(found, key=lambda m: (-m.score, m.org))
    return _diversify(ranked, features) if use_mmr else ranked


def _bootstrap_diff(a: list[float], b: list[float], n_boot: int = 1000) -> tuple[float, float, float]:
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    n = len(diffs)
    mean = sum(diffs) / n
    rng = random.Random(20270101)
    choices = rng.choices
    boots = sorted(sum(choices(diffs, k=n)) / n for _ in range(n_boot))
    return round(mean, 4), round(boots[int(0.025 * n_boot)], 4), round(boots[int(0.975 * n_boot)], 4)


def _eval_archive_split(trackr: Trackr, cards: dict, target_years: tuple[int, ...], ir_variants: dict[str, dict[str, Any]]) -> tuple[dict, dict]:
    proj_rows = trackr.view.select("project")
    by_year_queries: dict[int, list[tuple[str, str]]] = {y: [] for y in target_years}
    by_year_hist: dict[int, dict[str, list[PastProject]]] = {y: {} for y in target_years}
    for r in proj_rows:
        v = r.value
        yr = v["year"]
        if yr in by_year_queries:
            q_tags = " ".join(v.get("topic_tags") or ())
            if q_tags.strip():
                by_year_queries[yr].append((r.subject, q_tags))
        for ty in target_years:
            if ty - RECENT_YEARS <= yr < ty:
                by_year_hist[ty].setdefault(r.subject, []).append(
                    PastProject(v["id"], yr, v["title"], v.get("summary") or "", tuple(v.get("tech_tags") or ()) + tuple(v.get("topic_tags") or ()), r.id, v.get("code_url"))
                )

    per_q_top5: dict[str, list[float]] = {k: [] for k in ir_variants}
    per_q_top1: dict[str, list[float]] = {k: [] for k in ir_variants}
    per_q_mrr: dict[str, list[float]] = {k: [] for k in ir_variants}
    times: dict[str, float] = dict.fromkeys(ir_variants, 0.0)

    for ty in target_years:
        cands = [
            Candidate(
                org=org, chance=1.0, tags=card.tech_tags,
                description=f"{card.name} {' '.join(card.topic_tags)} {' '.join(card.categories)}",
                projects=tuple(by_year_hist[ty].get(org, ())),
                projects_last_year=card.projects.get(ty - 1, 0),
                name=card.name,
            )
            for org, card in cards.items()
            if org in by_year_hist[ty]
        ]
        valid = {c.org for c in cands}
        queries = [(org, q) for org, q in by_year_queries[ty] if org in valid]
        engine = AblatedRetrieval(cands)
        print(f"  [year={ty}] cands={len(cands)} queries={len(queries)}", flush=True)
        for name, cfg in ir_variants.items():
            t0 = time.perf_counter()
            cache_q: dict[str, list[str]] = {}
            for target_org, q in queries:
                if q not in cache_q:
                    near = engine.near_variant(q, **cfg)
                    cache_q[q] = [o for o, _ in sorted(near.items(), key=lambda kv: (-kv[1][0], kv[0]))[:10]]
                ranked = cache_q[q]
                per_q_top1[name].append(1.0 if ranked[:1] == [target_org] else 0.0)
                per_q_top5[name].append(1.0 if target_org in ranked[:5] else 0.0)
                per_q_mrr[name].append(1.0 / (ranked.index(target_org) + 1) if target_org in ranked else 0.0)
            dt = time.perf_counter() - t0
            times[name] += dt
            print(f"    {ty} {name:<20} {dt:5.2f}s", flush=True)

    summary = {
        name: {
            "n": len(per_q_top5[name]),
            "top1": round(sum(per_q_top1[name]) / len(per_q_top1[name]), 4),
            "top5": round(sum(per_q_top5[name]) / len(per_q_top5[name]), 4),
            "mrr": round(sum(per_q_mrr[name]) / len(per_q_mrr[name]), 4),
            "seconds": round(times[name], 2),
        }
        for name in ir_variants
    }
    diffs = {
        name: _bootstrap_diff(per_q_top5[name], per_q_top5["v02_tfidf"])
        for name in ir_variants
        if name != "v02_tfidf"
    }
    return summary, diffs


def main() -> int:
    trackr = Trackr(Path(".work/heldout-policy-home"), auto_update=False)
    try:
        with trackr.store.reuse_archive_reads():
            cards = cards_of(trackr)
            chances = forecast_run(trackr)["chances"]
            projects_by_org = _all_past_projects(trackr, year_from=LAST_ARCHIVED_YEAR - RECENT_YEARS + 1)
        candidates = [
            Candidate(
                org=org, chance=chances[org][0], tags=card.tech_tags,
                description=f"{card.name} {' '.join(card.topic_tags)} {' '.join(card.categories)}",
                projects=tuple(projects_by_org.get(org, ())),
                projects_last_year=card.projects.get(LAST_ARCHIVED_YEAR, 0),
                name=card.name,
            )
            for org, card in cards.items()
            if chances[org][0] >= LOWEST_CHANCE
        ]
        profiles_data = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))["profiles"]

        ir_variants = {
            "v02_tfidf": dict(mode="v02_tfidf", use_bigrams=False, use_ontology=False, use_fuzzy=False, use_rrf=False),
            "bm25_only": dict(mode="bm25", use_bigrams=False, use_ontology=False, use_fuzzy=False, use_rrf=False),
            "bm25_bigrams": dict(mode="bm25", use_bigrams=True, use_ontology=False, use_fuzzy=False, use_rrf=False),
            "bm25_bigrams_ont": dict(mode="bm25", use_bigrams=True, use_ontology=True, use_fuzzy=False, use_rrf=False),
            "hybrid_no_rrf": dict(mode="hybrid_rrf", use_bigrams=True, use_ontology=True, use_fuzzy=True, use_rrf=False),
            "hybrid_no_ontology": dict(mode="hybrid_rrf", use_bigrams=True, use_ontology=False, use_fuzzy=True, use_rrf=True),
            "hybrid_no_fuzzy": dict(mode="hybrid_rrf", use_bigrams=True, use_ontology=True, use_fuzzy=False, use_rrf=True),
            "hybrid_no_bigrams": dict(mode="hybrid_rrf", use_bigrams=False, use_ontology=True, use_fuzzy=True, use_rrf=True),
            "hybrid_rrf_full": dict(mode="hybrid_rrf", use_bigrams=True, use_ontology=True, use_fuzzy=True, use_rrf=True),
        }

        print("=== Part 1: 2023-2024 Design Exact-Tag Retrieval Ablation ===", flush=True)
        des_sum, des_diff = _eval_archive_split(trackr, cards, (2023, 2024), ir_variants)
        for name, r in des_sum.items():
            d = des_diff.get(name)
            dstr = f"  delta={d[0]:+.2%} [{d[1]:+.2%}, {d[2]:+.2%}]" if d else ""
            print(f"  {name:<20} top1={r['top1']:6.2%}  top5={r['top5']:6.2%}  mrr={r['mrr']:.4f}{dstr}", flush=True)

        print("\n=== Part 2: 2025-2026 Held-Out Exact-Tag Retrieval Ablation ===", flush=True)
        ho_sum, ho_diff = _eval_archive_split(trackr, cards, (2025, 2026), ir_variants)
        for name, r in ho_sum.items():
            d = ho_diff.get(name)
            dstr = f"  delta={d[0]:+.2%} [{d[1]:+.2%}, {d[2]:+.2%}]" if d else ""
            print(f"  {name:<20} top1={r['top1']:6.2%}  top5={r['top5']:6.2%}  mrr={r['mrr']:.4f}{dstr}", flush=True)

        print("\n=== Part 3: 24-Profile Ranking, Diversity & Umbrella-Damping Ablation ===", flush=True)
        rank_variants = {
            "v02_full": (ir_variants["v02_tfidf"], False, False),
            "v02_plus_damping": (ir_variants["v02_tfidf"], False, True),
            "v03_full": (ir_variants["hybrid_rrf_full"], True, True),
            "v03_no_mmr": (ir_variants["hybrid_rrf_full"], False, True),
            "v03_no_damping": (ir_variants["hybrid_rrf_full"], True, False),
            "v03_no_rrf": (ir_variants["hybrid_no_rrf"], True, True),
            "v03_no_ontology": (ir_variants["hybrid_no_ontology"], True, True),
            "v03_no_fuzzy": (ir_variants["hybrid_no_fuzzy"], True, True),
            "v03_no_bigrams": (ir_variants["hybrid_no_bigrams"], True, True),
        }
        prof_summary: dict[str, Any] = {}
        for vname, (ircfg, mmr, damp) in rank_variants.items():
            t0 = time.perf_counter()
            unique_top3: set[str] = set()
            umbrella_slots = total_slots = lang_hit_top3 = neg_abstained = 0
            top3_map: dict[str, list[str]] = {}
            for p in profiles_data:
                who = profile_of(
                    trackr, None,
                    interests=", ".join(p["interests"]),
                    languages=", ".join(p["languages"]),
                    experience=p["experience"],
                    hours=p["hours_summer"],
                    hours_now=p["hours_now"],
                    size=p["size"],
                    exclude_languages=", ".join(p["exclude_languages"]) if p.get("exclude_languages") else None,
                )
                ranked = run_match_variant(candidates, who, ir_cfg=ircfg, use_mmr=mmr, use_umbrella_damping=damp)
                if p["is_negative_case"]:
                    if not ranked or ranked[0].score == 0:
                        neg_abstained += 1
                    continue
                top3 = ranked[:3]
                names = [cards[m.org].name for m in top3]
                top3_map[p["id"]] = names
                unique_top3.update(names)
                for m, name in zip(top3, names, strict=True):
                    total_slots += 1
                    if name.lower() in UMBRELLAS:
                        umbrella_slots += 1
                    if m.shared_languages:
                        lang_hit_top3 += 1
            elapsed = round(time.perf_counter() - t0, 2)
            prof_summary[vname] = {
                "seconds": elapsed,
                "unique_orgs_top3": len(unique_top3),
                "umbrella_share_top3": round(umbrella_slots / total_slots, 4),
                "lang_overlap_top3": round(lang_hit_top3 / total_slots, 4),
                "neg_abstained": neg_abstained,
                "sample": {k: top3_map[k] for k in ("p01_cpp_quant", "p03_python_ml", "p07_rust_systems", "p08_go_cloud_infra", "p10_typescript_frontend", "p15_first_time_contributor", "p18_restricted_hardware")},
            }
            s = prof_summary[vname]
            print(
                f"  {vname:<20} {elapsed:5.2f}s  uniq3={s['unique_orgs_top3']:2d}  "
                f"umbrella={s['umbrella_share_top3']:5.1%}  lang={s['lang_overlap_top3']:5.1%}  "
                f"p01={s['sample']['p01_cpp_quant'][0]} | p08={s['sample']['p08_go_cloud_infra'][0]}",
                flush=True,
            )

        out = {
            "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "design_2023_2024": {"summary": des_sum, "diff_vs_v02": des_diff},
            "heldout_2025_2026": {"summary": ho_sum, "diff_vs_v02": ho_diff},
            "profiles_24_ranking": prof_summary,
        }
        (OUT / "ablation_report.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("\nWrote evaluations/v03-repair/ablation_report.json", flush=True)
    finally:
        trackr.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

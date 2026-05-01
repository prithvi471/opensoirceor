"""
Aegis PM — Eval Runner
pm-ai-engine/eval/runner.py

Runs the PRD analyzer against all 50 fixtures. Reports:

  - per-fixture pass/fail (score within expected band ± tolerance)
  - per-band summary (incomplete/poor/weak/.../exceptional)
  - reproducibility: each fixture scored twice, variance reported
  - dimension calibration: must_flag dims should score < 50%, must_pass >= 70%
  - profile detection accuracy (where expected_profile is set)

Usage:
    # With LLM (real eval, requires API key)
    python -m eval.runner

    # Without LLM (structural-scan-only — sanity check fixtures parse)
    python -m eval.runner --scan-only

    # Subset
    python -m eval.runner --max 10
"""

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import asdict
from datetime import datetime
from typing import Optional

# Make repo root importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eval.fixtures import build_fixtures, Fixture     # noqa: E402
from engine.module3_analyzer.prd_analyzer import PRDAnalyzer, structural_scan, BANDS  # noqa: E402

# Tolerance: how far outside expected band we still accept (LLM noise allowance)
SCORE_TOLERANCE = 5

# Dimension thresholds for must_flag / must_pass
DIM_FLAG_BELOW = 50.0
DIM_PASS_AT = 70.0


def _band_for_score(score: int) -> str:
    for lo, hi, lbl, _ in BANDS:
        if lo <= score <= hi:
            return lbl.lower()
    return "unknown"


def _within_band(score: int, fx: Fixture) -> bool:
    return (fx.expected_min - SCORE_TOLERANCE) <= score <= (fx.expected_max + SCORE_TOLERANCE)


def _dim_score_pct(result: dict, key: str) -> Optional[float]:
    for d in result.get("dimensions", []):
        if d.get("key") == key:
            return float(d.get("percentage", 0.0))
    return None


def run_one(analyzer: PRDAnalyzer, fx: Fixture, mode: str) -> dict:
    """Score one fixture. mode in {'scan', 'llm', 'rules_only'}."""
    started = time.time()
    if mode == "scan":
        result = analyzer.scan(fx.text)
        score = result.get("completeness", 0)
        result_dict = {
            "total_score": score,
            "rating": _band_for_score(score),
            "dimensions": [],
            "mode": "scan",
        }
    else:
        result_dict = analyzer.analyze(
            fx.text,
            customer_profile=fx.customer_profile or None,
            mode=mode,  # 'llm' or 'rules_only'
        )

    score = result_dict.get("total_score", 0)
    band_actual = (result_dict.get("rating") or _band_for_score(score)).lower()

    # Dimension calibration
    flagged_correctly = []
    flagged_missed = []
    for k in fx.must_flag_dimensions:
        pct = _dim_score_pct(result_dict, k)
        if pct is None:
            continue
        if pct < DIM_FLAG_BELOW:
            flagged_correctly.append(k)
        else:
            flagged_missed.append((k, pct))

    passed_correctly = []
    passed_missed = []
    for k in fx.must_pass_dimensions:
        pct = _dim_score_pct(result_dict, k)
        if pct is None:
            continue
        if pct >= DIM_PASS_AT:
            passed_correctly.append(k)
        else:
            passed_missed.append((k, pct))

    profile_ok = True
    if fx.expected_profile:
        actual_profile = result_dict.get("customer_profile") or ""
        profile_ok = actual_profile == fx.expected_profile

    band_ok = _within_band(score, fx)

    return {
        "fixture_id": fx.fixture_id,
        "anchor_id": fx.anchor_id,
        "variant": fx.variant,
        "expected_band": fx.band,
        "expected_min": fx.expected_min,
        "expected_max": fx.expected_max,
        "score": score,
        "band_actual": band_actual,
        "band_ok": band_ok,
        "profile_ok": profile_ok,
        "expected_profile": fx.expected_profile,
        "actual_profile": result_dict.get("customer_profile"),
        "flagged_correctly": flagged_correctly,
        "flagged_missed": flagged_missed,
        "passed_correctly": passed_correctly,
        "passed_missed": passed_missed,
        "duration_s": round(time.time() - started, 2),
        "mode": result_dict.get("mode", "unknown"),
    }


def reproducibility_check(analyzer: PRDAnalyzer, fixtures, mode: str, n: int = 5) -> dict:
    """Score the first N fixtures twice and measure variance."""
    deltas = []
    pairs = []
    for fx in fixtures[:n]:
        r1 = run_one(analyzer, fx, mode)
        r2 = run_one(analyzer, fx, mode)
        delta = abs(r1["score"] - r2["score"])
        deltas.append(delta)
        pairs.append({
            "fixture_id": fx.fixture_id,
            "score1": r1["score"], "score2": r2["score"], "delta": delta,
        })
    return {
        "n": n,
        "max_delta": max(deltas) if deltas else 0,
        "mean_delta": round(statistics.mean(deltas), 2) if deltas else 0,
        "stdev_delta": round(statistics.stdev(deltas), 2) if len(deltas) > 1 else 0,
        "pairs": pairs,
    }


def summarize(results: list) -> dict:
    by_band = {}
    for r in results:
        b = r["expected_band"]
        by_band.setdefault(b, {"total": 0, "band_ok": 0, "scores": []})
        by_band[b]["total"] += 1
        by_band[b]["band_ok"] += 1 if r["band_ok"] else 0
        by_band[b]["scores"].append(r["score"])
    for b, agg in by_band.items():
        agg["pass_rate"] = round(agg["band_ok"] / agg["total"], 2)
        agg["mean_score"] = round(statistics.mean(agg["scores"]), 1)

    flagged_misses = sum(len(r["flagged_missed"]) for r in results)
    passed_misses = sum(len(r["passed_missed"]) for r in results)
    profile_misses = sum(0 if r["profile_ok"] else 1 for r in results)

    overall = {
        "total": len(results),
        "band_ok": sum(1 for r in results if r["band_ok"]),
        "profile_ok": sum(1 for r in results if r["profile_ok"]),
        "dim_flag_correct": sum(len(r["flagged_correctly"]) for r in results),
        "dim_flag_missed": flagged_misses,
        "dim_pass_correct": sum(len(r["passed_correctly"]) for r in results),
        "dim_pass_missed": passed_misses,
        "profile_misses": profile_misses,
        "by_band": by_band,
    }
    overall["band_pass_rate"] = round(overall["band_ok"] / max(overall["total"], 1), 2)
    return overall


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["scan", "llm", "rules_only"], default="llm",
                    help="scan = regex completeness only; llm = full LLM analysis; "
                         "rules_only = deterministic regex+heuristic scorer (no LLM, free path)")
    ap.add_argument("--scan-only", action="store_true",
                    help="(legacy alias for --mode scan)")
    ap.add_argument("--max", type=int, default=None, help="Run only the first N fixtures.")
    ap.add_argument("--repro", type=int, default=5,
                    help="Run reproducibility check on first N fixtures (0 to skip).")
    ap.add_argument("--output", default="eval/results.json", help="Where to write results.")
    args = ap.parse_args()

    if args.scan_only:
        args.mode = "scan"

    fixtures = build_fixtures()
    if args.max:
        fixtures = fixtures[: args.max]
    print(f"📋 Eval set: {len(fixtures)} fixtures")

    # Build analyzer
    mode = args.mode
    eval_provider = None
    eval_model = None
    if mode == "scan":
        analyzer = PRDAnalyzer(knowledge_base=None, llm_client=None)
        print("⚙️  Mode: structural scan only (no LLM)")
        eval_provider, eval_model = "scan", "regex_only"
    elif mode == "rules_only":
        analyzer = PRDAnalyzer(knowledge_base=None, llm_client=None)
        print("⚙️  Mode: rules-only (regex + heuristics, no LLM, no API calls)")
        eval_provider, eval_model = "rules_only", "regex+heuristics_v1"
    else:  # llm
        try:
            from engine.llm_client import create_llm_client
            # Allow model + provider override for free-tier rate-limit dodging
            # AEGIS_MODEL=llama-3.1-8b-instant   → use Groq's smaller model (different TPD pool)
            # AEGIS_PROVIDER=openrouter          → force OpenRouter primary even when GROQ_API_KEY is set
            model_override = os.environ.get("AEGIS_MODEL")
            provider_override = os.environ.get("AEGIS_PROVIDER")
            kw = {}
            if provider_override:
                kw["provider"] = provider_override
            if model_override:
                kw["model"] = model_override
            llm = create_llm_client(**kw)
            analyzer = PRDAnalyzer(knowledge_base=None, llm_client=llm)
            info = llm.get_info()
            eval_provider, eval_model = info.get("provider"), info.get("model")
            print(f"⚙️  Mode: LLM analysis ({eval_provider}/{eval_model})")
            if not info["available"]:
                print("⚠️  LLM client unavailable; falling back to rules_only.")
                mode = "rules_only"
                eval_provider, eval_model = "rules_only", "regex+heuristics_v1"
        except Exception as e:
            print(f"⚠️  Could not init LLM ({e}); falling back to rules_only.")
            analyzer = PRDAnalyzer(knowledge_base=None, llm_client=None)
            mode = "rules_only"
            eval_provider, eval_model = "rules_only", "regex+heuristics_v1"

    # Run
    print(f"\n🔍 Scoring {len(fixtures)} fixtures...")
    started = time.time()
    results = []
    for i, fx in enumerate(fixtures, 1):
        try:
            r = run_one(analyzer, fx, mode)
        except Exception as e:
            r = {
                "fixture_id": fx.fixture_id, "error": str(e), "score": 0,
                "expected_band": fx.band, "expected_min": fx.expected_min,
                "expected_max": fx.expected_max, "band_ok": False,
                "profile_ok": False, "flagged_correctly": [],
                "flagged_missed": [], "passed_correctly": [], "passed_missed": [],
                "duration_s": 0, "mode": "error",
            }
        results.append(r)
        marker = "✓" if r.get("band_ok") else "✗"
        print(f"  [{i:>2}/{len(fixtures)}] {marker} {r['fixture_id']:40s} "
              f"score={r['score']:>3} expected={r['expected_min']}-{r['expected_max']}")
    duration = round(time.time() - started, 1)

    # Summary
    summary = summarize(results)

    # Reproducibility (only meaningful for LLM mode — rules_only is deterministic by construction)
    repro = None
    if args.repro and mode == "llm":
        print(f"\n🔁 Reproducibility check ({args.repro} fixtures, scored twice)...")
        repro = reproducibility_check(analyzer, fixtures, mode, n=args.repro)
        print(f"  max delta: {repro['max_delta']} | mean: {repro['mean_delta']} | stdev: {repro['stdev_delta']}")

    # Report
    print("\n" + "=" * 60)
    print("EVAL SUMMARY")
    print("=" * 60)
    print(f"Total: {summary['total']}  |  band_ok: {summary['band_ok']}  "
          f"({summary['band_pass_rate']:.0%})")
    print(f"Duration: {duration}s")
    print(f"\nBy band:")
    for b, agg in summary["by_band"].items():
        print(f"  {b:<14s}  {agg['band_ok']:>2}/{agg['total']:<2}  "
              f"({agg['pass_rate']:.0%})  mean_score={agg['mean_score']}")
    print(f"\nDimension calibration:")
    print(f"  must_flag correct: {summary['dim_flag_correct']}  "
          f"missed: {summary['dim_flag_missed']}")
    print(f"  must_pass correct: {summary['dim_pass_correct']}  "
          f"missed: {summary['dim_pass_missed']}")
    print(f"  profile detection misses: {summary['profile_misses']}")

    # Persist
    out = {
        "ran_at": datetime.utcnow().isoformat() + "Z",
        "duration_s": duration,
        "mode": mode,
        "provider": eval_provider,
        "model": eval_model,
        "summary": summary,
        "reproducibility": repro,
        "results": results,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=str)
    print(f"\n💾 Wrote: {args.output}")


if __name__ == "__main__":
    main()

"""
Aegis PM — Eval Leaderboard
pm-ai-engine/eval/leaderboard.py

Reads results from up to three eval modes and produces:
  1. A per-fixture side-by-side table (cloud_llm / local_llama / rules_only)
  2. A summary table (mean score, pass rate, cost, latency per mode)

This is the artifact CHECKLIST 1.4 + 2.4 ask for: "Users see the tradeoff
explicitly." Run after each mode's eval completes.

Usage:
    # After running:
    #   python -m eval.runner --mode llm       (writes eval/results.json)
    #   python -m eval.runner --mode rules_only --output eval/results_rules.json
    #   AEGIS_LOCAL_BASE_URL=... python -m eval.runner --mode llm --output eval/results_local.json
    python -m eval.leaderboard

    # Or specify paths:
    python -m eval.leaderboard --cloud eval/results.json --local eval/results_local.json --rules eval/results_rules.json

    # Write the markdown to a file (e.g. for the leaderboard page in Week 2.4):
    python -m eval.leaderboard --output LEADERBOARD.md
"""

import argparse
import json
import os
import sys
from typing import Optional


def _load(path: str) -> Optional[dict]:
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _index_by_fixture(results: dict) -> dict:
    """Map fixture_id -> result dict."""
    if not results:
        return {}
    return {r.get("fixture_id"): r for r in results.get("results", [])}


def _fmt_score(r: Optional[dict]) -> str:
    if not r:
        return "  - "
    s = r.get("score", "?")
    ok = "✓" if r.get("band_ok") else "✗"
    return f"{ok} {s:>3}"


def per_fixture_table(cloud, local, rules) -> str:
    """One row per fixture, columns = expected band, cloud, local, rules."""
    cloud_idx = _index_by_fixture(cloud)
    local_idx = _index_by_fixture(local)
    rules_idx = _index_by_fixture(rules)

    # Use whichever set of fixtures is most complete as the row spine
    primary = cloud_idx or rules_idx or local_idx
    if not primary:
        return "(no results loaded)"

    lines = ["| Fixture | Expected | Cloud (LLM) | Local (Llama) | Rules-only |",
             "|---|---|---|---|---|"]
    for fid, ref in primary.items():
        exp = f"{ref.get('expected_min')}-{ref.get('expected_max')}"
        c = _fmt_score(cloud_idx.get(fid))
        l = _fmt_score(local_idx.get(fid))
        rl = _fmt_score(rules_idx.get(fid))
        lines.append(f"| `{fid}` | {exp} | {c} | {l} | {rl} |")
    return "\n".join(lines)


def _agg(results: Optional[dict], mode_label: str) -> dict:
    if not results:
        return {
            "mode": mode_label, "n": 0, "pass_rate": None,
            "mean_score": None, "duration_s": None, "cost_per_eval": "—",
        }
    summary = results.get("summary", {})
    res_list = results.get("results", [])
    scores = [r.get("score", 0) for r in res_list]
    mean = round(sum(scores) / len(scores), 1) if scores else None
    return {
        "mode": mode_label,
        "n": summary.get("total", len(res_list)),
        "pass_rate": summary.get("band_pass_rate"),
        "mean_score": mean,
        "duration_s": results.get("duration_s"),
        "cost_per_eval": _cost_label(results.get("provider")),
    }


def _cost_label(provider: Optional[str]) -> str:
    """Rough $/eval estimate for the leaderboard (CHECKLIST 2.4 column).

    Honest order-of-magnitude estimates, not measured. Update when demo is metered.
    """
    if not provider:
        return "—"
    p = provider.lower()
    if p in ("groq", "openrouter", "gemini"):
        return "$0.00 (cloud free tier)"
    if p == "ollama":
        return "$0.00 (your hardware)"
    if p in ("rules_only", "scan"):
        return "$0.00 (no API call)"
    if p == "openai":
        return "~$0.15 (gpt-4o-mini)"
    if p == "anthropic":
        return "~$1.50 (claude sonnet)"
    return f"? ({p})"


def _label_from_results(results: Optional[dict], fallback: str) -> str:
    """Build a human-readable label from the results envelope."""
    if not results:
        return fallback
    p = results.get("provider")
    m = results.get("model")
    if not p:
        return fallback
    p_pretty = {
        "rules_only": "Rules-only",
        "scan": "Structural-scan",
        "ollama": "Local (Ollama)",
        "groq": "Cloud (Groq)",
        "openrouter": "Cloud (OpenRouter)",
        "gemini": "Cloud (Gemini)",
        "openai": "Cloud (OpenAI)",
        "anthropic": "Cloud (Anthropic)",
    }.get(p.lower(), p)
    return f"{p_pretty} — `{m}`" if m else p_pretty


def summary_table(cloud, local, rules,
                  cloud_label: str, local_label: str, rules_label: str) -> str:
    rows = [
        _agg(cloud, cloud_label),
        _agg(local, local_label),
        _agg(rules, rules_label),
    ]
    lines = ["| Mode | Pass rate | Mean score | Latency (50 fixtures) | Cost / eval |",
             "|---|---|---|---|---|"]
    for r in rows:
        if r["n"] == 0:
            lines.append(f"| {r['mode']} | — | — | — | {r['cost_per_eval']} |  *(not run)*")
            continue
        pr = f"{r['pass_rate']:.0%}" if r["pass_rate"] is not None else "—"
        ms = f"{r['mean_score']}" if r["mean_score"] is not None else "—"
        dur = f"{r['duration_s']}s" if r["duration_s"] is not None else "—"
        per = f"({round(r['duration_s']/r['n'], 1)}s/fixture)" if r["duration_s"] and r["n"] else ""
        lines.append(f"| {r['mode']} | **{pr}** | {ms}/100 | {dur} {per} | {r['cost_per_eval']} |")
    return "\n".join(lines)


def detect_cloud_label(cloud: Optional[dict]) -> str:
    """Inspect the cloud results envelope for the provider/model label."""
    return _label_from_results(cloud, "Cloud (LLM)")


def main():
    ap = argparse.ArgumentParser(description="Render the Aegis eval leaderboard.")
    ap.add_argument("--cloud", default="eval/results.json",
                    help="Path to cloud-LLM eval results.")
    ap.add_argument("--local", default="eval/results_local.json",
                    help="Path to local-Llama (Ollama) eval results.")
    ap.add_argument("--rules", default="eval/results_rules.json",
                    help="Path to rules-only eval results.")
    ap.add_argument("--output", default=None,
                    help="Write the markdown to this file. Default: stdout.")
    args = ap.parse_args()

    cloud = _load(args.cloud)
    local = _load(args.local)
    rules = _load(args.rules)

    # Build labels from each results envelope (provider/model recorded by runner)
    cloud_label = _label_from_results(cloud, "Cloud (LLM)")
    local_label = _label_from_results(local, "Local (Ollama llama3.1:8b)")
    rules_label = _label_from_results(rules, "Rules-only (regex+heuristic)")

    out = []
    out.append("# Aegis PM — Eval Leaderboard")
    out.append("")
    out.append(f"Generated from: `{args.cloud}`, `{args.local}`, `{args.rules}`")
    if cloud:
        out.append(f"Cloud eval ran at: {cloud.get('ran_at', '?')}")
    if local:
        out.append(f"Local eval ran at: {local.get('ran_at', '?')}")
    if rules:
        out.append(f"Rules-only eval ran at: {rules.get('ran_at', '?')}")
    out.append("")
    out.append("## Summary")
    out.append("")
    out.append(summary_table(cloud, local, rules, cloud_label, local_label, rules_label))
    out.append("")
    out.append("## Per-fixture comparison")
    out.append("")
    out.append("`✓` = score within expected band ±5; `✗` = outside band; `-` = mode not run.")
    out.append("")
    out.append(per_fixture_table(cloud, local, rules))

    rendered = "\n".join(out)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(rendered + "\n")
        print(f"Wrote leaderboard to {args.output}", file=sys.stderr)
    else:
        print(rendered)


if __name__ == "__main__":
    main()

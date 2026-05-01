# Aegis PM — Eval Harness

This is the evaluation set for the **PRD Analyzer** (Module 3). It is the
single artifact that protects us against silent regressions when prompts
or models change.

## What's here

| File | Purpose |
|---|---|
| `anchors.py` | 10 hand-crafted PRDs spanning the six quality bands. Each declares an expected score range and per-dimension expectations. |
| `fixtures.py` | Multiplies anchors into **50 fixtures** by applying surface-form perturbations that preserve content. |
| `runner.py` | Runs all 50 fixtures through the live analyzer, scores them, checks band membership, dimension calibration, profile detection, and reproducibility. Writes JSON results. |
| `test_eval.py` | pytest entrypoint — runs in CI without an API key (structural-scan path only). Catches regressions in the rule-based layer. |

## How to run

**No-API CI check (deterministic, instant):**
```
pytest eval/test_eval.py -v
```

**Full LLM eval (requires API key):**
```
export OPENAI_API_KEY=sk-...     # or ANTHROPIC_API_KEY
python -m eval.runner
```

**Subset / quick smoke:**
```
python -m eval.runner --max 10 --repro 0
```

## Interpreting results

`runner.py` prints a summary like:
```
EVAL SUMMARY
============================================================
Total: 50  |  band_ok: 43  (86%)
Duration: 187.4s

By band:
  incomplete      5/5  (100%)  mean_score=12.4
  poor            8/10 (80%)   mean_score=33.1
  weak            5/5  (100%)  mean_score=46.8
  ...
```

**Acceptance threshold for ship:**
- Overall band_ok ≥ 80%
- Reproducibility max-delta ≤ 8 points (LLM noise allowance)
- Profile detection accuracy = 100% on fixtures that declare `expected_profile`
- Zero `dim_pass_missed` for `must_pass_dimensions`

## When to update

| Change | Action |
|---|---|
| Prompt edit in `prd_analyzer.py` | Run full eval; commit new `results.json`; require band_ok ≥ baseline |
| Model upgrade (e.g. claude-sonnet-4 → 5) | Run full eval; lock in new baseline if no regressions |
| New customer profile | Add a profile-tagged anchor; rebuild fixtures |
| User reports a misscore | Add a fixture that captures it; expect it to fail; fix prompt; expect it to pass |

## Cost

Each LLM run on 50 fixtures + reproducibility uses ~250k tokens.
At gpt-4o-mini that's ~$0.15. At claude-sonnet-4 that's ~$1.50.
Cheap enough to run on every prompt change.

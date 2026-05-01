<!--
Thanks for the contribution! Please fill in the sections below.
Aegis ships behind an eval gate — PRs that touch the analyzer or scorer must
include the band_pass_rate delta. PRs without it cannot be merged.
-->

## What this PR does

<!-- One or two sentences. The reader should understand the change in 10 seconds. -->

## Why

<!-- The motivation. Link an issue (#NN) if applicable. -->

## Type of change

- [ ] Bug fix (non-breaking change which fixes an issue)
- [ ] New fixture for the eval set
- [ ] Score correction on an existing fixture (with `eval/anchors.py` update)
- [ ] Rule-based scorer improvement (heuristic / regex / weight tuning)
- [ ] LLM prompt change (analyzer or generator)
- [ ] New LLM provider integration
- [ ] Documentation only
- [ ] Refactor (no behavior change)
- [ ] Other (explain below)

## Eval impact (REQUIRED for analyzer/scorer changes)

<!--
For any change that touches engine/module3_analyzer/, engine/module2_generator/,
eval/anchors.py, eval/fixtures.py, or analyzer prompts: paste the eval delta
below. Without this, we cannot evaluate the PR.

Run before:
  git checkout main
  python -m eval.runner --mode rules_only --output /tmp/before_rules.json
  python -m eval.runner --mode llm        --output /tmp/before_llm.json    # optional, costs API quota

Run after (on this branch):
  python -m eval.runner --mode rules_only --output /tmp/after_rules.json
  python -m eval.runner --mode llm        --output /tmp/after_llm.json     # optional

Compare:
  python -m eval.leaderboard --rules /tmp/before_rules.json --output /tmp/before.md
  python -m eval.leaderboard --rules /tmp/after_rules.json  --output /tmp/after.md
-->

| Mode | Before (band_pass_rate) | After (band_pass_rate) | Delta |
|---|---|---|---|
| Rules-only | __% (__/50) | __% (__/50) | __ |
| Local Llama (Ollama) | __% (__/50) | __% (__/50) | __ |
| Cloud LLM (Groq / OpenRouter) | __% (__/50) | __% (__/50) | __ |

**Fixtures that newly pass / newly fail:**
<!-- e.g. "A03_weak_basic_structure.v3 now passes (61 → 53). No new failures." -->

**If band_pass_rate dropped on any mode, explain why this is acceptable:**
<!-- e.g. "Rules-only dropped 2 points but rules now correctly flag a known
real-world failure mode (see issue #42). Net: 1 fewer pass on the eval, 1 more
fixture catches a real bug." -->

## Checklist

- [ ] I've read [CONTRIBUTING.md](../CONTRIBUTING.md)
- [ ] My change passes `pytest tests/ eval/test_eval.py`
- [ ] If I changed prompts or scoring, I've included the eval delta above
- [ ] If I added a fixture, I've also documented why the existing scorer mis-scored it
- [ ] I have NOT committed `.env`, `aegis_audit.jsonl`, API keys, or any other secrets
- [ ] I have NOT included real customer data, MNPI, or PII in fixtures or test data
- [ ] My commits have clear messages; the PR title states the change in one line

## Optional: anything else reviewers should know

<!-- Edge cases, future work, things you considered but didn't do. -->

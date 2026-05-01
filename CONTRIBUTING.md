# Contributing to Aegis PM

Thanks for thinking about contributing. This is a small project with a
strong opinion: **we ship behind an eval gate.** Every change to the
analyzer is measured against a published 50-fixture eval set, and we do
not merge regressions without a written reason.

That makes contributing here a bit different from a typical PM tool. The
goal is the eval-driven discipline. If that appeals to you, read on.

---

## How you can help — in priority order

### 1. Submit a fixture (highest leverage)

The eval set is the moat. If you see Aegis score a real PRD wrong, **add
that PRD as a fixture**. This is the single most valuable contribution
you can make.

**How to submit a fixture:**

1. Open an issue using the **"Fixture submission"** template.
2. Paste the PRD text (sanitize first — see [SECURITY.md](SECURITY.md)).
3. State the **expected score band** (incomplete / poor / weak / adequate / strong / exceptional) and *why*.
4. State the **score Aegis actually gave** in each available mode.

We'll either:
- Add it to [`eval/anchors.py`](eval/anchors.py) and tune the scorer to match,
- Or close with reasoning — which is itself useful documentation.

### 2. Report a score correction

You disagree with a score Aegis gave on one of the existing 50 fixtures?
Open an issue using the **"Score correction"** template. Include:

- The fixture ID (e.g. `A05_strong_evidence_backed.v0`)
- Your proposed expected band, with reasoning
- Whether you've seen this pattern in real PRDs

### 3. Improve the rule-based scorer

The rules-only path lives in [`engine/module3_analyzer/`](engine/module3_analyzer/).
If you can find a heuristic that improves pass rate on a fixture without
breaking others, send a PR. Acceptance criteria:

- Rule-based pass rate **does not regress** vs the baseline in [`eval/results_rules.json`](eval/results_rules.json)
- At least one previously-failing fixture now passes
- The change is testable and has a brief comment explaining the heuristic

### 4. Translate a PRD template

The corpus in [`data/pm_knowledge/`](data/pm_knowledge/) is currently
English-only. If you can contribute a PRD template + agile-scrum
material in another language with comparable rigor, open an issue first
to discuss scoping.

### 5. Code improvements (lowest priority for now)

We're early. Prefer small, surgical changes over big rewrites. If the
PR touches the analyzer, **run the eval and include the results.json
delta in your PR description.** Without that, we can't merge.

---

## Local development

```bash
# Clone
git clone https://github.com/prithvi471/opensoirceor.git
cd opensoirceor

# Install
pip install -r requirements.txt

# Run the deterministic, no-API-key path
python -m eval.runner --mode rules_only --max 5

# Run all the unit tests (no API key needed)
pytest tests/ eval/test_eval.py -v

# Run the full eval (no API key needed if --mode rules_only)
python -m eval.runner --mode rules_only
python -m eval.leaderboard      # render LEADERBOARD.md
```

If you want to run the LLM path, see [BUDGET.md](BUDGET.md) for the
free-tier setup (Groq + Gemini, no credit card).

---

## Pull request checklist

Before opening a PR, please confirm:

- [ ] I've run `pytest tests/ eval/test_eval.py` and all tests pass.
- [ ] If my change touches the analyzer or scorer, I've run `python -m eval.runner --mode rules_only` and noted the band_pass_rate delta in the PR description.
- [ ] If my change adds a new fixture, I've also documented why the existing scorer mis-scored it.
- [ ] I haven't committed `.env`, `*.jsonl` audit logs, or any API keys.
- [ ] My commit messages are clear; the PR title states the change in one line.

---

## What we will not merge

We're keeping the project narrow on purpose. The following will be
declined with thanks:

- **Modules 4–7 productionalization.** Task breakdown / assignment / resource planning / sprint tracking are intentionally frozen. Their `EXPERIMENTAL.md` files explain why.
- **New LLM provider integrations** beyond what's already in [`engine/llm_client.py`](engine/llm_client.py), unless the provider is unique (e.g. fundamentally different cost structure, regulatory positioning, or open-weights deployment story).
- **UI / web framework / dashboard work** on the core repo. The hosted demo lives elsewhere.
- **Scope expansion** — a "PM platform," roadmapping, feature prioritization, customer feedback aggregation. Aegis does one thing.

---

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).
Be kind, be specific, be useful.

---

## Questions

Open a discussion on GitHub. We try to respond within a week.

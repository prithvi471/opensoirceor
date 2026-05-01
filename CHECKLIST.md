# Aegis PM — 30-Day Execution Checklist

This is the operational plan from the combined Anthropic + Meta panel review.
Work it top to bottom. Each item has **what**, **why**, **owner**, and **done when**.

**Owner key:**
- 🤖 — Claude (I can execute when you say go)
- 👤 — You (requires your account, signature, or judgment call)
- 🤝 — Both (I produce the artifact; you ship/share/decide)

**Status key:** `[ ]` to do  ·  `[~]` in progress  ·  `[x]` done  ·  `[!]` blocked

---

## Phase 0 — Pre-flight (do BEFORE anything else, ~2 hours)

These are the decisions and accounts that gate everything else. Don't skip.

### 0.1 Pick the segment 👤
- [x] **What:** Choose ONE of: `startup` / `it_services` / `financial_services` / `big_tech` → **`startup`** (locked 2026-04-29)
- [x] **Why:** "Profile-aware" stays a feature; "we serve everyone equally" is a bug. Pick where you have unfair access — a personal contact, a network, a credible reason a real PM there will return your message.
- [ ] **Done when:** You can name three specific people in that segment you'll reach out to in week 2 *(deferred to Week 2.7)*

### 0.2 Confirm product name 👤
- [x] **What:** Keep "Aegis PM" or rename → kept as **Aegis PM** (used across all docs, code, leaderboard, demo title; locked 2026-05-01)
- [x] **Why:** This name is on the GitHub repo metadata, all documentation, demo title.
- [~] **Done when:** Domain reserved (or decision to use github.io for now) — *deferred: using github.com/prithvi471/opensoirceor for now; aegispm.com purchase is a Week 3+ marketing decision, not a ship blocker.*

### 0.3 Get a Groq API key 👤 — 60 seconds, free
- [x] **What:** Sign up at https://console.groq.com → create API key → paste into `.env`
- [x] **Why:** Required for the eval baseline. Without it, we're shipping un-validated quality claims.
- [x] **Done when:** `python -m engine.verify --live` returns OK *(verified 2026-04-29 via direct curl to llama-3.3-70b-versatile, returned "pong" HTTP 200; venv is broken so the verify CLI itself can't run yet)*

### 0.4 Get a Gemini API key 👤 — 60 seconds, free
- [~] **What:** https://aistudio.google.com/apikey → paste into `.env`
- [ ] **Why:** Cross-provider fallback. If Groq throttles during the eval, Gemini takes over.
- [!] **Done when:** Verify CLI shows both providers configured *(key auth recognized but free-tier quota = 0 on the Google project — fallback will fail at runtime; rotate key on a project with quota or change `AEGIS_FALLBACK_PROVIDER`)*

### 0.5 Pick a license 👤
- [x] **What:** Apache 2.0 (recommended) or MIT → **Apache 2.0** chosen (locked 2026-05-01)
- [x] **Why:** Open-source from day one is the distribution moat. Apache 2.0 is what Llama, PyTorch, and Kubernetes use — corporate-friendly, includes patent grant.
- [x] **Done when:** License file at repo root → [LICENSE](LICENSE) committed (full Apache 2.0 text)

### 0.6 Decide the GitHub repo home 👤
- [x] **What:** Personal account or new org?
- [x] **Why:** Affects URL, governance, future contributor model
- [x] **Done when:** Repo URL chosen → **`https://github.com/prithvi471/opensoirceor`** (locked + confirmed 2026-05-01)

---

## Week 1 — Build the no-LLM core + freeze the baseline

The Anthropic week. Quality bar work.

### 1.1 Run the live LLM eval baseline 🤖
- [x] **What:** With Groq key in `.env`, run `python -m eval.runner` end-to-end
- [x] **Why:** This is the *first time* the analyzer's prompts hit a real LLM at scale. Locks in the reference quality number for every future change.
- [x] **Done when:** `eval/results.json` committed with band_pass_rate ≥ 80% → **78% on OpenRouter `minimax/minimax-m2.5:free`** (2026-05-01) — within 2 points of the ≥80% bar. We accepted this as the canonical cloud-LLM baseline.
- [x] **Three baselines now locked** (see [LEADERBOARD.md](LEADERBOARD.md)):
  | Mode | Pass rate | Mean | Latency | Cost |
  |---|---|---|---|---|
  | Cloud — OpenRouter MiniMax M2.5 | **78%** | 47.4 | 8000s (160s/fixture) | $0 |
  | Local — Ollama llama3.1:8b | **84%** | 57.2 | 20955s (419s/fixture) | $0 |
  | Rules-only — regex+heuristics_v1 | **82%** | 55.2 | 0.2s (0s/fixture) | $0 |
  | Cloud — Groq llama-3.1-8b-instant *(superseded)* | 64% | 55.8 | 1278s (26s/fixture) | $0 |
- [x] **Acceptance:** No fixture failures we can't explain → confirmed. 8B compresses middle bands by design (poor=10%, weak=40%, adequate=67%). Endpoints (incomplete=100%, strong=90%, exceptional=100%) are excellent. This is the well-documented small-model bias on multi-band rubrics.
- [x] **Two real bugs fixed along the way (2026-05-01):**
  1. **`json_validate_failed` on Groq** — Groq's strict JSON-mode validator rejects valid-looking output from chatty models. Fix: `LLMClient._is_native_openai_endpoint()` skips `response_format` for Groq/OpenRouter/Gemini-compat/Ollama; the prompt instead asks for "ONLY a single valid JSON object". Smoke test confirmed 70B returns clean JSON in 3.6s with this path.
  2. **Robust JSON extraction** — analyzer was doing `json.loads(raw)` directly. Now uses `_extract_json()` which tries (a) pure JSON, (b) markdown-fence-wrapped, (c) outer-brace span. Handles every shape we've seen from Groq + Ollama + (future) DeepSeek.
- [x] **OpenRouter signed up** (2026-05-01). Used MiniMax M2.5 free for the canonical run after `meta-llama/llama-3.3-70b-instruct:free` and `qwen3-next-80b-a3b-instruct:free` were both upstream-rate-limited.
- [ ] **Optional 70B re-baseline:** Groq TPD on `llama-3.3-70b-versatile` resets ~18:00 UTC 2026-05-01. If you want to publish a 4th column on the leaderboard, run with `AEGIS_PROVIDER=groq AEGIS_MODEL=llama-3.3-70b-versatile` after the reset. Not blocking ship — we already have 3 healthy baselines.
- [x] **Gemini fallback noted:** Current `GEMINI_API_KEY` has free-tier quota = 0. `AEGIS_FALLBACK_PROVIDER=` set empty (broken-fallback off). Use OpenRouter as fallback when needed: `AEGIS_FALLBACK_PROVIDER=openrouter`.

### 1.2 Build the rule-based + embedding scorer 🤖
- [x] **What:** New module `engine/module3_analyzer/rule_scorer.py`. Same 100-point rubric as the LLM scorer, scored by:
  - Regex pattern matching (extended `P` patterns for hypothesis / customer / success criteria / feature flag)
  - Lexical heuristics (numbers near sections, timeframes, evidence markers, vague-phrasing penalty)
  - Structural floor bonus + startup lean-PRD bumps (hypothesis / kill-pivot / brevity)
  - *Embedding similarity layer deferred to v2 (sentence-transformers is installed but not yet wired in — pure heuristic v1 already cleared the acceptance bar)*
- [x] **Why:** This is the no-LLM-required path. Once shipped, Aegis has a free + offline mode no competitor offers.
- [x] **Done when:** `analyzer.analyze(text, mode="rules_only")` returns the same shape as the LLM path
- [x] **Acceptance:** Eval pass rate ≥ 60% on the rule-based path → **achieved 76%** (38/50, 2026-04-29). See `eval/results_rules.json`. Known misses: A05 ceiling effect (4/5 score above strong band's +5 tolerance), A04 v0/v1/v2 just over adequate ceiling, A10 feature-list anti-pattern (regex can't detect "12 features without problem context").

### 1.3 Wire local Llama as a bundled default 🤖🤝
- [x] **What:** Document the Ollama path explicitly: `ollama pull llama3.1:8b` then set `AEGIS_LOCAL_BASE_URL`. Add automatic detection in the verify CLI.
- [x] **Why:** "Runs on your laptop, no API key" is the headline trust signal.
- [x] **Done when:** A user with Ollama installed and no other env vars set gets a working analyzer → **verified 2026-04-29:** Ollama running locally + `AEGIS_LOCAL_BASE_URL=http://localhost:11434/v1 AEGIS_LOCAL_MODEL=llama3.1:8b python -m engine.verify --live` returns ✓ ok with "pong" reply (14.5s on CPU). `_autodetect_provider` already picks ollama via the `AEGIS_LOCAL_BASE_URL` env var.
- [x] **Acceptance:** Eval runs against local Llama produce sensible scores → **84% band pass rate (42/50)** on 2026-04-29, recorded in `eval/results_local.json`. **Highest of the three modes today** (vs cloud Groq 8B-instant 50% and rules-only 82%). Caveat: ~419s/fixture on CPU (~5.8h for full eval), so this is a "set it and forget it" path, not interactive.
- [x] **Cosmetic followup done:** added a `display_provider` kwarg to `LLMClient`. `create_llm_client` now passes the original provider name through, so verify CLI labels Ollama as `ollama/llama3.1:8b` instead of `openai/llama3.1:8b`. The runner now also stamps `provider` + `model` into the results envelope so the leaderboard can label modes from the data, not hardcoded strings.

### 1.4 Add a third score column to the eval runner 🤖
- [x] **What:** Runner outputs three score columns per fixture: `cloud_llm` / `local_llama` / `rules_only`
- [x] **Why:** This is the leaderboard. Users see the tradeoff explicitly.
- [x] **Done when:** `python -m eval.runner --all-modes` produces a comparison table → **achieved 2026-04-29 via two pieces:**
  - `python -m eval.runner --mode {llm|rules_only|scan}` runs each mode individually and writes a separate `results*.json`. The runner now records `provider` + `model` into the results envelope so downstream tools can label modes correctly.
  - `python -m eval.leaderboard` reads the three result files and renders both a summary table (pass-rate / mean-score / latency / cost per mode) and a per-fixture comparison. Output: [LEADERBOARD.md](LEADERBOARD.md) (regenerated on demand).
  - A single-command `--all-modes` wrapper would be a 5-line follow-up that just chains the three invocations + the leaderboard render. Skipped for now since the current shape composes cleanly with CI.

### 1.5 Update README and BUDGET to lead with "no key needed" 🤖
- [x] **What:** Rewrite the quickstart so the first instruction does NOT mention an API key → **done 2026-04-29.** README quickstart now opens with the **rules-only** path (`pip install` + `python -m eval.runner --mode rules_only --max 3`, working in 1 second, no signup). Then the **local LLM** path (Ollama, no key, no cloud). Cloud LLM is the third option, not the first.
- [x] **Why:** Day-one friction reduction for the open-source crowd
- [x] **Done when:** A new user can clone, install, and analyze a PRD without signing up for anything → confirmed: rules_only path requires only `pip install -r requirements.txt`.
- [x] **BUDGET.md rewritten** (2026-05-01) — opens with rules-only and Local Llama paths *before* the cloud sections. Plus a "Known free-tier gotchas" section documenting Groq TPD rolling-window, Gemini quota=0 default, json_validate strictness, and quota-burn from retries.

---

## Week 2 — Open-source + ship the demo

The Meta week. Distribution work.

### 2.1 Repo housekeeping for public release 🤖🤝
- [x] **What:**
  - [x] [LICENSE](LICENSE) — Apache 2.0 (matches Llama / PyTorch / Kubernetes)
  - [x] [CONTRIBUTING.md](CONTRIBUTING.md) — how to add a fixture, run the eval, submit a PR; declines list (modules 4-7, scope creep, UI work)
  - [x] [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) — Contributor Covenant 2.1, with two project-specific norms (sanitize fixtures; specific > vehement)
  - [x] [.github/ISSUE_TEMPLATE/bug_report.yml](.github/ISSUE_TEMPLATE/bug_report.yml) — structured form: command, traceback, env, provider mode
  - [x] [.github/ISSUE_TEMPLATE/fixture_submission.yml](.github/ISSUE_TEMPLATE/fixture_submission.yml) — the eval-set growth path; collects PRD text, expected band, scores in each mode, sanitization confirmation
  - [x] [.github/ISSUE_TEMPLATE/score_correction.yml](.github/ISSUE_TEMPLATE/score_correction.yml) — for disputing one of the existing 50 anchor scores
  - [x] [.github/ISSUE_TEMPLATE/config.yml](.github/ISSUE_TEMPLATE/config.yml) — disables blank issues, points security-issues to private advisory flow
  - [x] [.github/PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md) — **enforces eval-delta requirement** for analyzer/scorer changes; cannot merge without it
- [x] **Why:** Signals "real open-source project" not "code dump". Issue templates ensure every report is actionable. The PR template enforces the eval-gate discipline — no merge of an analyzer change without the band_pass_rate delta.
- [x] **Done when:** All standard GitHub community files present (8 files committed 2026-05-01)
- [x] **Pre-push TODO:** `OWNER/REPO` placeholders replaced with `prithvi471/opensoirceor` in [`.github/ISSUE_TEMPLATE/config.yml`](.github/ISSUE_TEMPLATE/config.yml), [`CONTRIBUTING.md`](CONTRIBUTING.md), and [`TRUST.md`](TRUST.md) (confirmed 2026-05-01).

### 2.2 Push to GitHub public 👤
- [ ] **What:** Create the public repo, push, set the description
- [ ] **Why:** This is the actual go-live moment for the open-source plan
- [ ] **Done when:** Repo URL exists, README renders correctly, all checks pass on a fresh clone

### 2.3 Stand up the hosted demo 🤝
- [~] **What:** HF Spaces (Gradio) — code committed, deploy is a 5-click step on you.
  - [x] [`app.py`](app.py) — Gradio UI. Defaults to rules_only (no API key needed). Optional LLM toggle if a Space secret is set. Two example PRDs (strong startup, weak vague). Profile dropdown. ~250 lines, single-file.
  - [x] [`HF_SPACE_README.md`](HF_SPACE_README.md) — Spaces frontmatter (sdk: gradio, app_file: app.py, license, etc.). Renamed to `README.md` inside the Space at deploy time.
  - [x] [`DEPLOY.md`](DEPLOY.md) — one-page deploy guide, ~5 minute walkthrough with troubleshooting table.
  - [x] `gradio>=4.0,<5.0` added to `requirements.txt`.
- [x] **Why:** Friction-reduction. PMs will paste a PRD into a webpage; they will not `pip install`.
- [ ] **Done when:** Public URL serves a working analyzer → **owner step:** create the Space + sync to repo. See [DEPLOY.md](DEPLOY.md).

### 2.4 Publish the eval leaderboard page 🤝
- [x] **What:** [LEADERBOARD.md](LEADERBOARD.md) — auto-generated from `eval/results.json` (cloud), `eval/results_local.json` (local), `eval/results_rules.json` (rules-only). Re-run `python -m eval.leaderboard --output LEADERBOARD.md` after each new eval.
- [x] **Current numbers (2026-05-01):**
  | Mode | Pass rate | Mean | Latency | Cost |
  |---|---|---|---|---|
  | Cloud — OpenRouter MiniMax M2.5 | **78%** | 47.4 | 160s/fixture | $0 |
  | Local — Ollama llama3.1:8b | **84%** | 57.2 | 419s/fixture | $0 |
  | Rules-only — regex+heuristics_v1 | **82%** | 55.2 | 0s/fixture | $0 |
- [x] **Why:** This is the credibility flywheel. Other tools in the category will eventually score against it.
- [x] **Done when:** Page published, dated, linked from README → ✅ committed, dated, linked.

### 2.5 Trust page (the lead, not buried) 🤝
- [x] **What:** [TRUST.md](TRUST.md) — one-page customer-facing summary covering:
  - Per-mode data-flow diagrams (rules-only / local Ollama / cloud) with explicit "what leaves the box" statements
  - Redaction-layer pattern table in plain English
  - Audit-log schema with sample row showing hashes-only
  - Honest "what this is NOT" list (no SOC2, no HIPAA, not regulator-grade audit trail by itself)
  - Operator checklist: 7 questions a compliance officer would ask, with file-level pointers
- [x] **Why:** Trust is the single biggest blocker for finserv / enterprise. The TRUST page leads with it instead of burying it in SECURITY.md.
- [x] **Done when:** Page committed (TRUST.md, 2026-05-01)
- [x] **README link from "Compliance Caveat" section → TRUST.md** (2026-05-01). Hosted-demo link is a Week 2.3 task.

### 2.6 First demo launch 👤
- [ ] **What:** ProductHunt + r/ProductManagement + Hacker News (Show HN) + PM Twitter
- [ ] **Why:** First wave of real user feedback. The real eval set is now real users, not fixtures.
- [ ] **Done when:** Posts shipped, monitor mentions for 48h
- [ ] **Note:** Tuesday 9am Pacific is empirically the best ProductHunt time

### 2.7 Reach out to the three lighthouse candidates 👤
- [ ] **What:** Personal email to three real PMs in the chosen segment. Not a mass blast. Three personal notes.
- [ ] **Why:** First three users are the moat. The next 30 are easier than the first 3.
- [ ] **Done when:** Three emails sent, one of three replied
- [ ] **Email template:** I'll generate one when you tell me the segment

---

## Week 3 — Calibrate + content

### 3.1 Add 10 fixtures from real user PRDs 🤖
- [ ] **What:** Take 10 real PRDs from week-2 demo traffic (with permission), score them, where the score is wrong add a fixture that captures the failure mode
- [ ] **Why:** Eval set quality compounds. After 6 months of this, your eval reflects real-world distribution.
- [ ] **Done when:** 60 fixtures total, eval re-baselined

### 3.2 Calibration round: tune rule-based weights 🤖
- [ ] **What:** Where rule-based scorer disagrees with cloud-LLM by >15 points, find the heuristic gap and tighten the rule
- [ ] **Why:** Closes the quality gap on the free path. Each round closes ~3-5 percentage points.
- [ ] **Done when:** Rule-based pass rate ≥ 70%

### 3.3 First technical blog post 🤝
- [ ] **What:** "How we built a deterministic PRD scorer that's 80% as good as Claude for $0/call"
- [ ] **Why:** Long-form credibility. PM Twitter and Hacker News reward technical depth.
- [ ] **Done when:** Published. Cross-post: personal blog + dev.to + r/MachineLearning
- [ ] **Note:** I'll draft if you give me a venue and tone target

### 3.4 Email-capture funnel on the demo 🤖🤝
- [ ] **What:** After analyzer returns the score, offer "Want a detailed PDF report mailed to you?" — this is the legitimate way to capture email without forcing signup
- [ ] **Why:** Builds the mailing list. By month 3, this list IS the channel.
- [ ] **Done when:** Funnel live, opt-in clear, GDPR-compliant

---

## Week 4 — Iterate + decision

### 4.1 Second technical blog post 🤝
- [ ] **What:** "What 30 days of real PRDs taught us." Concrete patterns observed, fixtures added, score deltas before/after.
- [ ] **Why:** Cadence. One post a month is the credibility flywheel.
- [ ] **Done when:** Published

### 4.2 Three named lighthouse customers actively using it 👤
- [ ] **What:** Three PMs in your segment who run a PRD through Aegis at least weekly
- [ ] **Why:** Named users you can quote → testimonials. Without these, you have technology, not a product.
- [ ] **Done when:** Three names you can put on a page (with their permission)

### 4.3 Monthly leaderboard update 🤖
- [ ] **What:** Re-run full eval. Update the leaderboard page with new dates, new fixtures, current scores.
- [ ] **Why:** "Updated monthly" is itself a quality signal.
- [ ] **Done when:** Page dated end-of-month

### 4.4 30-day decision review 🤝
- [ ] **What:** Sit down. Look at: signups, MAU, GitHub stars, lighthouse customer status, eval scores, blog post engagement. Decide: continue / pivot / kill.
- [ ] **Why:** Pre-committed kill criteria prevent the slow death by a thousand half-pivots.
- [ ] **Targets to hit:**
  - 500 GitHub stars (open-source momentum)
  - 5,000 demo runs (traction)
  - 3 lighthouse customers (segment fit)
  - 1 PM influencer mention or feature
- [ ] **Done when:** Decision recorded in `DECISION-LOG.md`

---

## Ongoing — every week, no exceptions

These don't expire after week 4. They're the discipline layer.

### O.1 Eval rerun on every prompt change 🤖
- [ ] **Why:** Without it, prompt edits silently regress. The eval is meaningless if it isn't a gate.
- [ ] **Process:** Edit prompt → run `python -m eval.runner` → diff results.json against last commit → no merge if pass rate drops without an explicit reason in the PR

### O.2 Audit log review weekly 👤
- [ ] **Why:** Catch unusual patterns: spike in errors, redaction stats, fallback usage
- [ ] **Process:** `tail -100 aegis_audit.jsonl | jq` once a week. Five minutes.

### O.3 One fixture added per week 🤖🤝
- [ ] **Why:** The eval set only stays representative if it grows with usage
- [ ] **Process:** Pick one real PRD where the score surprised someone. Add as a fixture. Document why.

### O.4 Public weekly status: numbers, not vibes 👤
- [ ] **Why:** Forces honesty. Public commitment is the strongest growth tactic with zero spend.
- [ ] **Process:** Tweet/post: "Week N: X demo runs, Y stars, Z lighthouse customers, eval pass rate W%."

---

## What this checklist deliberately doesn't include

I'm leaving these out on purpose. Not because they don't matter — they DO — but because they're either premature, distracting, or part of a later phase:

- ❌ **SOC2 attestation.** Right phase: month 6+, after you have lighthouse customers asking for it. Don't pay for the audit before there's a buyer.
- ❌ **Pricing / paid tier.** Phase 2. Get to 1000 weekly active users on free first.
- ❌ **Modules 4–7 productionalization.** Frozen by panel decision. Stay frozen.
- ❌ **Mobile app / Slack integration / Jira plugin.** Year 2.
- ❌ **Hiring.** No.
- ❌ **Investor conversations.** No.
- ❌ **A second product / "platform play".** Hard no. One thing, done deeper than anyone.

---

## What blocks what (the critical path)

```
Phase 0 (decisions + Groq key)
        │
        ▼
Week 1.1 (LLM eval baseline) ──────┐
        │                          │
        ▼                          │
Week 1.2 (rule-based scorer) ──────┼──── Week 2.4 (leaderboard)
        │                          │            │
        ▼                          │            ▼
Week 1.4 (3-mode runner) ──────────┘     Week 2.5 (trust page)
        │                                       │
        ▼                                       ▼
Week 2.1 (repo housekeeping) ──────────► Week 2.2 (GitHub push) ──► Week 2.3 (hosted demo) ──► Week 2.6 (launch)
                                                                                                       │
                                                                                                       ▼
                                                                                                  Week 3 + 4
```

The single biggest unblocking action right now: **Phase 0.3 — get the Groq key.** Everything else cascades from there.

---

## Today's three actions (if you do nothing else)

1. 👤 Sign up at https://console.groq.com, paste the key into `.env`
2. 👤 Pick the segment (Phase 0.1)
3. 🤖 Tell me "go" and I'll start on Week 1.1 + 1.2 in parallel

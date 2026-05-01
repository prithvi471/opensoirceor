# Running Aegis For Free

**Aegis runs without any API key at all.** Two no-key paths ship by
default; the cloud paths are optional and only there for users who want
the highest analysis quality.

| Path | Cost | Setup time | Eval pass rate (50 fixtures) |
|---|---|---|---|
| **Rules-only** (regex + heuristics, deterministic) | **$0** | `pip install` only | **82%** |
| **Local Llama** (Ollama, runs on your laptop) | **$0** | Install Ollama + `ollama pull llama3.1:8b` | **84%** |
| Cloud LLM (Groq + Gemini free tiers) | $0 | Two free signups, no card | varies — see [LEADERBOARD.md](LEADERBOARD.md) |

You can ship the entire product without anyone ever signing up for
anything. The cloud path is the third option, not the first. The rest
of this file walks through each option in order of friction.

---

## Path 1 — Rules-only (no install, no key, no model download)

Runs in milliseconds. Deterministic — same PRD always scores the same.

```bash
pip install -r requirements.txt
python -m eval.runner --mode rules_only --max 5     # smoke test on 5 fixtures
```

Trade-off: this path scores roughly 5–10 points more conservatively than
the LLM path on adequate-and-up PRDs (it's good at identifying weak
PRDs, more cautious about calling something "exceptional"). For most use
cases, that's a feature, not a bug.

---

## Path 2 — Local Llama (no API key, no cloud)

Best quality you can get without sending data to a cloud. Sets up in ~10
minutes and runs forever, free.

```bash
# 1. Install Ollama from https://ollama.com  (Mac/Linux/Windows)
# 2. Pull the model:
ollama pull llama3.1:8b

# 3. Tell Aegis where to find it:
echo "AEGIS_LOCAL_BASE_URL=http://localhost:11434/v1" >> .env
echo "AEGIS_LOCAL_MODEL=llama3.1:8b" >> .env

# 4. Run:
python -m engine.verify --live    # confirms the local endpoint responds
python -m eval.runner --mode llm  # ~7 minutes per fixture on CPU
```

Trade-off: ~5–7 minutes per fixture on CPU (faster on GPU). Use this for
batch / overnight evaluation, not for interactive scoring. For
interactive use, the rules-only path is the better default.

For finserv / regulated customers: this is the path that lets you tell
your compliance team "no PRD content ever leaves the building."

---

## Path 3 — Cloud LLM (Groq + Gemini free tiers, no card)

The richest analysis. Use only if your data-handling policy permits
sending PRD content to a third-party LLM provider.

### TL;DR — 3 minutes to a working setup

```bash
# 1. Sign up for Groq    → https://console.groq.com               (Google login OK)
# 2. Sign up for Gemini  → https://aistudio.google.com/apikey     (Google login OK)

# 3. Copy the .env template:
cp .env.example .env

# 4. Open .env and paste both keys in:
#    GROQ_API_KEY=gsk_xxxxxxxxxxxx
#    GEMINI_API_KEY=AIza-xxxxxxxxxxxx
#    AEGIS_FALLBACK_PROVIDER=gemini   ← already set in template
#    AEGIS_REDACT=1                    ← turn on if handling sensitive PRDs

# 5. Verify (no network call):
python -m engine.verify

# 6. Optional — confirm the keys actually work with one tiny round-trip:
python -m engine.verify --live

# 7. Run the eval:
python -m eval.runner
```

That's it. Total cost: $0. No credit card on file with any provider.

The `.env` file is gitignored — your keys never go to git. Aegis auto-loads
it on import, so any script that does `from engine.something import ...` sees
your keys without you having to `source` anything.

---

## Why this pair

| | **Groq** (primary) | **Gemini** (fallback) |
|---|---|---|
| Cost | Free tier, no card | Free tier, no card |
| Rate limit (free) | ~30 req/min, ~14k/day | ~60 req/min on Flash |
| Speed | Sub-second responses | ~1-3s |
| Default model | `llama-3.3-70b-versatile` | `gemini-2.0-flash` |
| Quality for our 100-pt rubric | Strong — comparable to gpt-4o-mini | Strong — Gemini scores well on structured tasks |
| What can go wrong | Free-tier rate limit during a heavy eval | Per-minute throttle on bursts |
| What the other covers | Gemini takes over | Groq takes over |

**Why not just one provider?** Free tiers throttle. The 50-fixture eval is
~60 calls in a few minutes — close to Groq's free-tier per-minute ceiling.
Without a fallback, half your eval might fail with 429s. With the pair,
the second provider absorbs the overflow automatically.

---

## What the chain looks like

When the analyzer makes one LLM call:

```
1. Groq is tried.        ─► success?  done.
2. else Gemini is tried. ─► success?  done. (audit row marks fallback_path="cloud")
3. else local Ollama.    ─► success?  done. (audit row marks fallback_path="local")
4. else error.                          (audit row marks outcome="all_failed")
```

Every attempt and outcome is captured in [aegis_audit.jsonl](SECURITY.md#audit-log)
so you can see, after the fact, how often the fallback fired.

---

## Setup steps in detail

### Groq (primary)

1. Go to https://console.groq.com.
2. Log in (Google / GitHub fine).
3. **API Keys** → **Create API Key** → copy the `gsk_…` value.
4. ```bash
   export GROQ_API_KEY=gsk_xxxxxxxxxxxx
   ```

Free-tier quotas are listed at https://console.groq.com/settings/billing —
they're generous and don't require any payment method.

### Gemini (fallback)

1. Go to https://aistudio.google.com/apikey.
2. **Create API Key** → copy the `AIza…` value.
3. ```bash
   export GEMINI_API_KEY=AIza-xxxxxxxxxxxx
   export AEGIS_FALLBACK_PROVIDER=gemini
   ```

Free-tier limits: 60 req/min on Flash. Token quota is large.
Aegis hits Gemini through Google's
[OpenAI-compatible endpoint](https://ai.google.dev/gemini-api/docs/openai)
— no extra config needed.

### Verify

```
$ python -m engine.verify
Aegis PM — Provider Setup Check
==================================================
  Primary:    ✓ Groq — FREE — Llama 3.3 70B, ~30 req/min, no card
              model=llama-3.3-70b-versatile
              endpoint=https://api.groq.com/openai/v1
  Fallback:   ✓ gemini (cloud)
  Local:      — none
  Redaction:  ✓ on
  Audit log:  ./aegis_audit.jsonl
==================================================
```

The exit code is `0` if everything's clean, `1` if no provider is
configured, `2` if the optional `--live` round-trip fails. Use that in CI:

```bash
python -m engine.verify || { echo "Aegis setup is broken"; exit 1; }
```

---

## Recommended client onboarding flow

For your end-customers, ship them this three-step setup:

> 1. Sign up at https://console.groq.com and https://aistudio.google.com/apikey.
>    Both are free, both take 60 seconds, neither asks for a credit card.
> 2. Copy the template and paste your keys:
>    ```bash
>    cp .env.example .env
>    # open .env and replace the empty values with your real keys
>    ```
> 3. Run `python -m engine.verify --live` to confirm the round-trip works.
>
> No credit cards. No bills. Total time: under five minutes.

The `.env` file is local to their machine, gitignored, and never leaves their
environment. They can rotate keys at any time by editing the file.

---

## Other free / paid options

These exist and work — but they're not the recommended path:

| Provider | When to use it |
|---|---|
| **OpenRouter** (free models) | If Groq + Gemini both throttle and you want a third cloud cushion |
| **Ollama** (local) | If your data residency forbids any cloud LLM call (regulated industries) |
| **OpenAI** ($0.15/eval) | If you want a paid baseline to compare quality against the free tiers |
| **Anthropic** ($1.50/eval) | If quality matters more than cost — Claude is the strongest baseline |
| **Azure OpenAI** | If your organization has an existing Azure contract |

All of them have env-var detection in `create_llm_client()`. Set the env
var, and Aegis picks them up. See [engine/llm_client.py](engine/llm_client.py)
for the full list.

---

## Cost reality check

For one full eval (50 fixtures + 5-fixture reproducibility = 60 calls,
~120k input + 60k output tokens):

| Setup | Cost |
|---|---|
| Groq + Gemini (this guide) | **$0.00** |
| OpenRouter free tier | **$0.00** |
| Ollama local | **$0.00** (electricity) |
| OpenAI gpt-4o-mini | ~$0.15 |
| Anthropic claude-sonnet-4 | ~$1.50 |
| OpenAI gpt-4o (premium) | ~$2.40 |

You can run the eval **dozens of times a day** on the free tiers without
hitting a wall — *with one big asterisk:* see "Known free-tier gotchas"
below before you commit to a daily eval cadence on cloud only.

---

## Known free-tier gotchas (real, observed)

These are the surprises we hit during Aegis's own bring-up. Documenting
so you can avoid them.

### 1. Groq's TPD is a rolling 24-hour window, not calendar-day

Groq's free tier has a **Tokens-Per-Day** cap *per model*. We assumed
"day" meant calendar UTC day. It doesn't — it's a rolling 24-hour
window. If you exhaust `llama-3.3-70b-versatile` at 18:00 UTC Monday,
it doesn't reset at 00:00 UTC Tuesday. It resets at 18:00 UTC Tuesday.

**Mitigations:**
- Run heavy evals **once per day** at the same wall-clock hour.
- If 70B's TPD is exhausted, **switch to `llama-3.1-8b-instant`** —
  it's a separate TPD pool and has more headroom: `AEGIS_MODEL=llama-3.1-8b-instant python -m eval.runner`.
- For overnight eval cycles, consider mixing Groq with OpenRouter to spread the load.

### 2. Gemini "free tier" can ship with quota=0 on the default project

If you create a Gemini key on the default `myaistudio` Google Cloud
project, the project may have **zero API quota allocated**. The key
authenticates fine but every request fails with quota errors — and
silently chews your fallback chain.

**Mitigations:**
- Verify quota in the Google AI Studio settings before relying on the key.
- If the key 403s repeatedly, create a new Cloud project with API quota
  enabled, then create a fresh key there.
- Use `AEGIS_FALLBACK_PROVIDER=` (empty) to disable Gemini fallback
  while you sort it out — otherwise every cloud failure burns Groq retries.

### 3. Groq's strict JSON-mode validator rejects valid LLM output

Groq implements OpenAI's `response_format: {"type":"json_object"}`
**more strictly than OpenAI itself**. If `llama-3.3-70b-versatile`
produces output with extra commentary ("Here's the analysis: {…}"),
Groq returns 400 instead of the content. This breaks structured-output
calls that work fine on OpenAI / Ollama.

**Mitigation (already implemented in Aegis):** `LLMClient` skips
`response_format` for any non-OpenAI endpoint and instead asks the model
for JSON via the system prompt. The analyzer's `_extract_json()` then
robustly parses the response. You don't need to do anything — but if
you build new tools on top of LLMClient, follow the same pattern.

### 4. Daily-quota burn from retried failures

When the cloud-fallback chain retries a failing call, **each retry
counts against the next provider's daily token budget**. If your Gemini
key has quota=0, every Groq failure → Gemini retry → 0-quota error
chews ~2k tokens of free Gemini quota for nothing, and the audit log
records `outcome: all_failed`.

**Mitigation:** verify each provider in `AEGIS_FALLBACK_PROVIDER` works
with `python -m engine.verify --live` before turning it on.

---

## What the redaction layer does (and why you should turn it on)

`AEGIS_REDACT=1` runs every prompt through a regex sweep that strips:
emails, phones, PAN, Aadhaar, SSN, credit cards, AWS keys, OpenAI/Anthropic
keys, GitHub PATs, JWTs — replaced with `[REDACTED:LABEL]` markers.

It is **off by default** because it can be conservative — for some users,
no redaction is the right call. But if your clients paste real PRDs,
turn it on. Free tiers route through cloud providers that may train on
your prompts unless you opt out.

Full documentation in [SECURITY.md](SECURITY.md).

---
title: Aegis PM — PRD Scorer
emoji: 📝
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 4.44.0
python_version: "3.12"
app_file: app.py
pinned: false
license: apache-2.0
short_description: Score your PRD on a 100-point rubric. Free, no signup.
---

# Aegis PM — Hosted PRD Scorer

Paste a PRD, get a 100-point score across 10 dimensions plus rewrite
suggestions. Powered by the [open-source Aegis PM analyzer](https://github.com/prithvi471/opensoirceor).

## What this Space does

- Runs the **rules-only** scorer by default — deterministic, no API key needed, $0/call
- Optionally runs the **LLM** scorer if a cloud-LLM key is set as a Space secret
- Scores against the same 100-point rubric used in the public [eval leaderboard](https://github.com/prithvi471/opensoirceor/blob/main/LEADERBOARD.md)

## Optional: enable richer LLM-mode analysis

To unlock the "Use LLM" checkbox in the UI, add a Space secret in this
Space's **Settings → Variables and secrets**:

| Secret | When to set it |
|---|---|
| `GROQ_API_KEY` | Free tier, no card — get one at https://console.groq.com |
| `OPENROUTER_API_KEY` | Free models routed — https://openrouter.ai |
| `GEMINI_API_KEY` | Google free tier — https://aistudio.google.com/apikey |
| `OPENAI_API_KEY` | Paid, gpt-4o-mini ~$0.0003/analysis |
| `ANTHROPIC_API_KEY` | Paid, claude-sonnet ~$0.003/analysis |
| `AEGIS_REDACT=1` | **Recommended** — strips PII from prompts before any cloud call |

Without any of these set, the Space runs in rules-only mode and the
"Use LLM" checkbox does nothing (graceful — the UI shows a notice).

## Deploy your own

1. Fork [github.com/prithvi471/opensoirceor](https://github.com/prithvi471/opensoirceor)
2. On Hugging Face, click **Create Space → Gradio → from-GitHub-fork**
3. Set this file (`HF_SPACE_README.md`) as your Space `README.md`, OR copy its frontmatter to a new `README.md` in your Space root
4. Optional: add the secrets above
5. The Space auto-builds from `app.py`

See [DEPLOY.md](https://github.com/prithvi471/opensoirceor/blob/main/DEPLOY.md) in the repo for the full one-page guide.

## Privacy

Anything you paste here is sent to the configured LLM provider (if
"Use LLM" is checked) — see [TRUST.md](https://github.com/prithvi471/opensoirceor/blob/main/TRUST.md).
The default rules-only path makes **no network calls** — your PRD never
leaves the Space's container.

For finserv / regulated content, run [the local Ollama path](https://github.com/prithvi471/opensoirceor/blob/main/BUDGET.md) on your own infra instead of using this hosted Space.

# Deploy the Hosted Demo

The single command path from "code in your repo" to "public URL anyone
can paste a PRD into."

**Recommended host:** Hugging Face Spaces. Free tier handles ~5K
visitors/day. Auto-rebuilds when you `git push`. ~5 clicks to deploy.

## Prerequisites

- The repo is pushed to GitHub (Week 2.2 done)
- You have a Hugging Face account (free, https://huggingface.co/join)

## Steps (5 minutes)

### 1. Create the Space

1. Go to https://huggingface.co/new-space
2. Fill in:
   - **Owner:** your HF username (or org)
   - **Space name:** `aegis-pm` (or whatever you like — this is the URL)
   - **License:** Apache 2.0
   - **SDK:** **Gradio** (this is critical)
   - **Hardware:** CPU basic (free)
   - **Visibility:** Public
3. Click **Create Space**

### 2. Wire it to your GitHub repo

The cleanest path: tell HF Spaces to mirror your GitHub repo so every
push auto-deploys.

In your new Space's settings:

1. **Files → Settings → Variables and secrets** — defer this for now
2. **Files → Settings → Repository settings → Linked accounts** — connect your GitHub account
3. **Files → Settings → Sync from a GitHub repository** — paste `https://github.com/prithvi471/opensoirceor`
4. Set the branch (`main`) and click **Sync**

Alternative (if the GitHub-sync feature is unavailable on your tier):
just `git clone` the Space's repo, copy the necessary files in, push.

### 3. Promote `HF_SPACE_README.md` to `README.md` in the Space

The Space looks for a top-level `README.md` with the YAML frontmatter
(title / sdk / app_file / etc.). In our repo this lives at
[`HF_SPACE_README.md`](HF_SPACE_README.md).

Two options:

- **Option A (cleanest):** in the Space, rename `HF_SPACE_README.md` to `README.md`. The repo's main `README.md` stays as documentation; the Space gets the metadata-frontmatter version.
- **Option B (simpler if Spaces auto-syncs both files):** add a tiny `space.yml` or use the Space UI to set the SDK manually, then ignore `HF_SPACE_README.md`.

Option A is what most projects do.

### 4. Optional: add secrets for LLM mode

If you want the **"Use LLM"** checkbox to work for visitors:

1. Space → **Settings → Variables and secrets → New secret**
2. Add one of:
   - `GROQ_API_KEY` (free tier — recommended)
   - `OPENROUTER_API_KEY` (free models)
   - `GEMINI_API_KEY` (free tier)
3. **Strongly recommended:** also add `AEGIS_REDACT=1` so visitor PRDs are PII-stripped before any cloud call.

Without these, the Space runs rules-only — still useful, just deterministic instead of LLM-rich.

### 5. Verify

The Space takes ~2 minutes to build the first time. When done:

1. Open the public URL (e.g. `https://huggingface.co/spaces/<you>/aegis-pm`)
2. Paste a PRD. Click **Analyze**. You should see a score in <1s for rules-only, ~2-10s for LLM mode.
3. Click the example dropdown — try "Strong startup PRD" and "Weak — vague throughout" to confirm both ends of the rubric work.

## Updating the demo

Every `git push` to your `main` branch on GitHub triggers an HF Spaces
rebuild automatically. ~2 minutes for the rebuild. No manual deploy step.

To preview before pushing to `main`, push to a different branch and
either:
- Set the Space's sync branch to your preview branch temporarily, or
- Run `python app.py` locally — Gradio launches on `http://localhost:7860` with the same UI.

## Cost

| Item | Cost |
|---|---|
| HF Spaces CPU basic tier | $0 |
| Rules-only mode (no LLM call) | $0 / visit |
| LLM mode using Groq free tier | $0 / visit (within free quota) |
| LLM mode using OpenAI gpt-4o-mini | ~$0.0003 / analysis |

For a launch on ProductHunt, a 24-hour traffic spike of 10K visits
costs $0 in rules-only mode. If you turn on LLM mode with a paid key,
back-of-envelope: 10K × $0.0003 = $3.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Space shows "Build failed" | Missing dep | Check `requirements.txt` includes `gradio>=4.0` |
| App boots but says "rules-only mode" even though I added a key | Space didn't restart with new secret | Settings → Restart Space |
| Latency > 30s on first request | Cold start | Wait — second request is fast |
| LLM responses always say "Analysis failed" | Rate limit or invalid key | Verify with `python -m engine.verify --live` |
| All scores stuck at 0 | Analyzer falling back to scan-only — check Space build logs for tracebacks | See [issue tracker](https://github.com/prithvi471/opensoirceor/issues) |

## What this deploy does NOT do

- **Custom domain** — defaults to `huggingface.co/spaces/...`. To attach `aegispm.com`, use Cloudflare DNS + HF's custom-domain feature.
- **Email capture / analytics** — these are Week 3 work. Add later.
- **Auth / rate limiting per visitor** — HF Spaces handles abuse; no per-user logic in `app.py`.
- **Production-grade SLO** — this is a free-tier demo. For paying customers running serious traffic, run `app.py` on your own container infra.

"""
Aegis PM — Hosted Demo (Gradio)
pm-ai-engine/app.py

Single-file Gradio app for the Hugging Face Spaces demo. Designed to:
  - Run with NO API key by default (rules_only mode — 82% pass rate, $0/call)
  - Optionally enable the cloud LLM path if the deployer set GROQ_API_KEY
    or OPENROUTER_API_KEY as a Space secret
  - Be skimmable in 30 seconds: paste PRD, get score, see top improvements

Deploy:
  - HF Spaces auto-runs `app.py` if the Space SDK is set to `gradio`.
  - Add Space secrets in the Spaces UI:
      - GROQ_API_KEY    (optional)
      - OPENROUTER_API_KEY (optional)
      - AEGIS_REDACT=1  (optional, recommended for any real PRDs)
  - See DEPLOY.md for the full flow.
"""

from __future__ import annotations

import os
import json
import time
import logging
from typing import Optional

import gradio as gr

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# Engine import triggers .env auto-load (engine/__init__.py)
from engine.module3_analyzer.prd_analyzer import PRDAnalyzer

_HAS_LLM = False
_analyzer = None


def _build_analyzer():
    """Build analyzer once. LLM client only if a cloud key is configured."""
    global _HAS_LLM, _analyzer
    if _analyzer is not None:
        return _analyzer

    llm_client = None
    has_cloud_key = any(
        os.environ.get(k)
        for k in ("ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                  "GEMINI_API_KEY", "OPENAI_API_KEY", "AZURE_OPENAI_API_KEY")
    )
    if has_cloud_key:
        try:
            from engine.llm_client import create_llm_client
            llm_client = create_llm_client()
            _HAS_LLM = True
            info = llm_client.get_info()
            logger.info(f"Demo started with LLM: {info['provider']}/{info['model']}")
        except Exception as e:
            logger.warning(f"LLM client init failed; falling back to rules-only: {e}")
            llm_client = None

    if not _HAS_LLM:
        logger.info("Demo started in RULES-ONLY mode (no cloud LLM key configured)")

    _analyzer = PRDAnalyzer(knowledge_base=None, llm_client=llm_client)
    return _analyzer


# ─────────────────────────────────────────────────────────
# UI helpers
# ─────────────────────────────────────────────────────────

EXAMPLE_PRDS = {
    "(none — paste your own)": "",
    "Strong startup PRD": """# UPI-First Onboarding for Kirana Stores

## Hypothesis
If we replace our 7-screen merchant onboarding with a single UPI-VPA
verification step, we will increase day-1 activation in tier-2 cities
from 18% to > 40%.

## Problem
Kirana store owners drop off at screen 4 of our onboarding (KYC document
upload). 80% of our target users in tier-2 cities don't have soft copies
of documents but they all have UPI.

## Customer
Kirana store owner, tier-2 city, age 28-50, smartphone native, UPI active.
Anti-persona: large retail chains — separate sales motion.

## Out of Scope
- KYC documentation flow (deferred until we hit PMF on the lean path).
- iOS support (Android first, India = 95% Android in our segment).

## Success Criteria
- 40% day-1 activation within 30 days. If < 25%, kill.
- 50 paid merchants in 60 days. If < 20, pivot.

## Plan
Build behind feature flag in 2 weeks. A/B against current flow on 10%
of new signups. Decision in 4 weeks.
""",
    "Weak — vague throughout": """# PRD: New Dashboard

## Problem
Users are unhappy with the current dashboard. Engagement is low.

## Solution
Build a better dashboard with more features.

## Success Metrics
We will improve engagement and increase adoption. Better experience for everyone.

## Risks
Things might be delayed.

## Plan
Timeline: TBD.
Team: TBD.
Scope: TBD.
""",
}


def _format_score(result: dict) -> str:
    score = result.get("total_score", 0)
    rating = result.get("rating", "—").lower()

    bar_len = 30
    filled = int(score / 100 * bar_len)
    bar = "█" * filled + "░" * (bar_len - filled)

    badge = {
        "exceptional": "🟢", "strong": "🟢", "adequate": "🟡",
        "weak": "🟠", "poor": "🔴", "incomplete": "🔴",
    }.get(rating, "⚪")

    return f"## {badge} **{score}/100** &nbsp; · &nbsp; *{rating.title()}*\n\n```\n{bar}\n```"


def _format_dimensions(result: dict) -> str:
    dims = result.get("dimensions", [])
    if not dims:
        return "*(structural-scan-only — paste a longer PRD or enable a cloud LLM key for dimension scoring)*"

    lines = ["| Dimension | Score | % |", "|---|---|---|"]
    for d in dims:
        pct = d.get("percentage", 0)
        bar = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
        lines.append(f"| {d.get('name', '?')} | {d.get('score', 0)}/{d.get('max_score', '?')} | `{bar}` {pct:.0f}% |")
    return "\n".join(lines)


def _format_improvements(result: dict) -> str:
    parts = []
    if result.get("critical_gap"):
        parts.append(f"### 🎯 Biggest gap\n{result['critical_gap']}")

    tips = result.get("top_improvements") or []
    if tips:
        parts.append("### 📈 Top improvements")
        for i, t in enumerate(tips[:3], 1):
            parts.append(f"{i}. {t}")

    questions = result.get("reviewer_questions") or []
    if questions:
        parts.append("### ❓ Questions a reviewer would ask")
        for q in questions[:5]:
            parts.append(f"- {q}")

    notes = result.get("structural_scan", {}).get("missing_sections", [])
    if notes:
        parts.append(f"### ⚠ Missing sections\n" + ", ".join(notes))

    return "\n\n".join(parts) if parts else "*(no improvement suggestions available)*"


# ─────────────────────────────────────────────────────────
# Main analysis function
# ─────────────────────────────────────────────────────────

def analyze_prd(prd_text: str, profile: Optional[str], use_llm: bool):
    if not prd_text or not prd_text.strip():
        return ("**Paste a PRD first.**", "", "", "")

    analyzer = _build_analyzer()
    profile_arg = None if profile == "(auto-detect)" else profile

    if use_llm and not _HAS_LLM:
        notice = "⚠ LLM mode requested but no cloud key is configured on this Space. Falling back to **rules-only**."
    else:
        notice = ""

    mode = "llm" if (use_llm and _HAS_LLM) else "rules_only"

    started = time.time()
    try:
        result = analyzer.analyze(prd_text, customer_profile=profile_arg, mode=mode)
    except Exception as e:
        return (
            f"**Analysis failed.**\n\n```\n{type(e).__name__}: {str(e)[:300]}\n```",
            "", "", notice
        )
    elapsed = time.time() - started

    # Build outputs
    score_md = _format_score(result)
    dims_md = _format_dimensions(result)
    improvements_md = _format_improvements(result)

    footer_parts = []
    footer_parts.append(f"Mode: **{result.get('mode', mode)}**")
    if result.get("customer_profile"):
        footer_parts.append(f"Profile: **{result['customer_profile']}**")
    if result.get("template_detected"):
        footer_parts.append(f"Template: **{result['template_detected']}**")
    footer_parts.append(f"Latency: **{elapsed:.1f}s**")
    word_count = result.get("word_count", len(prd_text.split()))
    footer_parts.append(f"Words: **{word_count}**")
    footer = " · ".join(footer_parts)

    if notice:
        footer = f"{notice}\n\n{footer}"

    return score_md, dims_md, improvements_md, footer


# ─────────────────────────────────────────────────────────
# UI layout
# ─────────────────────────────────────────────────────────

THEME = gr.themes.Soft(
    primary_hue="blue",
    neutral_hue="slate",
).set(
    body_background_fill="*neutral_50",
    block_radius="lg",
)

INTRO = """
# Aegis PM — PRD Scorer

Paste a PRD. Get a structured 100-point score across 10 dimensions, the
single biggest gap, and three specific rewrite suggestions.

**Free, deterministic, no signup.** This demo runs the rules-only path —
the same one that scores 82% on our [public eval set](https://github.com/prithvi471/opensoirceor/blob/main/LEADERBOARD.md).

Want richer analysis? Clone the repo and run with a free
[Groq](https://console.groq.com) or
[OpenRouter](https://openrouter.ai) key.
See [BUDGET.md](https://github.com/prithvi471/opensoirceor/blob/main/BUDGET.md).
"""

with gr.Blocks(theme=THEME, title="Aegis PM — PRD Scorer") as demo:
    gr.Markdown(INTRO)

    with gr.Row():
        with gr.Column(scale=3):
            example_dropdown = gr.Dropdown(
                label="Examples",
                choices=list(EXAMPLE_PRDS.keys()),
                value="(none — paste your own)",
            )
            prd_input = gr.Textbox(
                label="Your PRD",
                placeholder="# My PRD\n\n## Problem\n…",
                lines=18,
                show_copy_button=True,
            )

            with gr.Row():
                profile_dropdown = gr.Dropdown(
                    label="Profile (optional)",
                    choices=["(auto-detect)", "startup", "it_services",
                             "financial_services", "big_tech"],
                    value="(auto-detect)",
                    scale=2,
                )
                use_llm_checkbox = gr.Checkbox(
                    label="Use LLM (slower, richer)",
                    value=False,
                    scale=1,
                )

            analyze_btn = gr.Button("Analyze", variant="primary", size="lg")

        with gr.Column(scale=4):
            score_output = gr.Markdown(label="Score")
            dims_output = gr.Markdown(label="By dimension")
            improvements_output = gr.Markdown(label="Improvements")
            footer_output = gr.Markdown(label="Run info")

    # Wiring
    example_dropdown.change(
        fn=lambda k: EXAMPLE_PRDS.get(k, ""),
        inputs=[example_dropdown],
        outputs=[prd_input],
    )
    analyze_btn.click(
        fn=analyze_prd,
        inputs=[prd_input, profile_dropdown, use_llm_checkbox],
        outputs=[score_output, dims_output, improvements_output, footer_output],
    )
    prd_input.submit(
        fn=analyze_prd,
        inputs=[prd_input, profile_dropdown, use_llm_checkbox],
        outputs=[score_output, dims_output, improvements_output, footer_output],
    )

    gr.Markdown(
        "---\n"
        "Built with the [Aegis PM](https://github.com/prithvi471/opensoirceor) "
        "open-source library. Runs the same rules-only scorer that's tested "
        "against 50 anchor fixtures and rebuilt on every prompt change. "
        "Code, eval set, and leaderboard all public."
    )


if __name__ == "__main__":
    # Initialize the analyzer at startup so the first request is fast
    _build_analyzer()
    demo.launch(
        server_name="0.0.0.0",
        server_port=int(os.environ.get("PORT", 7860)),
        show_error=True,
    )

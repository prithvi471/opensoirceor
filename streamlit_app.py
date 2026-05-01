"""
Aegis PM — Hosted Demo (Streamlit)
pm-ai-engine/streamlit_app.py

Replacement for the Gradio app — Streamlit ships more reliably on HF Spaces.
Same feature set: paste-PRD textarea, profile dropdown, analyze button, score
+ dimension breakdown + rewrite suggestions output.

Defaults to rules-only (no API key). If a cloud LLM key is present in the
Space's secrets, the "Use LLM" checkbox unlocks richer analysis.
"""

from __future__ import annotations

import os
import time
import logging
from typing import Optional

import streamlit as st

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# Engine import triggers .env auto-load (engine/__init__.py)
from engine.module3_analyzer.prd_analyzer import PRDAnalyzer


# ─────────────────────────────────────────────────────────
# Page config — must be the first Streamlit call
# ─────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Aegis PM — PRD Scorer",
    page_icon="📝",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ─────────────────────────────────────────────────────────
# Cached analyzer build (runs once per Space lifetime)
# ─────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="Initializing analyzer…")
def get_analyzer() -> tuple[PRDAnalyzer, bool]:
    """Returns (analyzer, has_cloud_llm)."""
    has_cloud_key = any(
        os.environ.get(k)
        for k in ("ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                  "GEMINI_API_KEY", "OPENAI_API_KEY", "AZURE_OPENAI_API_KEY")
    )
    llm_client = None
    if has_cloud_key:
        try:
            from engine.llm_client import create_llm_client
            llm_client = create_llm_client()
            info = llm_client.get_info()
            logger.info(f"Demo started with LLM: {info['provider']}/{info['model']}")
        except Exception as e:
            logger.warning(f"LLM client init failed; rules-only: {e}")
            llm_client = None

    if llm_client is None:
        logger.info("Demo started in RULES-ONLY mode (no cloud LLM key)")

    analyzer = PRDAnalyzer(knowledge_base=None, llm_client=llm_client)
    return analyzer, llm_client is not None


# ─────────────────────────────────────────────────────────
# Examples
# ─────────────────────────────────────────────────────────

EXAMPLES = {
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


# ─────────────────────────────────────────────────────────
# Helpers — formatters
# ─────────────────────────────────────────────────────────

def rating_color(rating: str) -> str:
    return {
        "exceptional": "🟢", "strong": "🟢",
        "adequate": "🟡", "weak": "🟠",
        "poor": "🔴", "incomplete": "🔴",
    }.get((rating or "").lower(), "⚪")


# ─────────────────────────────────────────────────────────
# Sidebar — examples + provider info + about
# ─────────────────────────────────────────────────────────

analyzer, has_llm = get_analyzer()

with st.sidebar:
    st.header("Aegis PM")
    st.caption("Open-source PRD scorer · Apache 2.0")

    st.divider()

    st.subheader("Examples")
    example_pick = st.selectbox(
        "Load an example PRD",
        options=list(EXAMPLES.keys()),
        index=0,
        label_visibility="collapsed",
    )
    if example_pick != st.session_state.get("_last_example", ""):
        # New example chosen → push into the textarea
        st.session_state["prd_text"] = EXAMPLES[example_pick]
        st.session_state["_last_example"] = example_pick

    st.divider()

    st.subheader("Mode")
    if has_llm:
        st.success("Cloud LLM available")
    else:
        st.info("Rules-only mode (no API key)")
    st.caption(
        "Default scoring uses regex + heuristics — deterministic, no network "
        "calls. The LLM path requires a Space secret (`GROQ_API_KEY`, "
        "`OPENROUTER_API_KEY`, etc). See "
        "[BUDGET.md](https://github.com/prithvi471/opensoirceor/blob/main/BUDGET.md)."
    )

    st.divider()

    st.subheader("Links")
    st.markdown(
        "- [GitHub repo](https://github.com/prithvi471/opensoirceor)\n"
        "- [Eval leaderboard](https://github.com/prithvi471/opensoirceor/blob/main/LEADERBOARD.md)\n"
        "- [Trust & privacy](https://github.com/prithvi471/opensoirceor/blob/main/TRUST.md)\n"
        "- [How it scores](https://github.com/prithvi471/opensoirceor/blob/main/eval/anchors.py)"
    )


# ─────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────

st.title("📝 Aegis PM — PRD Scorer")
st.markdown(
    "Paste a PRD. Get a **100-point score** across 10 dimensions, the "
    "single biggest gap, and three specific rewrite suggestions. "
    "**Free, deterministic, no signup.** "
    "Rules-only path scores **82%** on the public 50-fixture eval — see "
    "[LEADERBOARD.md](https://github.com/prithvi471/opensoirceor/blob/main/LEADERBOARD.md)."
)

col_input, col_output = st.columns([3, 4], gap="large")

with col_input:
    st.subheader("Your PRD")
    prd_text = st.text_area(
        "Paste your PRD",
        key="prd_text",
        height=420,
        placeholder="# My PRD\n\n## Problem\n…",
        label_visibility="collapsed",
    )

    profile = st.selectbox(
        "Profile (optional)",
        options=["(auto-detect)", "startup", "it_services",
                 "financial_services", "big_tech"],
        index=0,
    )

    use_llm = st.checkbox(
        "Use LLM mode (slower, richer)",
        value=False,
        disabled=not has_llm,
        help="Requires a cloud LLM key as a Space secret. Disabled in rules-only mode.",
    )

    analyze_clicked = st.button(
        "Analyze",
        type="primary",
        use_container_width=True,
    )

with col_output:
    if not analyze_clicked:
        st.info("Paste a PRD on the left, then click **Analyze**. "
                "Try the example dropdown in the sidebar to see the analyzer work.")
    else:
        if not prd_text or not prd_text.strip():
            st.warning("Paste a PRD first.")
        else:
            mode = "llm" if (use_llm and has_llm) else "rules_only"
            profile_arg = None if profile == "(auto-detect)" else profile

            started = time.time()
            with st.spinner(f"Analyzing in {mode} mode…"):
                try:
                    result = analyzer.analyze(prd_text, customer_profile=profile_arg, mode=mode)
                except Exception as e:
                    st.error(f"Analysis failed: `{type(e).__name__}: {str(e)[:300]}`")
                    st.stop()
            elapsed = time.time() - started

            score = result.get("total_score", 0)
            rating = result.get("rating", "—")

            # Headline score
            st.subheader(f"{rating_color(rating)} Score: {score} / 100")
            st.progress(min(score, 100) / 100)
            st.caption(f"Rating: **{rating.title()}**")

            # Footer chips
            chips = [
                f"Mode: `{result.get('mode', mode)}`",
                f"Profile: `{result.get('customer_profile') or 'auto'}`",
                f"Template: `{result.get('template_detected', '?')}`",
                f"Latency: `{elapsed:.1f}s`",
                f"Words: `{result.get('word_count', len(prd_text.split()))}`",
            ]
            st.caption(" · ".join(chips))

            # Critical gap + improvements
            if result.get("critical_gap"):
                st.markdown("### 🎯 Biggest gap")
                st.markdown(result["critical_gap"])

            tips = result.get("top_improvements") or []
            if tips:
                st.markdown("### 📈 Top improvements")
                for i, t in enumerate(tips[:5], 1):
                    st.markdown(f"{i}. {t}")

            questions = result.get("reviewer_questions") or []
            if questions:
                st.markdown("### ❓ Questions a reviewer would ask")
                for q in questions[:5]:
                    st.markdown(f"- {q}")

            # Dimensions
            dims = result.get("dimensions", [])
            if dims:
                st.markdown("### By dimension")
                for d in dims:
                    pct = d.get("percentage", 0)
                    st.markdown(
                        f"**{d.get('name','?')}** — `{d.get('score',0)}/{d.get('max_score','?')}` "
                        f"({pct:.0f}%)"
                    )
                    st.progress(min(pct, 100) / 100)
            else:
                missing = result.get("structural_scan", {}).get("missing_sections", [])
                if missing:
                    st.markdown("### ⚠️ Missing sections")
                    st.markdown(", ".join(missing))


st.divider()
st.caption(
    "Built with the [Aegis PM](https://github.com/prithvi471/opensoirceor) "
    "open-source library. The same rules-only scorer that powers this demo "
    "is tested against 50 anchor fixtures and re-evaluated on every prompt change. "
    "Code, eval set, and leaderboard all public."
)

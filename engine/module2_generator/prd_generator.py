"""
Aegis PM — PRD Generator (Module 2)
pm-ai-engine/engine/module2_generator/prd_generator.py

Pipeline: User input → Profile detection → Template selection → RAG context → LLM draft → Quality check
"""

import os
import re
import logging
from typing import Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# DATA STRUCTURES
# ═══════════════════════════════════════════════════════════════

@dataclass
class PRDInput:
    problem: str
    target_user: str = ""
    context: str = ""
    customer_profile: Optional[str] = None         # explicit profile override
    template_preference: Optional[str] = None      # explicit template override
    product_name: str = ""
    author: str = ""
    extra_constraints: str = ""

    def to_dict(self): return asdict(self)


@dataclass
class GeneratedPRD:
    content: str = ""
    template_used: str = ""
    customer_profile: Optional[str] = None
    quality_notes: list = field(default_factory=list)
    frameworks_referenced: list = field(default_factory=list)
    word_count: int = 0
    metadata: dict = field(default_factory=dict)

    def to_dict(self): return asdict(self)


# ═══════════════════════════════════════════════════════════════
# PROFILE DETECTION
# Scores customer profiles by keyword density. Strongest wins.
# ═══════════════════════════════════════════════════════════════

PROFILE_SIGNALS = {
    "financial_services": [
        "blackrock", "trading", "portfolio", "settlement", "sec", "finra",
        "mifid", "mnpi", "regulatory", "compliance review", "audit trail",
        "broker", "dealer", "hedge fund", "asset management", "buy-side",
    ],
    "big_tech": [
        "google", "meta", "okr", "design doc", "error budget",
        "launch review", "sre", "canary", "feature flag", "experiment platform",
    ],
    "it_services": [
        "tcs", "infosys", "wipro", "cognizant", "offshore", "onsite",
        "sow", "t&m", "fixed price", "cmmi", "client engagement", "delivery center",
    ],
    "startup": [
        "startup", "founder", "mvp", "pmf", "product market fit", "bootstrap",
        "runway", "seed", "series a", "kirana", "upi", "tier 2",
    ],
}


def detect_profile(text: str) -> Optional[str]:
    """Detect customer profile from text via keyword scoring. None if no signal."""
    if not text:
        return None
    tl = text.lower()
    scores = {}
    for profile, kws in PROFILE_SIGNALS.items():
        s = sum(1 for kw in kws if kw in tl)
        if s > 0:
            scores[profile] = s
    if not scores:
        return None
    return max(scores, key=scores.get)


# ═══════════════════════════════════════════════════════════════
# TEMPLATE SELECTION
# Priority: explicit preference > profile default > context detection > Mini
# ═══════════════════════════════════════════════════════════════

TEMPLATE_MAP = {
    "prfaq":         "Amazon PRFAQ",
    "lean":          "Lean One-Pager",
    "design_doc":    "Google Design Doc",
    "experiment":    "Experiment / Hypothesis Doc",
    "standard":      "Standard PRD",
    "mini":          "Mini-PRD",
    "finserv":       "Financial Services PRD",
    "services":      "Enterprise B2B Services PRD",
    "api":           "API / Platform PRD",
    "migration":     "Migration / Refactor PRD",
    "ai_ml":         "AI / ML Feature PRD",
}

PROFILE_DEFAULTS = {
    "startup":            "lean",
    "financial_services": "finserv",
    "big_tech":           "design_doc",
    "it_services":        "services",
}


def _detect_template_from_context(text: str) -> Optional[str]:
    tl = text.lower()
    if "press release" in tl or "prfaq" in tl:
        return "prfaq"
    if re.search(r"\bapi\b|\bplatform\b|\brest\b|\bgrpc\b", tl):
        return "api"
    if "migrate" in tl or "migration" in tl or "legacy" in tl or "refactor" in tl:
        return "migration"
    if re.search(r"\bai\b|\bml\b|\bllm\b|model\b|agent\b", tl):
        return "ai_ml"
    if "hypothesis" in tl or "a/b test" in tl or "experiment" in tl:
        return "experiment"
    return None


def select_template(inp: PRDInput, profile: Optional[str]) -> str:
    """Resolve which template to use. Returns the template's display name."""
    # 1. Explicit preference wins
    if inp.template_preference:
        key = inp.template_preference.strip().lower()
        if key in TEMPLATE_MAP:
            return TEMPLATE_MAP[key]

    # 2. Context signals (API, migration, AI, experiment)
    combined = f"{inp.problem} {inp.context} {inp.target_user}"
    ctx_key = _detect_template_from_context(combined)
    if ctx_key:
        return TEMPLATE_MAP[ctx_key]

    # 3. Profile default
    if profile and profile in PROFILE_DEFAULTS:
        return TEMPLATE_MAP[PROFILE_DEFAULTS[profile]]

    # 4. Default
    return TEMPLATE_MAP["mini"]


# ═══════════════════════════════════════════════════════════════
# QUALITY CHECKS (post-generation)
# ═══════════════════════════════════════════════════════════════

VAGUE_METRIC_PATTERNS = [
    r"improve\s+engagement", r"increase\s+adoption", r"better\s+experience",
    r"enhance\s+usability", r"more\s+(efficient|productive)", r"drive\s+growth",
]


# ═══════════════════════════════════════════════════════════════
# PRD GENERATOR
# ═══════════════════════════════════════════════════════════════

PRD_SYSTEM_PROMPT = """You are Aegis PM, a senior product manager who has authored 500+ PRDs across
Indian IT services, startups, financial services (BlackRock, State Street),
and Big Tech (Google, Meta).

You write PRDs that pass executive review on the first pass.

RULES:
1. Lead with TL;DR (3-5 lines).
2. Problem statement names a SPECIFIC user with EVIDENCE (data, quotes, support tickets).
3. Goals are measurable. Non-Goals are explicit.
4. Success metrics include: target number, timeframe, counter-metric, decision criteria.
5. Solution includes user flow, alternatives considered, prioritized requirements (P0/P1/P2).
6. Risks have triggers AND mitigations AND owners.
7. Launch plan includes phasing AND rollback.
8. Stakeholders identified with decision rights.
9. No TBDs in critical sections. Open questions are owned and dated.
10. Match the requested template structure exactly.

Output the PRD in markdown. No preamble. No commentary."""


class PRDGenerator:
    """
    Generate PRDs from minimal user input using RAG + LLM.

    Two integration patterns supported:

      (A) Modern (recommended) — pass an LLMClient (provider-agnostic, audited):
          from engine.llm_client import create_llm_client
          gen = PRDGenerator(knowledge_base=kb, llm_client=create_llm_client())
          prd = gen.generate(PRDInput(problem="..."))

      (B) Legacy — direct OpenAI (kept for test compatibility):
          gen = PRDGenerator(knowledge_base=kb, llm_model="gpt-4o-mini", api_key="sk-...")
          # internally builds raw `self.client = openai.OpenAI(...)` and uses self.client.chat.completions.create
    """

    def __init__(
        self,
        knowledge_base=None,
        llm_client=None,
        llm_model: str = "gpt-4o-mini",
        api_key: Optional[str] = None,
    ):
        self.kb = knowledge_base
        self.llm_client = llm_client          # preferred path (LLMClient with redaction/audit)
        self.llm_model = llm_model
        self.client = None                    # raw OpenAI fallback (kept for tests)

        if not llm_client:
            try:
                import openai
                kwargs = {}
                resolved = api_key or os.environ.get("OPENAI_API_KEY")
                if resolved:
                    kwargs["api_key"] = resolved
                self.client = openai.OpenAI(**kwargs)
            except ImportError:
                logger.warning("openai not installed — generator will require an llm_client")
            except Exception as e:
                logger.warning(f"could not init raw OpenAI client: {e}")

        logger.info("✅ PRD Generator ready")

    # ───────────────────────────────────────────
    # Generate
    # ───────────────────────────────────────────

    def generate(self, inp: PRDInput) -> GeneratedPRD:
        """End-to-end PRD generation."""
        logger.info(f"📝 Generating PRD: '{inp.problem[:60]}...'")

        # 1. Resolve profile
        profile = inp.customer_profile or detect_profile(
            f"{inp.problem} {inp.context} {inp.target_user}"
        )

        # 2. Resolve template
        template = select_template(inp, profile)

        # 3. RAG context — template body + relevant frameworks
        template_ctx = ""
        framework_ctx = ""
        frameworks_ref = []
        if self.kb is not None:
            try:
                t_hits = self.kb.search(
                    f"{template} PRD template structure", k=2, customer_profile=profile,
                )
                template_ctx = "\n\n".join(self._hit_text(h) for h in t_hits)

                f_hits = self.kb.search(
                    f"PRD writing best practices {inp.problem[:100]}",
                    k=3, customer_profile=profile,
                )
                framework_ctx = "\n\n".join(self._hit_text(h) for h in f_hits)
                frameworks_ref = [
                    h.get("section_title", "") if isinstance(h, dict) else ""
                    for h in f_hits
                ]
                frameworks_ref = [s for s in frameworks_ref if s]
            except Exception as e:
                logger.warning(f"RAG retrieval failed (continuing): {e}")

        # 4. Build prompt
        user_prompt = self._build_user_prompt(
            inp, profile, template, template_ctx, framework_ctx,
        )

        # 5. LLM call
        try:
            content = self._call_llm(PRD_SYSTEM_PROMPT, user_prompt)
        except Exception as e:
            logger.exception("PRD generation failed")
            return GeneratedPRD(
                content="",
                template_used=template,
                customer_profile=profile,
                quality_notes=[f"⚠️ Generation failed: {e}"],
                metadata={"error": str(e), "generated_at": datetime.now().isoformat()},
            )

        # 6. Quality check
        notes = self._check_quality(content)

        return GeneratedPRD(
            content=content,
            template_used=template,
            customer_profile=profile,
            quality_notes=notes,
            frameworks_referenced=frameworks_ref,
            word_count=len(content.split()),
            metadata={
                "generated_at": datetime.now().isoformat(),
                "model": self.llm_model,
                "input_problem": inp.problem[:200],
            },
        )

    # ───────────────────────────────────────────
    # Internals
    # ───────────────────────────────────────────

    def _hit_text(self, hit) -> str:
        if isinstance(hit, dict):
            return hit.get("text", "")
        return str(hit)

    def _build_user_prompt(
        self, inp: PRDInput, profile: Optional[str], template: str,
        template_ctx: str, framework_ctx: str,
    ) -> str:
        parts = [
            f"Generate a PRD using the **{template}** template.",
            "",
            f"PROBLEM: {inp.problem}",
        ]
        if inp.target_user:
            parts.append(f"TARGET USER: {inp.target_user}")
        if inp.context:
            parts.append(f"CONTEXT: {inp.context}")
        if inp.product_name:
            parts.append(f"PRODUCT NAME: {inp.product_name}")
        if inp.author:
            parts.append(f"AUTHOR: {inp.author}")
        if profile:
            parts.append(f"CUSTOMER PROFILE: {profile}")
        if inp.extra_constraints:
            parts.append(f"CONSTRAINTS: {inp.extra_constraints}")

        if template_ctx:
            parts.append("\n--- TEMPLATE STRUCTURE ---\n" + template_ctx[:3000])
        if framework_ctx:
            parts.append("\n--- RELEVANT FRAMEWORKS ---\n" + framework_ctx[:2000])

        parts.append("\nWrite the PRD now. Markdown. No preamble.")
        return "\n".join(parts)

    def _call_llm(self, system_prompt: str, user_prompt: str) -> str:
        """Prefer LLMClient (audited) path; fall back to raw OpenAI for legacy compat."""
        # getattr fallback supports tests that bypass __init__ via PRDGenerator.__new__
        llm_client = getattr(self, "llm_client", None)
        if llm_client is not None:
            return llm_client.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.4,
                max_tokens=4000,
                purpose="prd_generate",
            )

        if self.client is None:
            raise RuntimeError("No LLM client available. Pass llm_client= or set OPENAI_API_KEY.")

        response = self.client.chat.completions.create(
            model=self.llm_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.4,
            max_tokens=4000,
        )
        return response.choices[0].message.content

    def _check_quality(self, content: str) -> list:
        """Lightweight post-generation quality checks. Returns list of warning strings."""
        if not content:
            return ["⚠️ Empty content"]

        notes = []
        cl = content.lower()

        # Non-goals / out of scope
        if not re.search(r"non.?goal|out\s+of\s+scope|not\s+doing", cl):
            notes.append("⚠️ Missing non-goals / out-of-scope section")

        # Metrics
        if not re.search(r"metric|kpi|success\s+criteria|north\s+star", cl):
            notes.append("⚠️ Missing success metrics")

        # Risks
        if not re.search(r"risk|what\s+could\s+go\s+wrong|threat", cl):
            notes.append("⚠️ Missing risks section")

        # Vague metrics
        for pat in VAGUE_METRIC_PATTERNS:
            if re.search(pat, cl):
                notes.append("⚠️ Vague metric detected — make specific and falsifiable")
                break

        # Excessive TBDs
        tbd_count = len(re.findall(r"\bTBD\b|\bTBC\b", content))
        if tbd_count >= 3:
            notes.append(f"⚠️ {tbd_count} TBD entries — close them before review")

        # No counter-metric
        if re.search(r"metric", cl) and not re.search(r"counter.?metric|guard.?rail|should\s+not\s+(degrade|drop)", cl):
            notes.append("ℹ️ Consider adding a counter-metric (guardrail)")

        return notes

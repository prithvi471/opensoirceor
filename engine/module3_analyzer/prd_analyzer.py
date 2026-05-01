"""
Aegis PM — PRD Analyzer (Production)
pm-ai-engine/engine/module3_analyzer/prd_analyzer.py

Architecture:
  Layer 1: Structural scan (regex) — instant, free, runs always
  Layer 2: Semantic analysis (LLM) — the actual product value  
  Layer 3: RAG-grounded evaluation — corpus comparison

For paying customers, Layer 2 is NOT optional.
Layer 1 alone is a demo, not a product.
"""

import re
import json
import logging
from typing import Optional, Tuple, List
from datetime import datetime

logger = logging.getLogger(__name__)


def _extract_json(raw: str) -> Optional[dict]:
    """
    Robustly extract a JSON object from a model response.

    Handles three real-world cases observed against Groq's strict JSON validator
    being bypassed (since we now ask for JSON via prompt, not response_format):

      1. Pure JSON: '{"scores": ...}'                  → json.loads directly
      2. JSON in markdown fence: '```json\n{...}\n```' → strip fence, parse
      3. JSON with commentary: 'Here you go: {...}'    → regex-extract braces

    Returns the parsed dict, or None if all strategies fail.
    """
    if not raw:
        return None
    s = raw.strip()

    # Strategy 1: pure JSON
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass

    # Strategy 2: markdown code-fence wrapper
    fence_match = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", s)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except json.JSONDecodeError:
            pass

    # Strategy 3: greedy outer-brace match (covers commentary before/after)
    # Find the first '{' and the matching last '}', try to parse that span.
    first = s.find("{")
    last = s.rfind("}")
    if first != -1 and last > first:
        candidate = s[first:last + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    return None


# ═══════════════════════════════════════════════════════════════
# LAYER 1: STRUCTURAL SCAN (regex — fast, free, pre-filter)
#
# Purpose: check if sections EXIST. Not if they're GOOD.
# This runs in <100ms. It's the skeleton check.
# By itself, this is NOT a product — it's a pre-filter.
# ═══════════════════════════════════════════════════════════════

P = {
    "problem":          r'(?i)(problem\s+statement|the\s+problem|problem\s*:|## problem|## hypothesis|hypothesis\s*:)',
    "user":             r'(?i)(target\s+user|persona|user\s+segment|who\s+is\s+this\s+for|primary\s+user|## customer|customer\s*:)',
    "anti_persona":     r'(?i)(anti.?persona|not\s+for|who\s+we.?re\s+not|explicitly\s+not)',
    "goals":            r'(?i)(## goals|goals?\s+and\s+non.?goals?|objectives?|## hypothesis)',
    "nongoals":         r'(?i)(non.?goals?|out\s+of\s+scope|not\s+doing|what\s+we.?re\s+not)',
    "metrics":          r'(?i)(success\s+metrics?|success\s+criteria|key\s+results?|kpis?|how\s+we.?ll\s+(measure|know)|north\s+star)',
    "counter_metric":   r'(?i)(counter.?metric|should\s+not\s+(degrade|drop|decrease)|guard\s*rail)',
    "decision_criteria":r'(?i)(decision\s+criteria|ship.?or.?kill|when\s+(to|we)\s+(declare|decide)|if\s+<\s*\d+.*?(kill|pivot|abandon|deprioritize)|deprioritize\s+v\d)',
    "solution":         r'(?i)(## solution|proposed\s+approach|what\s+we.?re\s+building|## design|## plan|build\s+behind\s+(a\s+)?feature\s+flag)',
    "user_flow":        r'(?i)(user\s+flow|user\s+journey|step\s+\d|step-by-step)',
    "alternatives":     r'(?i)(alternative|considered|evaluated|rejected|why\s+not)',
    "requirements":     r'(?i)(requirement|acceptance\s+criteria|p0|p1|p2|must\s+have)',
    "risks":            r'(?i)(## risks?|risk\s+and|what\s+could\s+go\s+wrong)',
    "mitigations":      r'(?i)(mitigation|contingency|fallback|plan\s+b)',
    "dependencies":     r'(?i)(dependenc|blocked\s+by|depends\s+on|upstream)',
    "stakeholders":     r'(?i)(stakeholder|decision\s+maker|sponsor|reviewer|RACI)',
    "decision_rights":  r'(?i)(decision\s+rights?|who\s+decides|RACI)',
    "sponsor":          r'(?i)(executive\s+sponsor|sponsor\s*:)',
    "launch":           r'(?i)(launch|rollout|release\s+plan|go.?live|## plan|feature\s+flag|a/b\s+(test|against)|pilot\s+(against|with)|canary)',
    "rollback":         r'(?i)(rollback|revert|roll\s+back)',
    "post_launch":      r'(?i)(post.?launch|30.?day|60.?day|review\s+after)',
    "phases":           r'(?i)(phase\s+\d|canary|beta|staged)',
    "tldr":             r'(?i)(tl;?dr|executive\s+summary|## summary)',
    "tbd":              r'(?i)\bTBD\b|\bTBC\b',
    "open_q":           r'(?i)(open\s+question|unresolved|to\s+be\s+decided)',
    "evidence":         r'(?i)(interview|survey|data\s+shows|customer\s+said|support\s+ticket|usage\s+data)',
    "number":           r'\b\d+[%xX]?\b',
    "timeframe":        r'(?i)(by\s+(q[1-4]|20\d{2})|within\s+\d+\s+(day|week|month|sprint))',
    "workaround":       r'(?i)(workaround|today\s+they|currently\s+using|jugaad|manual)',
    "vague_metric":     r'(?i)(improve\s+engagement|increase\s+adoption|better\s+experience)',
    "mnpi":             r'(?i)(MNPI|material\s+non.?public|information\s+barrier)',
    "audit_trail":      r'(?i)(audit\s+trail|audit\s+log)',
    "regulatory":       r'(?i)(SEC|FINRA|MiFID|GDPR|compliance\s+review|regulatory)',
    "change_governance":r'(?i)(change\s+advisory|CAB|dual\s+control|four.?eyes)',
}

def _has(text, key): return bool(re.search(P.get(key, ""), text))
def _count(text, key): return len(re.findall(P.get(key, ""), text))

BANDS = [
    (85, 100, "Exceptional", "Ready for executive review and funding decision"),
    (70, 84,  "Strong",      "Ready for engineering review; minor gaps to address"),
    (55, 69,  "Adequate",    "Needs refinement; gaps in 2-3 dimensions"),
    (40, 54,  "Weak",        "Significant gaps; needs rework"),
    (25, 39,  "Poor",        "Fundamental issues; problem/user/metrics need work"),
    (0,  24,  "Incomplete",  "Missing critical sections; not review-ready"),
]

def detect_template(text):
    tl = text.lower()
    if "press release" in tl: return "prfaq"
    if "design doc" in tl or "alternatives considered" in tl: return "design_doc"
    if "hypothesis" in tl and "experiment" in tl: return "experiment"
    if "one-pager" in tl: return "lean"
    if _has(text, "mnpi"): return "financial_services"
    if "SOW" in text or "client engagement" in tl: return "services"
    if "kirana" in tl or "UPI" in tl: return "indian_startup"
    if len(text.split()) < 500: return "mini"
    return "standard"


def structural_scan(prd_text: str) -> dict:
    """
    Layer 1: What sections exist? What's missing?
    Returns checklist — NOT a quality score.
    """
    checklist = {
        "has_problem_statement": _has(prd_text, "problem"),
        "has_target_user": _has(prd_text, "user"),
        "has_anti_persona": _has(prd_text, "anti_persona"),
        "has_goals": _has(prd_text, "goals"),
        "has_nongoals": _has(prd_text, "nongoals"),
        "has_metrics": _has(prd_text, "metrics"),
        "has_counter_metric": _has(prd_text, "counter_metric"),
        "has_decision_criteria": _has(prd_text, "decision_criteria"),
        "has_solution": _has(prd_text, "solution"),
        "has_user_flow": _has(prd_text, "user_flow"),
        "has_alternatives": _has(prd_text, "alternatives"),
        "has_requirements": _has(prd_text, "requirements"),
        "has_risks": _has(prd_text, "risks"),
        "has_mitigations": _has(prd_text, "mitigations"),
        "has_dependencies": _has(prd_text, "dependencies"),
        "has_stakeholders": _has(prd_text, "stakeholders"),
        "has_launch_plan": _has(prd_text, "launch"),
        "has_rollback": _has(prd_text, "rollback"),
        "has_tldr": _has(prd_text, "tldr"),
        "has_evidence": _has(prd_text, "evidence"),
        "has_workaround": _has(prd_text, "workaround"),
        "has_timeframe": _has(prd_text, "timeframe"),
        "tbd_count": _count(prd_text, "tbd"),
        "vague_metrics_detected": _has(prd_text, "vague_metric"),
        "is_financial_services": _has(prd_text, "mnpi") or _has(prd_text, "regulatory"),
    }

    present = sum(1 for k, v in checklist.items() if isinstance(v, bool) and v)
    total_checks = sum(1 for v in checklist.values() if isinstance(v, bool))
    checklist["completeness"] = round(present / total_checks * 100) if total_checks else 0

    missing = [k.replace("has_", "").replace("_", " ") for k, v in checklist.items()
               if isinstance(v, bool) and not v and k.startswith("has_")]
    checklist["missing_sections"] = missing

    return checklist


# ═══════════════════════════════════════════════════════════════
# LAYER 2: SEMANTIC ANALYSIS (LLM — the actual product)
#
# This is what customers pay for.
# Regex can check IF "problem statement" exists.
# Only LLM can judge if the problem is REAL, SPECIFIC, EVIDENCE-BACKED.
# ═══════════════════════════════════════════════════════════════

ANALYSIS_PROMPT = """You are a senior product manager who has reviewed 1000+ PRDs across 
Indian IT services (TCS, Infosys, Wipro), startups, financial services (BlackRock, State Street), 
and Big Tech (Google, Meta).

You score PRDs HONESTLY. You don't inflate scores to be nice.

SCORING RUBRIC (100 points total):

1. PROBLEM STATEMENT (0-20 points):
   - 0-5: No problem, or problem is actually a solution in disguise
   - 6-10: Problem exists but vague, no evidence, no user named
   - 11-15: Clear problem with some evidence, user named but generic  
   - 16-18: Strong problem, specific user, evidence cited, workaround described
   - 19-20: Exceptional — specific user with data, quantified cost, timing rationale

2. TARGET USER (0-10 points):
   - 0-3: No user defined, or "users" (generic)
   - 4-6: User type named but no context, no job-to-be-done
   - 7-8: Specific user with context, evidence base
   - 9-10: Full persona with anti-persona, evidence, job-to-be-done

3. GOALS & NON-GOALS (0-10 points):
   - 0-3: No goals, or feature-list disguised as goals
   - 4-6: Goals exist but not measurable
   - 7-8: Measurable outcome-oriented goals
   - 9-10: Goals + explicit non-goals (out of scope defined)

4. SUCCESS METRICS (0-15 points):
   - 0-4: No metrics, or vague ("improve engagement")
   - 5-8: Metric exists with a number but no timeframe or counter-metric
   - 9-12: Specific metric + timeframe + counter-metric
   - 13-15: Full metric suite with decision criteria (ship/iterate/kill) + instrumentation plan

5. SOLUTION CLARITY (0-15 points):
   - 0-4: No solution, or solution without user flow
   - 5-8: Solution described, some user flow
   - 9-12: Clear flows + alternatives considered + requirements prioritized
   - 13-15: Full solution with acceptance criteria, phasing, and rejection rationale for alternatives

6. RISKS & DEPENDENCIES (0-10 points):
   - 0-3: No risks, or generic ("might be delayed")
   - 4-6: Risks listed but vague
   - 7-8: Specific risks with mitigations
   - 9-10: Risks with triggers + mitigations + dependencies owned and dated

7. STAKEHOLDERS & DECISIONS (0-5 points):
   - 0-1: No stakeholders identified
   - 2-3: Stakeholders listed
   - 4-5: Decision rights defined, sponsor identified

8. OPEN QUESTIONS (0-5 points):
   - 0-1: TBDs everywhere, no ownership
   - 2-3: Some open questions, partially owned
   - 4-5: Questions owned and dated, no TBDs in critical sections

9. LAUNCH PLAN (0-5 points):
   - 0-1: No launch plan
   - 2-3: Basic plan exists
   - 4-5: Phased rollout + rollback + post-launch review

10. WRITING QUALITY (0-5 points):
   - 0-1: Unstructured, jargon-heavy, too long
   - 2-3: Structured but verbose
   - 4-5: Clear, concise, TL;DR present, <15 min read

{profile_context}

RESPOND IN THIS EXACT JSON FORMAT:
{{
  "scores": {{
    "problem_statement": {{"score": <0-20>, "reasoning": "<1-2 sentences>"}},
    "target_user": {{"score": <0-10>, "reasoning": "<1-2 sentences>"}},
    "goals_nongoals": {{"score": <0-10>, "reasoning": "<1-2 sentences>"}},
    "success_metrics": {{"score": <0-15>, "reasoning": "<1-2 sentences>"}},
    "solution_clarity": {{"score": <0-15>, "reasoning": "<1-2 sentences>"}},
    "risk_dependencies": {{"score": <0-10>, "reasoning": "<1-2 sentences>"}},
    "stakeholders": {{"score": <0-5>, "reasoning": "<1-2 sentences>"}},
    "open_questions": {{"score": <0-5>, "reasoning": "<1-2 sentences>"}},
    "launch_plan": {{"score": <0-5>, "reasoning": "<1-2 sentences>"}},
    "writing_quality": {{"score": <0-5>, "reasoning": "<1-2 sentences>"}}
  }},
  "total_score": <sum>,
  "overall_assessment": "<3 sentence honest assessment>",
  "strongest_aspect": "<what's best>",
  "critical_gap": "<single biggest improvement needed>",
  "top_3_improvements": [
    "<specific, actionable improvement 1>",
    "<specific, actionable improvement 2>",
    "<specific, actionable improvement 3>"
  ],
  "rewrite_suggestions": [
    {{
      "section": "<section name>",
      "current": "<quote the weak text>",
      "suggested": "<rewritten version>",
      "why": "<1 sentence>"
    }}
  ],
  "questions_reviewer_would_ask": ["<Q1>", "<Q2>", "<Q3>"],
  "readiness": "ready_for_review | needs_work | not_ready"
}}

Score HONESTLY. A mediocre PRD should get 40-55. Don't inflate."""

PROFILE_CONTEXTS = {
    "financial_services": """
ADDITIONAL SCORING FOR FINANCIAL SERVICES (bonus 0-10):
- Regulatory considerations (SEC/FINRA/MiFID II) addressed?
- MNPI handling assessed?
- Audit trail designed?
- Production change governance classified?
- Data residency addressed?
Include "finserv_score" (0-10) and "finserv_gaps" in your response.""",

    "big_tech": """
CONTEXT: This PRD is for a Big Tech engineering organization.
Evaluate if it follows design-doc conventions:
- Goals and Non-Goals prominent?
- Alternatives Considered mandatory?
- Cross-cutting concerns (privacy, security, reliability, performance)?
- OKR alignment rather than sprint goals?""",

    "it_services": """
CONTEXT: This PRD is for an IT services engagement (TCS/Infosys/Wipro style).
Check:
- Client context and relationship dynamics?
- SOW alignment?
- Acceptance criteria as commercial documents?
- Knowledge transfer plan?""",

    "startup": """
CONTEXT: This is for an early-stage startup.
Evaluate:
- Is it lean enough? (One-page for pre-PMF)
- Hypothesis falsifiable?
- Out of Scope protecting focus?
- Mobile-first and India-market considerations if relevant?""",
}


# ═══════════════════════════════════════════════════════════════
# MAIN ANALYZER
# ═══════════════════════════════════════════════════════════════

class PRDAnalyzer:
    """
    Production PRD analyzer for paying customers.
    
    Two modes:
      Quick scan (free, instant):  analyzer.scan(prd_text)
      Full analysis (paid, ~3s):   analyzer.analyze(prd_text)
    
    Usage:
        from engine.llm_client import create_llm_client
        
        llm = create_llm_client()  # Claude, OpenAI, or Azure
        analyzer = PRDAnalyzer(knowledge_base=kb, llm_client=llm)
        
        # Quick structural scan (no LLM, free tier)
        scan = analyzer.scan(prd_text)
        print(f"Completeness: {scan['completeness']}%")
        print(f"Missing: {scan['missing_sections']}")
        
        # Full analysis (LLM-powered, paid tier)
        result = analyzer.analyze(prd_text, customer_profile="startup")
        print(f"Score: {result['total_score']}/100")
        print(analyzer.format_report(result))
        
        # Compare versions
        diff = analyzer.compare(v1_text, v2_text)
    """

    def __init__(self, knowledge_base=None, llm_client=None):
        self.kb = knowledge_base
        self.llm = llm_client
        logger.info("✅ PRD Analyzer ready (LLM: %s)", 
                     "configured" if llm_client else "not configured — scan-only mode")

    # ───────────────────────────────────────────
    # SCAN — free tier, instant, no LLM
    # ───────────────────────────────────────────

    def scan(self, prd_text: str) -> dict:
        """
        Quick structural scan. No LLM. <100ms.
        Returns: what exists, what's missing, completeness %.
        
        This is for:
        - Free tier users
        - Real-time feedback while typing
        - Pre-check before full analysis
        """
        result = structural_scan(prd_text)
        result["template_detected"] = detect_template(prd_text)
        result["word_count"] = len(prd_text.split())
        result["mode"] = "scan"
        return result

    # ───────────────────────────────────────────
    # ANALYZE — paid tier, LLM-powered, the product
    # ───────────────────────────────────────────

    def analyze(self, prd_text: str, customer_profile: str = None, mode: str = "auto") -> dict:
        """
        Full PRD analysis. LLM scores content quality, not just structure.
        This is what customers pay for.

        mode:
          "auto"        — LLM if configured, else rules_only (no warning, just runs)
          "llm"         — LLM only; falls back to scan with warning if no LLM
          "rules_only"  — deterministic regex+heuristic scorer, no LLM call
        """
        # Always run structural scan first (fast pre-filter)
        scan_result = self.scan(prd_text)

        # Detect profile for context-specific scoring (used by all modes)
        if not customer_profile:
            customer_profile = self._detect_profile(prd_text)

        # Resolve mode
        if mode == "auto":
            mode = "llm" if self.llm else "rules_only"

        if mode == "rules_only":
            from .rule_scorer import score_prd_rules_only
            analysis = score_prd_rules_only(prd_text, customer_profile=customer_profile)
            return self._wrap_analysis(analysis, scan_result, customer_profile, source="rules")

        if not self.llm:
            scan_result["warning"] = "LLM not configured — structural scan only. Content quality not assessed."
            scan_result["recommendation"] = "Configure LLM client or pass mode='rules_only' for full deterministic analysis."
            return scan_result

        logger.info("🔍 Running full PRD analysis...")

        profile_ctx = PROFILE_CONTEXTS.get(customer_profile, "")

        # RAG: retrieve relevant best practices from corpus
        rag_context = ""
        if self.kb:
            try:
                chunks = self.kb.search(
                    "PRD quality anti-patterns scoring best practices",
                    k=3, customer_profile=customer_profile,
                )
                rag_context = "\n\n".join(
                    c["text"] if isinstance(c, dict) else str(c) for c in chunks
                )
            except Exception:
                pass

        # Build the analysis prompt
        system_prompt = ANALYSIS_PROMPT.format(profile_context=profile_ctx)
        if rag_context:
            system_prompt += f"\n\nBEST PRACTICES FROM KNOWLEDGE BASE:\n{rag_context[:2000]}"

        user_prompt = f"""Analyze this PRD:

{prd_text[:6000]}

Template detected: {scan_result['template_detected']}
Structural completeness: {scan_result['completeness']}%
Missing sections: {', '.join(scan_result['missing_sections'][:5])}
Customer profile: {customer_profile or 'general'}"""

        try:
            raw = self.llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.2,  # Low temp for consistent scoring
                max_tokens=3000,
                json_mode=True,
                purpose="prd_analyze",
            )
            analysis = _extract_json(raw)
            if analysis is None:
                logger.error("❌ Could not extract JSON from LLM response — falling back to scan")
                scan_result["error"] = "Analysis failed — could not parse model output as JSON"
                return scan_result
        except Exception as e:
            logger.exception("❌ Analysis failed")
            scan_result["error"] = f"Analysis failed: {str(e)}"
            return scan_result

        return self._wrap_analysis(analysis, scan_result, customer_profile, source="llm")

    # ───────────────────────────────────────────
    # WRAP — shared by LLM and rules-only paths
    # ───────────────────────────────────────────

    DIM_NAMES = {
        "problem_statement": ("Problem Statement", 20),
        "target_user": ("Target User Clarity", 10),
        "goals_nongoals": ("Goals and Non-Goals", 10),
        "success_metrics": ("Success Metrics", 15),
        "solution_clarity": ("Solution Clarity", 15),
        "risk_dependencies": ("Risk and Dependencies", 10),
        "stakeholders": ("Stakeholder & Decisions", 5),
        "open_questions": ("Open Questions", 5),
        "launch_plan": ("Launch & Rollout", 5),
        "writing_quality": ("Writing Quality", 5),
    }

    def _wrap_analysis(self, analysis: dict, scan_result: dict,
                       customer_profile: str, source: str) -> dict:
        """Take a raw scores dict (LLM or rules-only) and produce the public result."""
        dimensions = []
        total = 0
        scores_data = analysis.get("scores", {})

        for key, (name, max_s) in self.DIM_NAMES.items():
            dim_data = scores_data.get(key, {})
            score = min(dim_data.get("score", 0), max_s)
            total += score
            pct = (score / max_s * 100) if max_s > 0 else 0
            dimensions.append({
                "key": key, "name": name,
                "score": score, "max_score": max_s,
                "percentage": round(pct, 1),
                "reasoning": dim_data.get("reasoning", ""),
            })

        rating, interp = "Unknown", ""
        for lo, hi, lbl, desc in BANDS:
            if lo <= total <= hi:
                rating, interp = lbl, desc
                break

        weakest = min(dimensions, key=lambda d: d["percentage"]) if dimensions else None

        result = {
            "total_score": total,
            "max_score": 100,
            "rating": rating,
            "interpretation": interp,
            "template_detected": scan_result["template_detected"],
            "customer_profile": customer_profile,
            "dimensions": dimensions,
            "overall_assessment": analysis.get("overall_assessment", ""),
            "strongest_aspect": analysis.get("strongest_aspect", ""),
            "critical_gap": analysis.get("critical_gap", ""),
            "top_improvements": analysis.get("top_3_improvements", []),
            "rewrite_suggestions": analysis.get("rewrite_suggestions", []),
            "reviewer_questions": analysis.get("questions_reviewer_would_ask", []),
            "readiness": analysis.get("readiness", "unknown"),
            "weakest_dimension": weakest["name"] if weakest else None,
            "structural_scan": scan_result,
            "finserv_score": analysis.get("finserv_score"),
            "finserv_gaps": analysis.get("finserv_gaps"),
            "word_count": scan_result["word_count"],
            "mode": "rules_only" if source == "rules" else "full_analysis",
            "scoring_source": source,
            "analyzed_at": datetime.now().isoformat(),
        }

        logger.info(f"✅ Score: {total}/100 ({rating}) — {analysis.get('readiness', '?')} [{source}]")
        return result

    # ───────────────────────────────────────────
    # COMPARE — two versions, shows delta
    # ───────────────────────────────────────────

    def compare(self, prd_a: str, prd_b: str, customer_profile: str = None) -> dict:
        """Compare two PRD versions. Uses full analysis if LLM available, scan if not."""
        if self.llm:
            ra = self.analyze(prd_a, customer_profile)
            rb = self.analyze(prd_b, customer_profile)
        else:
            ra = self.scan(prd_a)
            rb = self.scan(prd_b)
            ra["total_score"] = ra.get("completeness", 0)
            rb["total_score"] = rb.get("completeness", 0)

        delta = rb.get("total_score", 0) - ra.get("total_score", 0)
        
        dim_deltas = []
        if "dimensions" in ra and "dimensions" in rb:
            for da, db in zip(ra["dimensions"], rb["dimensions"]):
                d = db["score"] - da["score"]
                dim_deltas.append({
                    "name": da["name"], "before": da["score"], "after": db["score"],
                    "delta": d, "direction": "↑" if d > 0 else "↓" if d < 0 else "→",
                })

        return {
            "before": ra.get("total_score", 0),
            "after": rb.get("total_score", 0),
            "delta": delta,
            "improved": delta > 0,
            "dimensions": dim_deltas,
            "before_rating": ra.get("rating", "?"),
            "after_rating": rb.get("rating", "?"),
        }

    # ───────────────────────────────────────────
    # REPORT FORMATTING
    # ───────────────────────────────────────────

    def format_report(self, analysis: dict) -> str:
        """Format analysis as readable report."""
        if analysis.get("mode") == "scan":
            return self._format_scan_report(analysis)
        return self._format_full_report(analysis)

    def _format_scan_report(self, scan: dict) -> str:
        lines = [
            "# PRD Structural Scan",
            f"**Completeness: {scan.get('completeness', 0)}%** (structure only — content quality not assessed)",
            f"Template: {scan.get('template_detected', '?')} | Words: {scan.get('word_count', 0)}",
            "",
        ]
        if scan.get("missing_sections"):
            lines.append("## Missing Sections")
            for m in scan["missing_sections"]:
                lines.append(f"  ❌ {m}")
        if scan.get("tbd_count", 0) > 0:
            lines.append(f"\n⚠️ {scan['tbd_count']} TBD entries found")
        if scan.get("vague_metrics_detected"):
            lines.append("⚠️ Vague metrics detected — make specific and falsifiable")
        lines.append("\n*For full content-quality analysis, upgrade to full analysis mode.*")
        return "\n".join(lines)

    def _format_full_report(self, analysis: dict) -> str:
        lines = [
            "# PRD Analysis Report",
            f"**Score: {analysis['total_score']}/{analysis['max_score']} — {analysis['rating']}**",
            f"*{analysis['interpretation']}*",
            f"Template: {analysis.get('template_detected', '?')} | Profile: {analysis.get('customer_profile', 'general')} | Words: {analysis.get('word_count', 0)}",
            f"Readiness: **{analysis.get('readiness', '?')}**",
            "",
        ]

        # Dimension scores with visual bars
        lines.append("## Scores by Dimension")
        for d in analysis.get("dimensions", []):
            filled = int(d["percentage"] / 10)
            bar = "█" * filled + "░" * (10 - filled)
            lines.append(f"  {d['name']:30s} {d['score']:2d}/{d['max_score']:2d}  {bar}  {d['percentage']}%")
            if d.get("reasoning"):
                lines.append(f"    *{d['reasoning']}*")

        # Overall assessment
        lines.append(f"\n## Assessment")
        lines.append(analysis.get("overall_assessment", ""))
        lines.append(f"\n**Strongest:** {analysis.get('strongest_aspect', '')}")
        lines.append(f"**Critical Gap:** {analysis.get('critical_gap', '')}")

        # Top improvements
        improvements = analysis.get("top_improvements", [])
        if improvements:
            lines.append("\n## Top 3 Improvements")
            for i, imp in enumerate(improvements, 1):
                lines.append(f"  {i}. {imp}")

        # Rewrite suggestions
        rewrites = analysis.get("rewrite_suggestions", [])
        if rewrites:
            lines.append("\n## Suggested Rewrites")
            for r in rewrites[:3]:
                lines.append(f"\n**{r.get('section', '')}**")
                lines.append(f"  Before: *{r.get('current', '')}*")
                lines.append(f"  After: **{r.get('suggested', '')}**")
                lines.append(f"  Why: {r.get('why', '')}")

        # Reviewer questions
        questions = analysis.get("reviewer_questions", [])
        if questions:
            lines.append("\n## Questions a Reviewer Would Ask")
            for q in questions:
                lines.append(f"  • {q}")

        # Financial services
        if analysis.get("finserv_score") is not None:
            lines.append(f"\n## Financial Services Compliance: {analysis['finserv_score']}/10")
            for gap in analysis.get("finserv_gaps", []):
                lines.append(f"  ❌ {gap}")

        return "\n".join(lines)

    # ───────────────────────────────────────────
    # Profile Detection
    # ───────────────────────────────────────────

    def _detect_profile(self, text: str) -> Optional[str]:
        tl = text.lower()
        signals = {
            "financial_services": ["blackrock", "trading", "portfolio", "SEC", "FINRA", "MNPI", "settlement"],
            "big_tech": ["google", "meta", "OKR", "design doc", "error budget", "launch review"],
            "it_services": ["TCS", "infosys", "wipro", "offshore", "SOW", "T&M", "CMMI"],
            "startup": ["startup", "founder", "MVP", "PMF", "bootstrap", "runway", "UPI", "kirana"],
        }
        scores = {}
        for profile, keywords in signals.items():
            score = sum(1 for k in keywords if k.lower() in tl)
            if score > 0: scores[profile] = score
        return max(scores, key=scores.get) if scores else None
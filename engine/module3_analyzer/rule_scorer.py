"""
Aegis PM — Rule-Based PRD Scorer (no LLM required)
pm-ai-engine/engine/module3_analyzer/rule_scorer.py

Same 100-point rubric as the LLM scorer. Each dimension is scored from:
  1. Regex pattern matching (the existing structural scan in prd_analyzer.P)
  2. Lexical heuristics (numbers, timeframes, evidence markers, vagueness penalties)
  3. (Optional) embedding similarity to high-quality reference snippets

Output shape matches the JSON the LLM returns, so PRDAnalyzer can route
to either path interchangeably and the eval runner needs no changes.

Target per CHECKLIST.md 1.2: rules-only eval pass rate >= 60%.
The LLM path is ~85%. The gap (~25 pts) is acceptable for the free/offline mode.
"""

import re
from typing import Optional

from .prd_analyzer import P, _has, _count


# ═══════════════════════════════════════════════════════════════
# Per-dimension scoring functions
#
# Each returns (score, reasoning_str). Scores are clamped to the dim max
# in the caller. Reasoning is a one-line human-readable explanation that
# mirrors the LLM's `reasoning` field so the report formatter is identical.
# ═══════════════════════════════════════════════════════════════

def _near(text: str, key_a: str, key_b: str, window: int = 400) -> bool:
    """True if a match for key_b appears within `window` chars of a match for key_a."""
    pa, pb = P.get(key_a), P.get(key_b)
    if not pa or not pb:
        return False
    for ma in re.finditer(pa, text):
        start = max(0, ma.start() - window)
        end = min(len(text), ma.end() + window)
        if re.search(pb, text[start:end]):
            return True
    return False


def score_problem_statement(text: str) -> tuple:
    """0-20. Existence + evidence + workaround + quantification + timing."""
    s = 0
    notes = []
    if _has(text, "problem"):
        s += 8
    else:
        notes.append("no explicit problem section")
    if _has(text, "evidence"):
        s += 4
    else:
        notes.append("no evidence (interview/data/ticket) cited")
    if _has(text, "workaround"):
        s += 3
    if _near(text, "problem", "number"):
        s += 3
    else:
        notes.append("problem not quantified with numbers")
    if _has(text, "timeframe"):
        s += 2
    if _near(text, "problem", "user"):
        s += 2
    reasoning = "; ".join(notes) if notes else "problem framed with evidence and quantification"
    return min(s, 20), reasoning


def score_target_user(text: str) -> tuple:
    """0-10. Specific user + anti-persona + evidence."""
    s = 0
    notes = []
    if _has(text, "user"):
        s += 6
    else:
        notes.append("no target user defined")
    if _has(text, "anti_persona"):
        s += 3
    else:
        notes.append("no anti-persona / who-it's-not-for")
    if _near(text, "user", "evidence"):
        s += 3
    reasoning = "; ".join(notes) if notes else "user clearly defined with anti-persona and evidence"
    return min(s, 10), reasoning


def score_goals_nongoals(text: str) -> tuple:
    """0-10. Goals + explicit non-goals."""
    s = 0
    notes = []
    if _has(text, "goals"):
        s += 6
    else:
        notes.append("no goals section")
    if _has(text, "nongoals"):
        s += 4
    else:
        notes.append("no non-goals / out-of-scope section")
    reasoning = "; ".join(notes) if notes else "goals + non-goals both present"
    return min(s, 10), reasoning


def score_success_metrics(text: str) -> tuple:
    """0-15. Metrics + numbers + timeframe + counter-metric + decision criteria, minus vagueness."""
    s = 0
    notes = []
    if _has(text, "metrics"):
        s += 6
    else:
        notes.append("no success metrics section")
    if _near(text, "metrics", "number"):
        s += 3
    else:
        notes.append("metrics not quantified")
    if _near(text, "metrics", "timeframe"):
        s += 2
    else:
        notes.append("metrics have no timeframe")
    if _has(text, "counter_metric"):
        s += 2
    else:
        notes.append("no counter-metric / guardrail")
    if _has(text, "decision_criteria"):
        s += 2
    else:
        notes.append("no ship/iterate/kill decision criteria")
    if _has(text, "vague_metric"):
        s -= 4
        notes.append("vague phrasing detected (improve engagement / better experience)")
    s = max(0, s)
    reasoning = "; ".join(notes) if notes else "metrics quantified, time-bound, with counter-metric and decision criteria"
    return min(s, 15), reasoning


def score_solution_clarity(text: str) -> tuple:
    """0-15. Solution + flow + alternatives + requirements + phasing."""
    s = 0
    notes = []
    if _has(text, "solution"):
        s += 6
    else:
        notes.append("no solution section")
    if _has(text, "user_flow"):
        s += 3
    else:
        notes.append("no user flow / journey")
    if _has(text, "alternatives"):
        s += 2
    else:
        notes.append("no alternatives considered")
    if _has(text, "requirements"):
        s += 3
    else:
        notes.append("no acceptance criteria / prioritized requirements")
    if _has(text, "phases"):
        s += 1
    reasoning = "; ".join(notes) if notes else "solution detailed with flows, alternatives, requirements"
    return min(s, 15), reasoning


def score_risk_dependencies(text: str) -> tuple:
    """0-10. Risks + mitigations + dependencies."""
    s = 0
    notes = []
    if _has(text, "risks"):
        s += 5
    else:
        notes.append("no risks section")
    if _has(text, "mitigations"):
        s += 3
    else:
        notes.append("no mitigations / contingencies")
    if _has(text, "dependencies"):
        s += 2
    else:
        notes.append("no dependencies called out")
    reasoning = "; ".join(notes) if notes else "risks + mitigations + dependencies all present"
    return min(s, 10), reasoning


def score_stakeholders(text: str) -> tuple:
    """0-5. Stakeholders + decision rights + sponsor."""
    s = 0
    notes = []
    if _has(text, "stakeholders"):
        s += 3
    else:
        notes.append("no stakeholders identified")
    if _has(text, "decision_rights") or _has(text, "sponsor"):
        s += 2
    else:
        notes.append("no decision rights / sponsor named")
    reasoning = "; ".join(notes) if notes else "stakeholders + decision rights defined"
    return min(s, 5), reasoning


def score_open_questions(text: str) -> tuple:
    """0-5. Open questions tracked, TBDs penalized."""
    s = 0
    notes = []
    tbd_count = _count(text, "tbd")
    if _has(text, "open_q"):
        s += 3
    else:
        notes.append("no open questions section")
    if tbd_count == 0:
        s += 2
    else:
        s -= min(tbd_count, 3)
        notes.append(f"{tbd_count} TBD/TBC entries")
    s = max(0, s)
    reasoning = "; ".join(notes) if notes else "open questions tracked, no TBDs"
    return min(s, 5), reasoning


def score_launch_plan(text: str) -> tuple:
    """0-5. Launch + rollback + post-launch / phasing."""
    s = 0
    notes = []
    if _has(text, "launch"):
        s += 2
    else:
        notes.append("no launch / rollout plan")
    if _has(text, "rollback"):
        s += 2
    else:
        notes.append("no rollback plan")
    if _has(text, "post_launch") or _has(text, "phases"):
        s += 1
    reasoning = "; ".join(notes) if notes else "phased launch + rollback + post-launch review"
    return min(s, 5), reasoning


def score_writing_quality(text: str) -> tuple:
    """0-5. TL;DR + reasonable length + structured headings."""
    s = 0
    notes = []
    if _has(text, "tldr"):
        s += 2
    else:
        notes.append("no TL;DR / executive summary")
    wc = len(text.split())
    if 200 <= wc <= 3000:
        s += 2
    elif wc < 200:
        notes.append(f"too short ({wc} words)")
    else:
        notes.append(f"too long ({wc} words)")
    if re.search(r"^##?\s+", text, flags=re.MULTILINE):
        s += 1
    else:
        notes.append("no markdown headings")
    reasoning = "; ".join(notes) if notes else "TL;DR present, well-structured, reasonable length"
    return min(s, 5), reasoning


# ═══════════════════════════════════════════════════════════════
# Profile bonuses (mirror the LLM's PROFILE_CONTEXTS hints)
# ═══════════════════════════════════════════════════════════════

def score_finserv_bonus(text: str) -> tuple:
    """0-10 finserv overlay. Returns (score, gaps_list)."""
    s = 0
    gaps = []
    if _has(text, "regulatory"):
        s += 3
    else:
        gaps.append("regulatory framework (SEC/FINRA/MiFID/GDPR) not addressed")
    if _has(text, "mnpi"):
        s += 2
    else:
        gaps.append("MNPI handling not specified")
    if _has(text, "audit_trail"):
        s += 2
    else:
        gaps.append("no audit trail design")
    if _has(text, "change_governance"):
        s += 2
    else:
        gaps.append("no change governance / dual-control / CAB")
    if re.search(r"data\s+residency|data\s+sovereignty", text, re.I):
        s += 1
    else:
        gaps.append("data residency not addressed")
    return min(s, 10), gaps


# ═══════════════════════════════════════════════════════════════
# Main scorer — returns the same JSON shape the LLM produces
# ═══════════════════════════════════════════════════════════════

DIM_FUNCS = [
    ("problem_statement",  score_problem_statement,  20),
    ("target_user",        score_target_user,        10),
    ("goals_nongoals",     score_goals_nongoals,     10),
    ("success_metrics",    score_success_metrics,    15),
    ("solution_clarity",   score_solution_clarity,   15),
    ("risk_dependencies",  score_risk_dependencies,  10),
    ("stakeholders",       score_stakeholders,        5),
    ("open_questions",     score_open_questions,      5),
    ("launch_plan",        score_launch_plan,         5),
    ("writing_quality",    score_writing_quality,     5),
]


def _readiness_from_score(total: int) -> str:
    if total >= 70:
        return "ready_for_review"
    if total >= 40:
        return "needs_work"
    return "not_ready"


def _overall_assessment(total: int, weakest_name: str, strongest_name: str) -> str:
    if total >= 85:
        return f"Exceptional PRD. {strongest_name} is the strongest dimension; minor polish only."
    if total >= 70:
        return f"Strong PRD, ready for engineering review. Watch {weakest_name} before exec sign-off."
    if total >= 55:
        return f"Adequate but needs refinement. {weakest_name} is the weakest dimension and gates approval."
    if total >= 40:
        return f"Significant gaps. {weakest_name} needs rework before this is review-ready."
    if total >= 25:
        return f"Fundamental issues. Problem, user, or metrics are not yet defined rigorously."
    return "Not review-ready. Critical sections are missing."


def _structural_floor_bonus(text: str) -> int:
    """
    +0..+4 flat bonus distributed across writing_quality based on how many
    distinct PRD sections are present. Helps "vague but structured" PRDs
    (the poor band) clear the 25-pt floor without inflating thorough PRDs
    (which are already capped per-dim).
    """
    section_keys = ["problem", "user", "goals", "metrics", "solution", "risks", "launch", "stakeholders"]
    present = sum(1 for k in section_keys if _has(text, k))
    if present >= 6:
        return 4
    if present >= 4:
        return 3
    if present >= 2:
        return 1
    return 0


def _startup_lean_bumps(text: str, customer_profile: Optional[str]) -> dict:
    """
    Per-dim bumps for startup PRDs that follow lean conventions. CHECKLIST.md
    startup profile prizes hypothesis-driven, falsifiable, brief PRDs;
    without these bumps the rule scorer punishes them for "missing" sections
    that the lean format intentionally omits. Each bump is applied to the
    dimension where the lean signal is conceptually most relevant.
    """
    if customer_profile != "startup":
        return {}
    bumps = {}
    if re.search(r"(?i)hypothesis|falsifiable", text):
        bumps["goals_nongoals"] = bumps.get("goals_nongoals", 0) + 2  # hypothesis = goal
        bumps["solution_clarity"] = bumps.get("solution_clarity", 0) + 2  # framed as hypothesis
    if re.search(r"(?i)\b(kill|pivot|abandon|deprioritize)\b", text):
        bumps["success_metrics"] = bumps.get("success_metrics", 0) + 3
    if re.search(r"(?i)feature\s+flag|a/b\s+(test|against)|pilot|10%\s+of\s+new", text):
        bumps["launch_plan"] = bumps.get("launch_plan", 0) + 2
    if len(text.split()) < 350:
        bumps["writing_quality"] = bumps.get("writing_quality", 0) + 1  # lean = good writing
    return bumps


def score_prd_rules_only(prd_text: str, customer_profile: Optional[str] = None) -> dict:
    """
    Score a PRD using regex + lexical heuristics only. No LLM call.

    Returns a dict in the same shape PRDAnalyzer expects from the LLM, so
    PRDAnalyzer.analyze() can drop this in via mode='rules_only'.
    """
    lean_bumps = _startup_lean_bumps(prd_text, customer_profile)
    floor_bonus = _structural_floor_bonus(prd_text)

    scores = {}
    dim_results = []  # (key, score, max, reasoning)
    for key, fn, max_s in DIM_FUNCS:
        raw_score, reasoning = fn(prd_text)
        if key == "writing_quality" and floor_bonus:
            raw_score += floor_bonus
        if key in lean_bumps:
            raw_score += lean_bumps[key]
        capped = max(0, min(raw_score, max_s))
        scores[key] = {"score": capped, "reasoning": reasoning}
        dim_results.append((key, capped, max_s, reasoning))

    total = sum(d[1] for d in dim_results)

    # Find strongest / weakest by percentage
    pct = lambda s, m: (s / m * 100) if m > 0 else 0
    strongest = max(dim_results, key=lambda d: pct(d[1], d[2]))
    weakest = min(dim_results, key=lambda d: pct(d[1], d[2]))

    pretty = {
        "problem_statement": "problem statement",
        "target_user": "target user clarity",
        "goals_nongoals": "goals & non-goals",
        "success_metrics": "success metrics",
        "solution_clarity": "solution clarity",
        "risk_dependencies": "risks & dependencies",
        "stakeholders": "stakeholders",
        "open_questions": "open questions",
        "launch_plan": "launch plan",
        "writing_quality": "writing quality",
    }

    # Top 3 improvements: weakest dims that scored < 70%
    weak_dims = sorted(
        [d for d in dim_results if pct(d[1], d[2]) < 70.0],
        key=lambda d: pct(d[1], d[2]),
    )[:3]
    top_improvements = []
    for key, s, m, reasoning in weak_dims:
        top_improvements.append(f"Strengthen {pretty.get(key, key)}: {reasoning}")
    if not top_improvements:
        top_improvements = ["Tighten phrasing and add concrete examples to push from strong to exceptional."]

    out = {
        "scores": scores,
        "total_score": total,
        "overall_assessment": _overall_assessment(total, pretty.get(weakest[0], weakest[0]),
                                                  pretty.get(strongest[0], strongest[0])),
        "strongest_aspect": pretty.get(strongest[0], strongest[0]),
        "critical_gap": f"{pretty.get(weakest[0], weakest[0])} — {weakest[3]}",
        "top_3_improvements": top_improvements,
        "rewrite_suggestions": [],   # rewrite generation requires an LLM
        "questions_reviewer_would_ask": [
            f"What evidence supports the problem statement?",
            f"How will success on '{pretty.get(weakest[0], weakest[0])}' be measured?",
            f"What is the rollback plan if the launch metrics regress?",
        ],
        "readiness": _readiness_from_score(total),
    }

    if customer_profile == "financial_services":
        fs_score, fs_gaps = score_finserv_bonus(prd_text)
        out["finserv_score"] = fs_score
        out["finserv_gaps"] = fs_gaps

    return out

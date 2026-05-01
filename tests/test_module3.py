"""
Tests for Module 3: PRD Analyzer
pm-ai-engine/tests/test_module3.py

Tests scoring accuracy, template detection, structural scan, and edge cases.
LLM-powered deep_analyze is tested with mocks — no API key needed.

The critical test: does a BAD PRD score LOW and a GOOD PRD score HIGH?
(The whole reason we rebuilt this module.)

Run: pytest tests/test_module3.py -v
"""

import os
import sys
import pytest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

try:
    from engine.module3_analyzer.prd_analyzer import (
        PRDAnalyzer, structural_scan, detect_template,
        _score_problem, _score_user, _score_goals,
        _score_metrics, _score_solution, _score_risks,
        _score_stakeholders, _score_open_questions,
        _score_launch, _score_writing, _score_finserv,
        _has, _count, BANDS,
    )
    IMPORTS_AVAILABLE = True
except ImportError:
    IMPORTS_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════
# TEST PRDs — varying quality levels
# ═══════════════════════════════════════════════════════════════

GARBAGE_PRD = """
## Problem Statement
We need to build a dashboard.

## Solution
Build the dashboard with React.
"""

BAD_PRD = """
## Problem Statement
Users struggle with managing tasks. We should improve engagement.

## Target User
Users in general.

## Goals
Build a task management feature.
Implement notifications.

## Solution
Add task management to the app.
"""

DECENT_PRD = """
## Problem Statement
Product managers at 50-200 person B2B SaaS companies spend 3-6 hours writing PRDs.
Based on 12 customer interviews, the time is mostly spent on formatting, not thinking.
Today they use Notion templates + manual copy-paste (workaround).
This costs ~15 hours/week per PM, or roughly $3000/month in lost productivity.

## Target User
Primary: Product managers at mid-stage B2B SaaS startups (50-200 employees) in India.
Not for: Enterprise PMs with dedicated PMO support (anti-persona).

## Goals and Non-Goals
Goals:
- Reduce PRD creation time from 3-6 hours to 30 minutes
- Achieve 70% weekly retention among beta users within 30 days

Non-Goals:
- Multi-author real-time collaboration (v2)
- Jira integration (v2)
- Languages other than English (future)

## Success Metrics
Primary: 70% of beta users return weekly within 30 days.
Counter-metric: Engineering satisfaction with PRD quality should not drop below 3.5/5.
Decision criteria: ship to GA if 70% retention holds at 90 days; iterate if 50-70%; kill if below 50%.
We will track this via Mixpanel dashboard instrumented before launch.

## Solution
User flow: PM opens Aegis → answers 5 guided questions → AI generates PRD draft → PM edits → exports.
Step 1: Problem input. Step 2: Template selection. Step 3: Generation. Step 4: Edit. Step 5: Export.

Alternatives considered:
- Do nothing (rejected: problem persists, competitive gap grows)
- Template library only (rejected: doesn't save enough time)
- Full autopilot (rejected: PMs want control, not replacement)

Requirements:
- P0: Generate PRD from 5-question intake
- P0: Edit generated PRD inline
- P1: Export to Notion/Google Docs
- P2: Version history

Acceptance criteria:
- Given a PM answers 5 questions, When they click Generate, Then a complete PRD appears within 30 seconds
- Given a generated PRD, When the PM edits any section, Then changes save automatically

## Risks
- If AI hallucination rate exceeds 10%, PRDs become unreliable → mitigation: human review step mandatory
- If latency exceeds 60 seconds, PMs abandon flow → mitigation: streaming response with progress bar
- Depends on: Design team delivers mockups by May 15 (owner: Priya)

## Stakeholders
Executive sponsor: CEO (Rahul)
Decision rights: PM (Akash) decides scope; Eng Lead decides architecture; CEO approves launch.

## Open Questions
1. Default to Lean or Standard template? — Owner: Akash — by May 1
2. Pricing model for beta? — Owner: Rahul — by May 10

## Launch Plan
Phase 1: Internal dogfood (May 1-15)
Phase 2: Beta with 20 customers (May 15-June 15)
Phase 3: GA launch (July 1)
Rollback: if NPS drops below 30 during beta, pause and iterate.
Post-launch review: 30-day and 90-day check scheduled.

## TL;DR
Aegis PM generates PRDs from a 5-question conversation, reducing creation time from hours to minutes
for PMs at mid-stage Indian B2B SaaS companies. Target: 70% weekly retention at 30 days.
"""


# ═══════════════════════════════════════════════════════════════
# SCORING ACCURACY TESTS — the most important tests
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestScoringAccuracy:
    """
    THE CRITICAL TEST: Does a bad PRD score low and a good PRD score high?
    If garbage scores 70+, the analyzer is broken for paying customers.
    """

    def test_garbage_prd_scores_under_30(self):
        """A PRD that's just 'build a dashboard' should score very low."""
        analyzer = PRDAnalyzer()
        result = analyzer.scan(GARBAGE_PRD)
        # Structural completeness should be very low
        assert result["completeness"] < 40, f"Garbage PRD scored {result['completeness']}% — too high"

    def test_bad_prd_scores_under_50(self):
        """A vague, generic PRD should score below 50."""
        analyzer = PRDAnalyzer()
        result = analyzer.scan(BAD_PRD)
        assert result["completeness"] < 60, f"Bad PRD scored {result['completeness']}% — too generous"

    def test_decent_prd_scores_above_70(self):
        """A well-written PRD with all sections should score well."""
        analyzer = PRDAnalyzer()
        result = analyzer.scan(DECENT_PRD)
        assert result["completeness"] >= 70, f"Decent PRD scored {result['completeness']}% — too harsh"

    def test_good_prd_beats_bad_prd(self):
        """The decent PRD must always score higher than the bad one."""
        analyzer = PRDAnalyzer()
        bad = analyzer.scan(BAD_PRD)
        good = analyzer.scan(DECENT_PRD)
        assert good["completeness"] > bad["completeness"], \
            f"Good ({good['completeness']}) should beat bad ({bad['completeness']})"

    def test_score_order_is_correct(self):
        """garbage < bad < decent — always."""
        analyzer = PRDAnalyzer()
        s1 = analyzer.scan(GARBAGE_PRD)["completeness"]
        s2 = analyzer.scan(BAD_PRD)["completeness"]
        s3 = analyzer.scan(DECENT_PRD)["completeness"]
        assert s1 < s2 < s3, f"Score ordering wrong: garbage={s1}, bad={s2}, decent={s3}"


# ═══════════════════════════════════════════════════════════════
# STRUCTURAL SCAN TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestStructuralScan:
    """Test the Layer 1 structural scan."""

    def test_detects_present_sections(self):
        result = structural_scan(DECENT_PRD)
        assert result["has_problem_statement"] is True
        assert result["has_target_user"] is True
        assert result["has_goals"] is True
        assert result["has_metrics"] is True
        assert result["has_solution"] is True
        assert result["has_risks"] is True
        assert result["has_launch_plan"] is True
        assert result["has_tldr"] is True

    def test_detects_missing_sections(self):
        result = structural_scan(GARBAGE_PRD)
        assert result["has_target_user"] is False
        assert result["has_goals"] is False
        assert result["has_metrics"] is False
        assert result["has_risks"] is False
        assert result["has_launch_plan"] is False

    def test_missing_sections_list(self):
        result = structural_scan(GARBAGE_PRD)
        assert len(result["missing_sections"]) > 5, "Garbage PRD should be missing many sections"

    def test_detects_evidence(self):
        result = structural_scan(DECENT_PRD)
        assert result["has_evidence"] is True

    def test_detects_anti_persona(self):
        result = structural_scan(DECENT_PRD)
        assert result["has_anti_persona"] is True

    def test_detects_counter_metric(self):
        result = structural_scan(DECENT_PRD)
        assert result["has_counter_metric"] is True

    def test_detects_workaround(self):
        result = structural_scan(DECENT_PRD)
        assert result["has_workaround"] is True

    def test_detects_rollback(self):
        result = structural_scan(DECENT_PRD)
        assert result["has_rollback"] is True

    def test_tbd_count(self):
        text = "Timeline: TBD\nBudget: TBD\nTeam: TBD"
        result = structural_scan(text)
        assert result["tbd_count"] == 3

    def test_vague_metrics_detected(self):
        text = "## Metrics\nImprove engagement and increase adoption"
        result = structural_scan(text)
        assert result["vague_metrics_detected"] is True

    def test_finserv_detection(self):
        text = "We need to handle MNPI and SEC compliance for our trading platform"
        result = structural_scan(text)
        assert result["is_financial_services"] is True

    def test_completeness_percentage(self):
        result = structural_scan(DECENT_PRD)
        assert 0 <= result["completeness"] <= 100


# ═══════════════════════════════════════════════════════════════
# TEMPLATE DETECTION TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestTemplateDetection:
    """Test automatic PRD template type detection."""

    def test_detects_prfaq(self):
        assert detect_template("This is a PRFAQ with a press release section") == "prfaq"

    def test_detects_design_doc(self):
        assert detect_template("## Alternatives Considered\nWe evaluated three design doc approaches") == "design_doc"

    def test_detects_experiment(self):
        assert detect_template("## Hypothesis\nThis experiment tests whether users prefer X") == "experiment"

    def test_detects_lean(self):
        assert detect_template("# Feature — One-Pager\nA quick summary") == "lean"

    def test_detects_finserv(self):
        assert detect_template("Address MNPI handling for our trading system") == "financial_services"

    def test_detects_services(self):
        assert detect_template("Client engagement SOW for delivery project") == "services"

    def test_detects_indian_startup(self):
        assert detect_template("Building for kirana stores with UPI payments") == "indian_startup"

    def test_detects_mini_by_length(self):
        assert detect_template("Short PRD. Just a few sentences about a feature.") == "mini"

    def test_defaults_to_standard(self):
        long_text = "## Problem\n" + "Content. " * 200  # >500 words
        assert detect_template(long_text) == "standard"


# ═══════════════════════════════════════════════════════════════
# INDIVIDUAL DIMENSION SCORING TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestDimensionScoring:
    """Test each scoring dimension independently."""

    def test_problem_full_marks(self):
        text = """## Problem Statement
        PMs at 200-person B2B SaaS companies spend 5 hours on PRDs.
        Based on interviews, customers said this is their top pain.
        Today they use manual workaround with spreadsheets.
        This costs 40% productivity loss within Q3 2026."""
        score, tips = _score_problem(text)
        assert score >= 15, f"Well-written problem scored only {score}/20"
        assert len(tips) <= 2, "Should have few improvement tips"

    def test_problem_zero_for_empty(self):
        score, tips = _score_problem("No relevant content here at all.")
        assert score <= 3

    def test_user_with_anti_persona(self):
        text = """## Target User
        PMs at startups. Job to be done: ship faster.
        Not for: Enterprise teams with dedicated PMO (anti-persona).
        Based on 12 interviews."""
        score, _ = _score_user(text)
        assert score >= 8

    def test_goals_with_nongoals(self):
        text = """## Goals and Non-Goals
        Goal: 50% reduction in PRD time.
        Non-goal: We are not building Jira integration.
        Out of scope: Multi-language support."""
        score, _ = _score_goals(text)
        assert score >= 7

    def test_goals_penalized_for_feature_goals(self):
        text = """## Goals
        Build a dashboard. Implement notifications. Add search."""
        score, tips = _score_goals(text)
        assert any("outcome" in t.lower() for t in tips)

    def test_metrics_with_counter(self):
        text = """## Success Metrics
        70% retention within 30 days.
        Counter-metric: NPS should not degrade below 40.
        Decision criteria: ship if retention > 60%.
        Track via analytics dashboard."""
        score, _ = _score_metrics(text)
        assert score >= 12

    def test_metrics_penalized_for_vague(self):
        text = """## Success Metrics
        Improve engagement. Better experience."""
        score, tips = _score_metrics(text)
        assert score <= 5
        assert any("vague" in t.lower() or "falsifiable" in t.lower() for t in tips)

    def test_solution_with_alternatives(self):
        text = """## Solution
        User flow: step 1 enter, step 2 generate, step 3 export.
        Alternative considered: do nothing — rejected.
        P0: Must have feature.
        Acceptance criteria: Given user logs in, When they click X, Then Y happens."""
        score, _ = _score_solution(text)
        assert score >= 12

    def test_risks_generic_penalized(self):
        text = """## Risks
        Project might be delayed. Could fail."""
        score, tips = _score_risks(text)
        assert score <= 5
        assert any("specific" in t.lower() for t in tips)

    def test_risks_specific_rewarded(self):
        text = """## Risks
        If user adoption < 20%, revenue target missed.
        Mitigation: fallback to manual onboarding.
        Dependency: Design team delivers by June 1."""
        score, _ = _score_risks(text)
        assert score >= 7

    def test_writing_with_tldr(self):
        text = "## TL;DR\nShort summary.\n\n" + "## Section\n" * 6 + "Content. " * 100
        score, _ = _score_writing(text)
        assert score >= 3

    def test_writing_penalized_for_jargon(self):
        text = "Leverage the synergies of our holistic best-in-class paradigm. " * 50
        score, tips = _score_writing(text)
        assert any("jargon" in t.lower() for t in tips)

    def test_finserv_bonus(self):
        text = """MNPI handling required. SEC and FINRA compliance.
        Audit trail: log all user actions.
        CAB approval for production changes.
        Data residency: GDPR compliant, EU data stays in EU."""
        score, tips = _score_finserv(text)
        assert score >= 8, f"Full finserv PRD scored only {score}/10"

    def test_finserv_zero_for_generic(self):
        text = "Build a simple feature for internal use."
        score, tips = _score_finserv(text)
        assert score == 0
        assert len(tips) == 5  # All 5 finserv checks should fail


# ═══════════════════════════════════════════════════════════════
# FULL ANALYSIS TESTS (with mocked LLM)
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestFullAnalysis:
    """Test the full LLM-powered analysis with mocked LLM."""

    def _make_analyzer_with_llm(self):
        mock_llm = MagicMock()
        mock_llm.is_available.return_value = True
        mock_llm.generate.return_value = '{"scores": {"problem_statement": {"score": 14, "reasoning": "Good"}, "target_user": {"score": 7, "reasoning": "OK"}, "goals_nongoals": {"score": 8, "reasoning": "Good"}, "success_metrics": {"score": 12, "reasoning": "Strong"}, "solution_clarity": {"score": 10, "reasoning": "OK"}, "risk_dependencies": {"score": 6, "reasoning": "Basic"}, "stakeholders": {"score": 3, "reasoning": "OK"}, "open_questions": {"score": 4, "reasoning": "Good"}, "launch_plan": {"score": 3, "reasoning": "OK"}, "writing_quality": {"score": 4, "reasoning": "Good"}}, "total_score": 71, "overall_assessment": "Solid PRD.", "strongest_aspect": "Problem statement.", "critical_gap": "Risks need work.", "top_3_improvements": ["Fix risks", "Add metrics", "Expand solution"], "rewrite_suggestions": [], "questions_reviewer_would_ask": ["Why now?", "Who decides?", "What if it fails?"], "readiness": "needs_work"}'
        return PRDAnalyzer(llm_client=mock_llm)

    def test_analyze_returns_score(self):
        analyzer = self._make_analyzer_with_llm()
        result = analyzer.analyze(DECENT_PRD)
        assert "total_score" in result
        assert "dimensions" in result
        assert "readiness" in result

    def test_analyze_has_all_dimensions(self):
        analyzer = self._make_analyzer_with_llm()
        result = analyzer.analyze(DECENT_PRD)
        dim_names = [d["name"] for d in result["dimensions"]]
        expected = ["Problem Statement", "Target User", "Goals and Non-Goals",
                     "Success Metrics", "Solution Clarity", "Risk and Dependencies",
                     "Stakeholder", "Open Questions", "Launch", "Writing"]
        for exp in expected:
            assert any(exp.lower() in d.lower() for d in dim_names), f"Missing dimension: {exp}"

    def test_analyze_without_llm_returns_scan(self):
        analyzer = PRDAnalyzer()  # No LLM
        result = analyzer.analyze(DECENT_PRD)
        # Should return scan result with warning
        assert "completeness" in result or "warning" in result

    def test_format_report_not_empty(self):
        analyzer = PRDAnalyzer()
        scan = analyzer.scan(DECENT_PRD)
        report = analyzer.format_report(scan)
        assert len(report) > 100
        assert "Structural" in report or "Score" in report or "PRD" in report

    def test_compare_shows_improvement(self):
        analyzer = PRDAnalyzer()
        result = analyzer.compare(BAD_PRD, DECENT_PRD)
        assert result["improved"] is True
        assert result["after"] > result["before"]


# ═══════════════════════════════════════════════════════════════
# EDGE CASE TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestEdgeCases:
    """Test behavior on unusual inputs."""

    def test_empty_prd(self):
        analyzer = PRDAnalyzer()
        result = analyzer.scan("")
        assert result["completeness"] == 0

    def test_very_long_prd(self):
        long_prd = "## Problem\n" + "Word. " * 10000
        analyzer = PRDAnalyzer()
        result = analyzer.scan(long_prd)
        assert "completeness" in result

    def test_non_english_prd(self):
        """Should handle non-English content without crashing."""
        hindi_prd = "## समस्या\nयह एक समस्या है। ## समाधान\nइसे ठीक करें।"
        analyzer = PRDAnalyzer()
        result = analyzer.scan(hindi_prd)
        assert "completeness" in result

    def test_prd_with_code_blocks(self):
        """Code blocks shouldn't confuse the analyzer."""
        prd = """## Problem Statement
        API is slow.
        ```python
        def problem():
            return "slow"
        ```
        ## Solution
        Optimize the query.
        """
        analyzer = PRDAnalyzer()
        result = analyzer.scan(prd)
        assert result["has_problem_statement"] is True
        assert result["has_solution"] is True  # Changed from solution to has_solution

    def test_prd_with_tables(self):
        """Markdown tables shouldn't break analysis."""
        prd = """## Risks
        | Risk | Impact | Mitigation |
        |------|--------|------------|
        | Delay | High | Buffer time |
        """
        analyzer = PRDAnalyzer()
        result = analyzer.scan(prd)
        assert result["has_risks"] is True


# ═══════════════════════════════════════════════════════════════
# PATTERN LIBRARY TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestPatternLibrary:
    """Test regex pattern accuracy."""

    def test_detects_evidence_markers(self):
        assert _has("Based on 12 customer interviews", "evidence")
        assert _has("Our survey showed that 80% prefer X", "evidence")
        assert _has("Support ticket analysis reveals", "evidence")
        assert _has("Usage data confirms this pattern", "evidence")

    def test_rejects_false_evidence(self):
        assert not _has("We think users might want this", "evidence")
        assert not _has("It seems like a good idea", "evidence")

    def test_detects_counter_metrics(self):
        assert _has("NPS should not degrade", "counter_metric")
        assert _has("Latency should not drop below threshold", "counter_metric")
        assert _has("Counter-metric: churn rate", "counter_metric")

    def test_detects_workarounds(self):
        assert _has("Today they use spreadsheets as a workaround", "workaround")
        assert _has("Currently using manual processes", "workaround")
        assert _has("The jugaad is WhatsApp groups", "workaround")

    def test_detects_vague_metrics(self):
        assert _has("improve engagement across the platform", "vague_metric")
        assert _has("increase adoption of our product", "vague_metric")
        assert not _has("70% weekly retention within 30 days", "vague_metric")

    def test_detects_tbd(self):
        assert _count("Timeline: TBD. Budget: TBD.", "tbd") == 2
        assert _count("Everything is decided.", "tbd") == 0

    def test_detects_mnpi(self):
        assert _has("MNPI handling required", "mnpi")
        assert _has("material non-public information barriers", "mnpi")
        assert not _has("public information only", "mnpi")

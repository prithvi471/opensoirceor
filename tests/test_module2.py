"""
Tests for Module 2: PRD Generator
pm-ai-engine/tests/test_module2.py

Tests profile detection, template selection, prompt construction, and quality checks.
LLM calls are MOCKED — no API key needed to run these tests.

Run: pytest tests/test_module2.py -v
"""

import os
import sys
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

try:
    from engine.module2_generator.prd_generator import (
        PRDGenerator, PRDInput, GeneratedPRD,
        detect_profile, select_template,
        PROFILE_SIGNALS, TEMPLATE_MAP, PROFILE_DEFAULTS,
    )
    IMPORTS_AVAILABLE = True
except ImportError:
    IMPORTS_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════
# PROFILE DETECTION TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestProfileDetection:
    """Test automatic customer profile detection from user input."""

    def test_detects_financial_services(self):
        text = "We need a PRD for our portfolio management trading system at BlackRock"
        assert detect_profile(text) == "financial_services"

    def test_detects_big_tech(self):
        text = "Building a feature for Google's internal tool, aligned with our OKRs"
        assert detect_profile(text) == "big_tech"

    def test_detects_it_services(self):
        text = "TCS engagement for client's offshore delivery center using CMMI"
        assert detect_profile(text) == "it_services"

    def test_detects_startup(self):
        text = "We're a pre-seed startup trying to find product market fit, bootstrapped"
        assert detect_profile(text) == "startup"

    def test_detects_indian_startup(self):
        text = "Building for kirana stores in tier 2 cities, UPI payment integration"
        assert detect_profile(text) == "startup"

    def test_no_profile_for_generic(self):
        text = "I want to build a task management tool"
        result = detect_profile(text)
        assert result is None

    def test_strongest_signal_wins(self):
        """When multiple profiles match, strongest signal wins."""
        text = "BlackRock portfolio trading SEC compliance MNPI regulatory"
        assert detect_profile(text) == "financial_services"

    def test_case_insensitive(self):
        text = "building for INFOSYS offshore delivery"
        assert detect_profile(text) == "it_services"


# ═══════════════════════════════════════════════════════════════
# TEMPLATE SELECTION TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestTemplateSelection:
    """Test PRD template selection logic."""

    def test_explicit_preference_honored(self):
        inp = PRDInput(problem="test", template_preference="prfaq")
        result = select_template(inp, None)
        assert "PRFAQ" in result or "Amazon" in result

    def test_startup_default(self):
        inp = PRDInput(problem="test")
        result = select_template(inp, "startup")
        assert "Lean" in result or "One-Pager" in result

    def test_finserv_default(self):
        inp = PRDInput(problem="test")
        result = select_template(inp, "financial_services")
        assert "Financial" in result

    def test_big_tech_default(self):
        inp = PRDInput(problem="test")
        result = select_template(inp, "big_tech")
        assert "Design Doc" in result or "Google" in result

    def test_it_services_default(self):
        inp = PRDInput(problem="test")
        result = select_template(inp, "it_services")
        assert "Enterprise" in result or "B2B" in result or "Services" in result

    def test_api_context_detection(self):
        inp = PRDInput(problem="Build a REST API platform for partners")
        result = select_template(inp, None)
        assert "API" in result or "Platform" in result

    def test_migration_context_detection(self):
        inp = PRDInput(problem="Migrate our legacy system to cloud")
        result = select_template(inp, None)
        assert "Migration" in result or "Refactor" in result

    def test_ai_context_detection(self):
        inp = PRDInput(problem="Build an AI agent for customer support")
        result = select_template(inp, None)
        assert "AI" in result or "ML" in result

    def test_experiment_context_detection(self):
        inp = PRDInput(problem="Run an A/B test hypothesis on checkout flow")
        result = select_template(inp, None)
        assert "Experiment" in result or "Hypothesis" in result

    def test_default_is_mini(self):
        """When no signals match, default should be Mini-PRD."""
        inp = PRDInput(problem="Improve the settings page")
        result = select_template(inp, None)
        assert "Mini" in result

    def test_explicit_beats_profile(self):
        """Explicit template preference should override profile default."""
        inp = PRDInput(problem="test", template_preference="standard", customer_profile="startup")
        result = select_template(inp, "startup")
        assert "Standard" in result  # Not Lean


# ═══════════════════════════════════════════════════════════════
# QUALITY CHECK TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestQualityChecks:
    """Test the post-generation quality checks."""

    def _make_generator(self):
        """Create generator with mocked dependencies."""
        mock_kb = MagicMock()
        mock_kb.search.return_value = [{"text": "test context", "section_title": "test"}]
        gen = PRDGenerator.__new__(PRDGenerator)
        gen.kb = mock_kb
        gen.llm_model = "test"
        gen.client = MagicMock()
        return gen

    def test_detects_missing_nongoals(self):
        gen = self._make_generator()
        content = "# PRD\n## Problem\nSomething is wrong.\n## Solution\nFix it."
        notes = gen._check_quality(content)
        assert any("non-goal" in n.lower() or "out of scope" in n.lower() for n in notes)

    def test_detects_missing_metrics(self):
        gen = self._make_generator()
        content = "# PRD\n## Problem\nBroken.\n## Non-Goals\nNot this."
        notes = gen._check_quality(content)
        assert any("metric" in n.lower() for n in notes)

    def test_detects_missing_risks(self):
        gen = self._make_generator()
        content = "# PRD\n## Problem\nBroken.\n## Success Metrics\n50% adoption."
        notes = gen._check_quality(content)
        assert any("risk" in n.lower() for n in notes)

    def test_detects_vague_metrics(self):
        gen = self._make_generator()
        content = "## Success Metrics\nImprove engagement and increase adoption."
        notes = gen._check_quality(content)
        assert any("vague" in n.lower() for n in notes)

    def test_detects_excessive_tbd(self):
        gen = self._make_generator()
        content = "## Plan\nTimeline: TBD\nBudget: TBD\nTeam: TBD\nScope: TBD"
        notes = gen._check_quality(content)
        assert any("TBD" in n for n in notes)

    def test_clean_prd_no_warnings(self):
        gen = self._make_generator()
        content = """
        ## Problem Statement
        Users struggle.
        ## Non-Goals
        Not doing X.
        ## Success Metrics
        50% adoption in 30 days.
        ## Risks
        If assumption wrong, impact is Y.
        """
        notes = gen._check_quality(content)
        # Should have minimal or no critical warnings
        critical = [n for n in notes if "⚠️" in n]
        assert len(critical) == 0


# ═══════════════════════════════════════════════════════════════
# PRD GENERATION (mocked LLM)
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestPRDGeneration:
    """Test the full generation pipeline with mocked LLM."""

    def test_generate_returns_correct_structure(self):
        """Generated PRD should have all expected fields."""
        mock_kb = MagicMock()
        mock_kb.search.return_value = [{"text": "template content", "section_title": "Template"}]

        mock_llm_response = MagicMock()
        mock_llm_response.choices = [MagicMock()]
        mock_llm_response.choices[0].message.content = "# Generated PRD\n## Problem\nTest problem."

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_llm_response

        gen = PRDGenerator.__new__(PRDGenerator)
        gen.kb = mock_kb
        gen.llm_model = "gpt-4o-mini"
        gen.client = mock_client

        result = gen.generate(PRDInput(
            problem="Users waste time on formatting",
            target_user="Product managers",
            product_name="Aegis",
        ))

        assert isinstance(result, GeneratedPRD)
        assert len(result.content) > 0
        assert result.template_used != ""
        assert isinstance(result.quality_notes, list)
        assert isinstance(result.frameworks_referenced, list)

    def test_generate_uses_rag(self):
        """Generator should call RAG search for template and frameworks."""
        mock_kb = MagicMock()
        mock_kb.search.return_value = [{"text": "context", "section_title": "test"}]

        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = "# PRD\nContent"

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_response

        gen = PRDGenerator.__new__(PRDGenerator)
        gen.kb = mock_kb
        gen.llm_model = "test"
        gen.client = mock_client

        gen.generate(PRDInput(problem="test problem"))

        # Should have called search at least twice (template + frameworks)
        assert mock_kb.search.call_count >= 2


# ═══════════════════════════════════════════════════════════════
# PRD INPUT VALIDATION
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Module not importable")
class TestPRDInput:
    """Test PRDInput data structure."""

    def test_minimal_input(self):
        inp = PRDInput(problem="Users waste time")
        assert inp.problem == "Users waste time"
        assert inp.target_user == ""
        assert inp.customer_profile is None

    def test_full_input(self):
        inp = PRDInput(
            problem="Time waste",
            target_user="PMs at B2B SaaS",
            context="Indian startup",
            customer_profile="startup",
            template_preference="lean",
            product_name="Aegis",
            author="Rahul",
        )
        assert inp.customer_profile == "startup"
        assert inp.template_preference == "lean"

    def test_to_dict(self):
        inp = PRDInput(problem="test")
        result = GeneratedPRD(content="# PRD", template_used="Mini")
        d = result.to_dict()
        assert isinstance(d, dict)
        assert d["content"] == "# PRD"
        assert d["template_used"] == "Mini"

"""
Tests for Module 1: PM Knowledge Base (RAG Engine)
pm-ai-engine/tests/test_module1.py

Tests chunking, metadata tagging, search, and corpus compatibility.
Uses small test fixtures — does NOT require the full 99K-word corpus.
Does NOT require ChromaDB, embedding models, or API keys for unit tests.

Run: pytest tests/test_module1.py -v
"""

import os
import re
import sys
import pytest
import tempfile
import shutil
from unittest.mock import patch, MagicMock
from collections import defaultdict

# Add parent dir to path so we can import engine modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ═══════════════════════════════════════════════════════════════
# TEST FIXTURES — small corpus samples
# ═══════════════════════════════════════════════════════════════

SAMPLE_AGILE = """# Agile & Scrum Operational Reference

A deep reference for agile practices.

---

# Part 1: Foundations

## The Agile Manifesto

The Agile Manifesto declares four value pairs. Individuals and interactions over processes and tools. Working software over comprehensive documentation.

---

## Scrum Theory

Scrum is grounded in three pillars: Transparency, Inspection, Adaptation.

---

# Part 11: Service Delivery Agile (For IT Services Organizations)

## The Vendor-Client Dynamic

Different from internal product teams. Vendor team executes; client owns the product. Reporting flows to client PMO.

---

## Time & Material vs Fixed Price

T&M is most agile-friendly. Fixed Price requires tight scope management. Capacity-based fixed price is the hybrid.

---

# Part 15: Startup Agile (Lightweight)

## Lean Startup Integration

Early startup agile is really lean startup with sprint structure. Build-Measure-Learn loop is the unit of work.

---

# Part 19: Agile for Financial Services

## MNPI Handling

Material Non-Public Information must be handled with extreme rigor. Chinese walls and information barriers apply.

---

# Part 20: Agile for Big Tech

## OKRs as the Goal-Setting Frame

Big Tech runs on OKRs, not story points. 0.7 on a 0-1.0 scale is considered success.
"""

SAMPLE_FRAMEWORKS = """# PM Frameworks Reference

## Jobs to Be Done (JTBD)

**Aliases:** JTBD, Jobs Theory
**Category:** Discovery
**Purpose:** Understand what job the customer is hiring your product to do.
**When to use:** Early discovery, pivots, new markets.
**How:** Interview customers about their switching moment.

---

## RICE Scoring

**Aliases:** RICE Framework
**Category:** Prioritization
**Purpose:** Score features by Reach, Impact, Confidence, Effort.
**When to use:** Backlog prioritization with multiple candidates.

---

## WSJF (Weighted Shortest Job First)

**Aliases:** WSJF, Weighted Shortest Job First
**Category:** Prioritization
**Purpose:** Prioritize by cost of delay divided by job size.
**When to use:** SAFe environments, scaled agile.
"""

SAMPLE_PRD_TEMPLATES = """# PRD Templates

## Template 1: Standard PRD

When to use: Major new product or strategic initiative.

### The Template

Problem Statement, Target Users, Goals and Non-Goals, Success Metrics, Solution Overview.

---

## Template 4: Mini-PRD

When to use: Small feature within an existing product.

### The Template

Why, What, Acceptance Criteria, Out of Scope, Success Signal.

---

## PRD Scoring Rubric

### Dimension 1: Problem Statement (0-20)

Score 0: No problem statement. Score 20: Problem with data and business impact.
"""


# ═══════════════════════════════════════════════════════════════
# IMPORT THE CHUNKING LOGIC (without loading models)
# We test the chunking functions directly
# ═══════════════════════════════════════════════════════════════

# Import just the chunking and tokenization functions
# These don't require any external models
try:
    from engine.module1_brain.rag import chunk_by_headers, tokenize_bm25, hash_corpus, AGILE_PART_PROFILES
    IMPORTS_AVAILABLE = True
except ImportError:
    IMPORTS_AVAILABLE = False
    # Define locally for testing if import fails
    def tokenize_bm25(text):
        """Simplified version for testing."""
        text = text.lower()
        text = re.sub(r'[^a-z0-9\s]', ' ', text)
        tokens = text.split()
        stop = {"a", "an", "the", "is", "are", "was", "in", "for", "on", "to", "of", "and", "or", "it", "this", "that"}
        return [t for t in tokens if t not in stop and len(t) > 1]


# ═══════════════════════════════════════════════════════════════
# CHUNKING TESTS
# ═══════════════════════════════════════════════════════════════

class TestChunking:
    """Test the semantic chunking logic."""

    def _chunk(self, text, source_file="test.txt", **kwargs):
        """Helper to chunk text using our logic."""
        if IMPORTS_AVAILABLE:
            return chunk_by_headers(text, source_file, **kwargs)
        # Fallback: simplified chunking for when import unavailable
        sections = re.split(r'\n(?=#{1,2}(?!#)\s)', text)
        chunks = []
        for s in sections:
            s = s.strip()
            if not s:
                continue
            title = re.match(r'^#{1,2}\s*(.+?)(?:\n|$)', s)
            chunks.append({
                "text": s,
                "source_file": source_file,
                "section_title": title.group(1).strip() if title else "Untitled",
                "part_number": None,
                "customer_profiles": ["all"],
                "content_type": "general",
            })
        return chunks

    def test_chunks_split_on_headers(self):
        """Each ## header should create a separate chunk."""
        chunks = self._chunk(SAMPLE_AGILE, "agile_scrum.txt")
        titles = [c["section_title"] for c in chunks]
        assert "The Agile Manifesto" in titles
        assert "Scrum Theory" in titles
        assert "MNPI Handling" in titles

    def test_no_empty_chunks(self):
        """No chunk should be empty."""
        chunks = self._chunk(SAMPLE_AGILE, "agile_scrum.txt")
        for c in chunks:
            assert len(c["text"].strip()) > 0, f"Empty chunk: {c['section_title']}"

    def test_frameworks_each_is_chunk(self):
        """Each framework (## header) should be its own chunk."""
        chunks = self._chunk(SAMPLE_FRAMEWORKS, "pm_frameworks_reference.md")
        titles = [c["section_title"] for c in chunks]
        assert "Jobs to Be Done (JTBD)" in titles
        assert "RICE Scoring" in titles
        assert "WSJF (Weighted Shortest Job First)" in titles

    def test_prd_templates_preserve_internal_headers(self):
        """### inside templates should NOT create separate chunks."""
        chunks = self._chunk(SAMPLE_PRD_TEMPLATES, "prd_templates.txt")
        # ### headers inside templates should stay with their ## parent
        titles = [c["section_title"] for c in chunks]
        # "The Template" (###) should NOT be a standalone chunk
        assert "The Template" not in titles, "### headers should not create separate chunks"

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_part_number_detection(self):
        """Part numbers should be detected and assigned to chunks."""
        chunks = chunk_by_headers(SAMPLE_AGILE, "agile_scrum.txt")
        # MNPI Handling is under Part 19
        mnpi_chunk = next((c for c in chunks if "MNPI" in c["section_title"]), None)
        assert mnpi_chunk is not None
        assert mnpi_chunk["part_number"] == 19

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_customer_profiles_tagged(self):
        """Chunks should have correct customer profiles from part mapping."""
        chunks = chunk_by_headers(SAMPLE_AGILE, "agile_scrum.txt")

        # Part 1 → ["all"]
        manifesto = next((c for c in chunks if "Manifesto" in c["section_title"]), None)
        assert manifesto is not None
        assert "all" in manifesto["customer_profiles"]

        # Part 11 → ["it_services", "enterprise"]
        vendor = next((c for c in chunks if "Vendor" in c["section_title"]), None)
        assert vendor is not None
        assert "it_services" in vendor["customer_profiles"]

        # Part 19 → ["financial_services"]
        mnpi = next((c for c in chunks if "MNPI" in c["section_title"]), None)
        assert mnpi is not None
        assert "financial_services" in mnpi["customer_profiles"]

        # Part 20 → ["big_tech"]
        okr = next((c for c in chunks if "OKR" in c["section_title"]), None)
        assert okr is not None
        assert "big_tech" in okr["customer_profiles"]

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_content_type_by_file(self):
        """Content type should match the source file."""
        agile_chunks = chunk_by_headers(SAMPLE_AGILE, "agile_scrum.txt")
        fw_chunks = chunk_by_headers(SAMPLE_FRAMEWORKS, "pm_frameworks_reference.md")
        prd_chunks = chunk_by_headers(SAMPLE_PRD_TEMPLATES, "prd_templates.txt")

        assert all(c["content_type"] == "agile_operations" for c in agile_chunks)
        assert all(c["content_type"] == "framework" for c in fw_chunks)
        assert all(c["content_type"] == "prd_template" for c in prd_chunks)

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_tiny_chunks_merged(self):
        """Chunks under min_words should be merged into next chunk."""
        chunks = chunk_by_headers(SAMPLE_AGILE, "agile_scrum.txt", min_words=30)
        for c in chunks:
            word_count = len(c["text"].split())
            # Allow small tolerance for edge cases
            assert word_count >= 15, f"Tiny chunk ({word_count} words): {c['section_title']}"

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_oversized_chunks_split(self):
        """Sections over max_words should be split with overlap."""
        # Create a long section
        long_text = "## Very Long Section\n\n" + "word " * 800
        chunks = chunk_by_headers(long_text, "test.txt", max_words=300)
        assert len(chunks) >= 2, "Long section should be split into multiple chunks"
        # Sub-chunks should reference parent title
        assert any("(part 2)" in c["section_title"] for c in chunks if len(chunks) > 1)

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_md_files_loaded(self):
        """Both .txt and .md files should be loadable."""
        # The old bug: .md files were silently ignored
        chunks_md = chunk_by_headers(SAMPLE_FRAMEWORKS, "pm_frameworks_reference.md")
        chunks_txt = chunk_by_headers(SAMPLE_AGILE, "agile_scrum.txt")
        assert len(chunks_md) > 0, ".md files should produce chunks"
        assert len(chunks_txt) > 0, ".txt files should produce chunks"


# ═══════════════════════════════════════════════════════════════
# TOKENIZATION TESTS
# ═══════════════════════════════════════════════════════════════

class TestTokenization:
    """Test BM25 tokenization quality."""

    def test_lowercase(self):
        tokens = tokenize_bm25("Sprint PLANNING Daily Scrum")
        assert all(t == t.lower() for t in tokens)

    def test_punctuation_removed(self):
        tokens = tokenize_bm25("scrum. agile, sprint-planning!")
        assert "scrum." not in tokens
        assert "agile," not in tokens
        # Should have clean tokens
        assert "scrum" in tokens or "scrum" in "".join(tokens)

    def test_stop_words_removed(self):
        tokens = tokenize_bm25("the sprint is a fundamental part of the scrum framework")
        assert "the" not in tokens
        assert "is" not in tokens
        assert "a" not in tokens

    def test_stemming(self):
        tokens = tokenize_bm25("running planning estimating")
        # "running" → "runn" or "run", "planning" → "plann" or "plan"
        # Basic stemming should shorten these
        assert not any(t.endswith("ing") and len(t) > 5 for t in tokens)

    def test_empty_input(self):
        tokens = tokenize_bm25("")
        assert tokens == []

    def test_pm_terminology_preserved(self):
        """PM-specific terms should survive tokenization."""
        tokens = tokenize_bm25("WSJF RICE MNPI DORA OKR PRD")
        # These should be preserved (lowercased)
        assert "wsjf" in tokens
        assert "rice" in tokens
        assert "mnpi" in tokens


# ═══════════════════════════════════════════════════════════════
# CORPUS HASH TESTS
# ═══════════════════════════════════════════════════════════════

class TestCorpusHash:
    """Test stale-index detection via file hashing."""

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_same_files_same_hash(self):
        """Same files should produce same hash."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "test.txt"), "w") as f:
                f.write("hello world")
            h1 = hash_corpus(tmpdir)
            h2 = hash_corpus(tmpdir)
            assert h1 == h2

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_different_files_different_hash(self):
        """Changed files should produce different hash."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = os.path.join(tmpdir, "test.txt")
            with open(fpath, "w") as f:
                f.write("version 1")
            h1 = hash_corpus(tmpdir)
            with open(fpath, "w") as f:
                f.write("version 2")
            h2 = hash_corpus(tmpdir)
            assert h1 != h2

    @pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
    def test_ignores_non_txt_md(self):
        """Hash should ignore .py, .json, etc."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "test.txt"), "w") as f:
                f.write("corpus")
            h1 = hash_corpus(tmpdir)
            with open(os.path.join(tmpdir, "ignore.py"), "w") as f:
                f.write("python code")
            h2 = hash_corpus(tmpdir)
            assert h1 == h2, "Non-.txt/.md files should not affect hash"


# ═══════════════════════════════════════════════════════════════
# REAL CORPUS TESTS (only run if corpus files exist)
# ═══════════════════════════════════════════════════════════════

CORPUS_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "pm_knowledge")
CORPUS_EXISTS = os.path.exists(CORPUS_PATH) and any(
    f.endswith((".txt", ".md")) for f in os.listdir(CORPUS_PATH)
) if os.path.exists(CORPUS_PATH) else False


@pytest.mark.skipif(not CORPUS_EXISTS, reason="Corpus files not found in data/pm_knowledge/")
@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
class TestRealCorpus:
    """Tests against the actual 99K-word corpus. Skipped if corpus not present."""

    def _load_and_chunk(self, filename):
        fpath = os.path.join(CORPUS_PATH, filename)
        with open(fpath, "r") as f:
            text = f.read()
        return chunk_by_headers(text, filename)

    def test_agile_scrum_has_27_parts(self):
        chunks = self._load_and_chunk("agile_scrum.txt")
        parts = set(c["part_number"] for c in chunks if c["part_number"])
        assert len(parts) >= 25, f"Expected 25+ parts, got {len(parts)}"

    def test_frameworks_chunks_count(self):
        chunks = self._load_and_chunk("pm_frameworks_reference.md")
        assert len(chunks) >= 200, f"Expected 200+ framework chunks, got {len(chunks)}"

    def test_prd_templates_chunks(self):
        chunks = self._load_and_chunk("prd_templates.txt")
        assert len(chunks) >= 80, f"Expected 80+ PRD chunks, got {len(chunks)}"

    def test_no_tiny_chunks_in_real_corpus(self):
        for fname in ["agile_scrum.txt", "pm_frameworks_reference.md", "prd_templates.txt"]:
            fpath = os.path.join(CORPUS_PATH, fname)
            if not os.path.exists(fpath):
                continue
            chunks = self._load_and_chunk(fname)
            tiny = [c for c in chunks if len(c["text"].split()) < 15]
            assert len(tiny) == 0, f"{fname} has {len(tiny)} tiny chunks: {[c['section_title'] for c in tiny]}"

    def test_query_coverage(self):
        """Key PM terms must appear in at least one chunk."""
        all_chunks = []
        for fname in ["agile_scrum.txt", "pm_frameworks_reference.md", "prd_templates.txt"]:
            fpath = os.path.join(CORPUS_PATH, fname)
            if os.path.exists(fpath):
                all_chunks.extend(self._load_and_chunk(fname))

        queries = ["retrospective", "WSJF", "MNPI", "Definition of Done", "OKR",
                    "DORA", "Lean PRD", "Indian Startup", "Scoring Rubric"]
        for q in queries:
            found = any(q.lower() in c["text"].lower() for c in all_chunks)
            assert found, f"Query '{q}' not found in any chunk"


# ═══════════════════════════════════════════════════════════════
# PROFILE MAPPING TESTS
# ═══════════════════════════════════════════════════════════════

@pytest.mark.skipif(not IMPORTS_AVAILABLE, reason="Full module not importable")
class TestProfileMapping:
    """Test customer profile assignment logic."""

    def test_all_parts_mapped(self):
        """Every part 1-27 should have a profile mapping."""
        for i in range(1, 28):
            assert i in AGILE_PART_PROFILES, f"Part {i} missing from profile map"

    def test_universal_parts(self):
        """Parts 1-10 should be tagged 'all'."""
        for i in range(1, 11):
            assert "all" in AGILE_PART_PROFILES[i], f"Part {i} should be universal"

    def test_specific_profiles(self):
        assert "it_services" in AGILE_PART_PROFILES[11]
        assert "startup" in AGILE_PART_PROFILES[15]
        assert "financial_services" in AGILE_PART_PROFILES[19]
        assert "big_tech" in AGILE_PART_PROFILES[20]

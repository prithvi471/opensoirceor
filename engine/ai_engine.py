"""
Aegis PM — AI Engine Orchestrator
pm-ai-engine/engine/ai_engine.py

Wires the seven modules behind a single LLMClient so every model call goes through
the audited path (redaction + audit log).

Public surface (Phase 1, the focused product):
  - generate_prd       — Module 2
  - analyze_prd        — Module 3 (the wedge)
  - search_knowledge   — Module 1

Experimental surface (gated behind feature flags — see EXPERIMENTAL.md in each module):
  - break_down_prd     — Module 4
  - assign_tasks       — Module 5
  - plan_resources     — Module 6
  - track_sprint       — Module 7
"""

import os
import logging
from dataclasses import dataclass, field, asdict
from typing import Optional

from engine.llm_client import LLMClient, create_llm_client
from engine.module1_brain.rag import PMKnowledgeBase
from engine.module2_generator.prd_generator import PRDGenerator, PRDInput, GeneratedPRD
from engine.module3_analyzer.prd_analyzer import PRDAnalyzer
from engine.module4_tasks.task_breakdown import TaskBreakdown
from engine.module5_assignment.task_assigner import TaskAssigner, TeamMember, AssignmentResult
from engine.module6_resources.resource_planner import ResourcePlanner, ResourcePlan
from engine.module7_tracker.sprint_tracker import SprintTracker

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# Feature flags (Phase 1: only Modules 1-3 are production)
# ═══════════════════════════════════════════════════════════════

EXPERIMENTAL_FLAG = "AEGIS_ENABLE_EXPERIMENTAL"


def _experimental_enabled() -> bool:
    return os.environ.get(EXPERIMENTAL_FLAG, "").lower() in ("1", "true", "yes", "on")


class ExperimentalModuleError(RuntimeError):
    """Raised when an experimental module is invoked without the opt-in flag."""


# ═══════════════════════════════════════════════════════════════
# Result container
# ═══════════════════════════════════════════════════════════════

@dataclass
class PipelineResult:
    prd: dict = field(default_factory=dict)
    analysis: dict = field(default_factory=dict)
    breakdown: dict = field(default_factory=dict)
    assignments: dict = field(default_factory=dict)
    resource_plan: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)

    def to_dict(self): return asdict(self)


# ═══════════════════════════════════════════════════════════════
# Engine
# ═══════════════════════════════════════════════════════════════

class AegisEngine:
    """
    Single entry point for the Aegis PM stack.

    Construction patterns:
      # Auto-detect provider from env (recommended)
      eng = AegisEngine()

      # Explicit
      eng = AegisEngine(llm_provider="anthropic", llm_model="claude-sonnet-4-20250514")

      # Inject a pre-built client (tests / advanced use)
      eng = AegisEngine(llm_client=my_client)
    """

    def __init__(
        self,
        llm_client: Optional[LLMClient] = None,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
        api_key: Optional[str] = None,
        knowledge_folder: str = "data/pm_knowledge",
    ):
        logger.info("🚀 Initializing Aegis PM Engine...")

        # ── Single shared LLM client (audited) ──
        if llm_client is None:
            llm_client = create_llm_client(
                provider=llm_provider, model=llm_model, api_key=api_key,
            )
        self.llm = llm_client

        # ── Knowledge base ──
        self.kb = PMKnowledgeBase(config={"knowledge_folder": knowledge_folder})

        # ── Production modules (Phase 1) ──
        self.prd_generator = PRDGenerator(knowledge_base=self.kb, llm_client=self.llm)
        self.prd_analyzer = PRDAnalyzer(knowledge_base=self.kb, llm_client=self.llm)

        # ── Experimental modules (Phase 2) ──
        # Constructed lazily so that the production surface still works even if
        # an experimental module has issues.
        self._task_breakdown = None
        self._task_assigner = None
        self._resource_planner = None
        self._sprint_tracker = None

        logger.info("✅ Aegis Engine ready (production: PRD generate + analyze)")

    # ───────────────────────────────────────────
    # Production API (Phase 1)
    # ───────────────────────────────────────────

    def generate_prd(self, **kwargs) -> GeneratedPRD:
        """Generate a PRD from minimal input. See PRDInput for fields."""
        return self.prd_generator.generate(PRDInput(**kwargs))

    def analyze_prd(self, prd_text: str, customer_profile: Optional[str] = None) -> dict:
        """Score a PRD on the 100-point rubric. The product wedge."""
        return self.prd_analyzer.analyze(prd_text, customer_profile=customer_profile)

    def scan_prd(self, prd_text: str) -> dict:
        """Free-tier structural scan (no LLM call)."""
        return self.prd_analyzer.scan(prd_text)

    def search_knowledge(self, query: str, k: int = 5, customer_profile: Optional[str] = None) -> list:
        """Direct access to the RAG knowledge base."""
        return self.kb.search(query, k=k, customer_profile=customer_profile)

    # ───────────────────────────────────────────
    # Experimental API (Phase 2 — opt-in)
    # ───────────────────────────────────────────

    def _require_experimental(self):
        if not _experimental_enabled():
            raise ExperimentalModuleError(
                f"Experimental module called without opt-in. "
                f"Set {EXPERIMENTAL_FLAG}=1 to enable. "
                f"See EXPERIMENTAL.md in the module folder for current limitations."
            )

    def break_down_prd(self, prd_text: str, **kwargs) -> dict:
        self._require_experimental()
        if self._task_breakdown is None:
            self._task_breakdown = TaskBreakdown(knowledge_base=self.kb, llm_client=self.llm)
        return self._task_breakdown.breakdown(prd_text, **kwargs)

    def assign_tasks(self, breakdown: dict, team: list, **kwargs) -> AssignmentResult:
        self._require_experimental()
        if self._task_assigner is None:
            self._task_assigner = TaskAssigner(knowledge_base=self.kb)
        return self._task_assigner.assign(tasks=breakdown, team=team, **kwargs)

    def plan_resources(self, breakdown: dict, assignments: dict, team: list, **kwargs) -> ResourcePlan:
        self._require_experimental()
        if self._resource_planner is None:
            self._resource_planner = ResourcePlanner(knowledge_base=self.kb)
        return self._resource_planner.plan(
            breakdown=breakdown, assignments=assignments, team=team, **kwargs
        )

    def new_sprint_tracker(self) -> SprintTracker:
        self._require_experimental()
        return SprintTracker(knowledge_base=self.kb, llm_client=self.llm)

    # ───────────────────────────────────────────
    # Full pipeline (experimental — for end-to-end demos only)
    # ───────────────────────────────────────────

    def run_full_pipeline(
        self,
        problem: str,
        target_user: str = "",
        context: str = "",
        team: Optional[list] = None,
        customer_profile: Optional[str] = None,
        template_preference: Optional[str] = None,
        product_name: str = "",
        author: str = "",
        sprint_length_weeks: int = 2,
        num_sprints: int = 6,
    ) -> PipelineResult:
        """
        End-to-end: PRD → Analyze → Breakdown → Assign → Plan.

        EXPERIMENTAL — modules 4-6 are not production-ready. Requires
        AEGIS_ENABLE_EXPERIMENTAL=1.
        """
        self._require_experimental()

        # Stage 1: PRD
        prd = self.prd_generator.generate(PRDInput(
            problem=problem, target_user=target_user, context=context,
            customer_profile=customer_profile, template_preference=template_preference,
            product_name=product_name, author=author,
        ))

        # Stage 2: Analyze
        analysis = self.prd_analyzer.analyze(prd.content, customer_profile=prd.customer_profile)

        # Stage 3: Breakdown
        if self._task_breakdown is None:
            self._task_breakdown = TaskBreakdown(knowledge_base=self.kb, llm_client=self.llm)
        breakdown = self._task_breakdown.breakdown(
            prd.content, sprint_length_weeks=sprint_length_weeks,
            team_size=len(team) if team else 5,
        )

        # Stage 4: Assignment
        assignments = AssignmentResult()
        if team:
            if self._task_assigner is None:
                self._task_assigner = TaskAssigner(knowledge_base=self.kb)
            assignments = self._task_assigner.assign(tasks=breakdown, team=team)

        # Stage 5: Resource plan
        plan = ResourcePlan()
        if team:
            if self._resource_planner is None:
                self._resource_planner = ResourcePlanner(knowledge_base=self.kb)
            plan = self._resource_planner.plan(
                breakdown=breakdown, assignments=assignments.to_dict(),
                team=team, sprint_length_weeks=sprint_length_weeks,
                num_sprints=num_sprints, customer_profile=prd.customer_profile,
            )

        summary = {
            "profile": prd.customer_profile,
            "template": prd.template_used,
            "prd_score": analysis.get("total_score"),
            "prd_rating": analysis.get("rating"),
            "epics": len(breakdown.get("epics", [])),
            "stories": breakdown.get("summary", {}).get("total_stories", 0),
            "points": breakdown.get("summary", {}).get("total_story_points", 0),
            "assigned": len(assignments.assignments),
            "unassigned": len(assignments.unassigned),
            "timeline_weeks": plan.timeline_weeks if team else None,
            "quality_notes": prd.quality_notes,
            "risks": plan.risks[:5] if team else [],
        }

        return PipelineResult(
            prd=prd.to_dict(), analysis=analysis,
            breakdown=breakdown, assignments=assignments.to_dict(),
            resource_plan=plan.to_dict() if team else {}, summary=summary,
        )

    # ───────────────────────────────────────────
    # Health
    # ───────────────────────────────────────────

    def health_check(self) -> dict:
        return {
            "knowledge_base": self.kb.get_stats(),
            "llm": self.llm.get_info(),
            "experimental_enabled": _experimental_enabled(),
            "status": "ready",
        }

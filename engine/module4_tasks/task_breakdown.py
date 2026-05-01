"""
Aegis PM — Task Breakdown (Module 4)
pm-ai-engine/engine/module4_tasks/task_breakdown.py

Decomposes PRDs into: Epic → Story → Task
Uses RAG for story-splitting techniques (SPIDR, INVEST from agile_scrum.txt).
"""

import re
import json
import logging
from typing import Optional
from datetime import datetime

logger = logging.getLogger(__name__)

POINT_SCALE = [1, 2, 3, 5, 8, 13, 21]
PRIORITIES = {
    "P0": {"label": "Critical", "weight": 4},
    "P1": {"label": "High", "weight": 3},
    "P2": {"label": "Medium", "weight": 2},
    "P3": {"label": "Low", "weight": 1},
}
COMPLEXITY_SIGNALS = {
    "high": ["integration", "migration", "security", "compliance", "distributed",
             "real-time", "algorithm", "ml model", "multi-tenant", "payment", "legacy"],
    "medium": ["api", "database", "workflow", "notification", "dashboard",
               "search", "filter", "export", "reporting", "admin"],
    "low": ["ui change", "copy change", "label", "tooltip", "toggle",
            "checkbox", "sort", "pagination", "error message"],
}


class TaskBreakdown:
    """
    Decomposes PRDs into structured work items.
    
    Usage:
        tb = TaskBreakdown(knowledge_base=kb, llm_client=llm)
        result = tb.breakdown(prd_text, sprint_length_weeks=2, team_size=5)
    """
    
    def __init__(self, knowledge_base=None, llm_client=None):
        self.kb = knowledge_base
        self.llm = llm_client
        logger.info("✅ Task Breakdown initialized")
    
    def _estimate_complexity(self, text: str) -> str:
        text_lower = text.lower()
        high = sum(1 for s in COMPLEXITY_SIGNALS["high"] if s in text_lower)
        med = sum(1 for s in COMPLEXITY_SIGNALS["medium"] if s in text_lower)
        if high >= 2: return "high"
        elif high >= 1 or med >= 2: return "medium"
        return "medium"
    
    def _estimate_points(self, complexity: str) -> int:
        base = {"low": 2, "medium": 5, "high": 8}
        raw = base.get(complexity, 5)
        for p in POINT_SCALE:
            if raw <= p: return p
        return POINT_SCALE[-1]
    
    def _detect_categories(self, text: str) -> list[str]:
        text_lower = text.lower()
        mapping = {
            "frontend": ["ui", "frontend", "react", "css", "component", "page", "form"],
            "backend": ["api", "backend", "endpoint", "server", "logic", "service"],
            "database": ["database", "schema", "migration", "query", "table", "sql"],
            "testing": ["test", "qa", "automation", "e2e", "unit test"],
            "infrastructure": ["deploy", "ci/cd", "docker", "kubernetes"],
            "security": ["security", "auth", "permission", "encryption", "oauth"],
            "ml_ai": ["ml", "ai", "model", "training", "inference", "llm"],
        }
        detected = [cat for cat, kws in mapping.items() if any(kw in text_lower for kw in kws)]
        return detected if detected else ["backend"]
    
    def _extract_requirements(self, prd_text: str) -> list[dict]:
        """Extract requirements from PRD text."""
        requirements = []
        
        # P0/P1/P2 tagged
        for priority, desc in re.findall(
            r'(?:^|\n)\s*[-*]?\s*\*?\*?(P[0-3])\*?\*?\s*[:\-—]\s*(.+?)(?:\n|$)',
            prd_text, re.IGNORECASE
        ):
            requirements.append({"description": desc.strip(), "priority": priority.upper(), "source": "priority_tag"})
        
        # Acceptance criteria checkboxes
        for desc in re.findall(r'(?:^|\n)\s*[-*]\s*\[[ x]?\]\s*(.+?)(?:\n|$)', prd_text, re.IGNORECASE):
            requirements.append({"description": desc.strip(), "priority": "P0", "source": "acceptance_criteria"})
        
        # User stories
        for user, want, so_that in re.findall(
            r'[Aa]s\s+(?:a|an)\s+(.+?),\s*I\s+want\s+(?:to\s+)?(.+?)(?:,\s*so\s+that\s+(.+?))?(?:\.|$)', prd_text
        ):
            requirements.append({
                "description": f"As a {user}, I want to {want}" + (f", so that {so_that}" if so_that else ""),
                "priority": "P1", "source": "user_story",
            })
        
        # Deduplicate
        seen = set()
        unique = []
        for r in requirements:
            key = r["description"][:50].lower()
            if key not in seen:
                seen.add(key)
                unique.append(r)
        return unique
    
    def _build_llm_prompt(self, prd_text: str, config: dict) -> tuple[str, str]:
        system = """You are Aegis PM. Decompose PRDs into epics, stories, and tasks.
Output ONLY valid JSON. Rules:
1. Every story completable within one sprint
2. Stories >8 points must be split
3. Each task = 1-3 days for one engineer
4. Include testing and documentation tasks
5. Use Fibonacci points: 1, 2, 3, 5, 8, 13"""
        
        prompt = f"""Decompose this PRD:

{prd_text[:4000]}

Team size: {config.get('team_size', 5)}
Sprint: {config.get('sprint_length_weeks', 2)} weeks

Output JSON with epics[].stories[].tasks[] structure.
Include summary with total_epics, total_stories, total_tasks, total_story_points, estimated_sprints."""
        return system, prompt
    
    def breakdown(self, prd_text: str, sprint_length_weeks: int = 2,
                  team_size: int = 5, include_testing: bool = True,
                  include_docs: bool = True) -> dict:
        """Break down PRD into structured work items."""
        logger.info("🔨 Breaking down PRD...")
        config = {"sprint_length_weeks": sprint_length_weeks, "team_size": team_size,
                  "include_testing": include_testing, "include_docs": include_docs}
        
        requirements = self._extract_requirements(prd_text)
        logger.info(f"   Extracted {len(requirements)} requirements")
        
        # Try LLM first
        if self.llm:
            system, prompt = self._build_llm_prompt(prd_text, config)
            try:
                response = self.llm.generate(
                    system_prompt=system,
                    user_prompt=prompt,
                    temperature=0.3,
                    max_tokens=4000,
                    json_mode=True,
                    purpose="task_breakdown",
                )
                json_match = re.search(r'\{[\s\S]*\}', response)
                if json_match:
                    result = json.loads(json_match.group())
                    result["metadata"] = {"generated_at": datetime.now().isoformat(),
                                          "method": "llm", "requirements_extracted": len(requirements)}
                    logger.info(f"✅ Breakdown complete (LLM)")
                    return result
            except Exception as e:
                logger.warning(f"⚠️ LLM failed, using rule-based: {e}")
        
        # Rule-based fallback
        return self._rule_based_breakdown(requirements, prd_text, config)
    
    def _rule_based_breakdown(self, requirements: list, prd_text: str, config: dict) -> dict:
        if not requirements:
            for h in re.findall(r'^#{1,3}\s+(.+)$', prd_text, re.MULTILINE)[:10]:
                requirements.append({"description": h, "priority": "P1", "source": "header"})
        
        epics = []
        total_points = 0
        
        for epic_idx, (priority, reqs) in enumerate([
            ("P0", [r for r in requirements if r["priority"] == "P0"]),
            ("P1", [r for r in requirements if r["priority"] == "P1"]),
            ("P2", [r for r in requirements if r["priority"] in ("P2", "P3")]),
        ]):
            if not reqs: continue
            stories = []
            for req in reqs:
                complexity = self._estimate_complexity(req["description"])
                points = self._estimate_points(complexity)
                categories = self._detect_categories(req["description"])
                total_points += points
                
                tasks = [{"id": f"T{len(stories)+1}.1", "title": f"Implement: {req['description'][:60]}",
                          "estimated_hours": points * 2, "category": categories[0],
                          "skills_required": categories[:2]}]
                
                if config["include_testing"]:
                    tasks.append({"id": f"T{len(stories)+1}.2", "title": f"Test: {req['description'][:50]}",
                                  "estimated_hours": max(2, points), "category": "testing",
                                  "skills_required": ["testing"]})
                
                stories.append({
                    "id": f"S{epic_idx+1}.{len(stories)+1}", "title": req["description"][:100],
                    "description": req["description"], "story_points": points,
                    "priority": priority, "categories": categories, "complexity": complexity,
                    "acceptance_criteria": [f"Verify: {req['description'][:80]}"],
                    "dependencies": [], "tasks": tasks,
                })
            
            epics.append({"id": f"E{epic_idx+1}", "title": f"{PRIORITIES[priority]['label']} Priority Work",
                          "priority": priority, "stories": stories})
        
        velocity = config["team_size"] * 8
        total_stories = sum(len(e["stories"]) for e in epics)
        total_tasks = sum(len(s["tasks"]) for e in epics for s in e["stories"])
        
        result = {
            "epics": epics,
            "summary": {
                "total_epics": len(epics), "total_stories": total_stories,
                "total_tasks": total_tasks, "total_story_points": total_points,
                "estimated_sprints": max(1, round(total_points / velocity + 0.5)),
                "team_velocity_assumed": velocity,
            },
            "metadata": {"generated_at": datetime.now().isoformat(), "method": "rule_based",
                          "requirements_extracted": len(requirements)},
        }
        logger.info(f"✅ Breakdown: {total_stories} stories, {total_points} points")
        return result

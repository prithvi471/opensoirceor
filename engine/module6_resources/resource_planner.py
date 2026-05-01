"""
Aegis PM — Resource Planner (Module 6)
pm-ai-engine/engine/module6_resources/resource_planner.py

Pipeline: Assigned tasks + Team capacity + Timeline → Sprint allocation → Forecast → Risk analysis
Uses RAG for: capacity planning formulas, velocity patterns, sprint mechanics, forecasting methods
"""

import math
import logging
from typing import Optional
from dataclasses import dataclass, field, asdict
from collections import defaultdict

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# DATA STRUCTURES
# ═══════════════════════════════════════════════════════════════

@dataclass
class SprintPlan:
    """Plan for a single sprint."""
    sprint_number: int
    goal: str
    stories: list = field(default_factory=list)      # Story IDs and titles in this sprint
    total_points: int = 0
    total_hours: float = 0.0
    team_allocation: dict = field(default_factory=dict)  # person → hours assigned this sprint
    capacity_utilization: float = 0.0
    risks: list = field(default_factory=list)

    def to_dict(self): return asdict(self)


@dataclass
class ResourcePlan:
    """Complete resource and sprint plan."""
    sprints: list = field(default_factory=list)       # List of SprintPlan dicts
    total_sprints: int = 0
    total_story_points: int = 0
    total_hours: float = 0.0
    timeline_weeks: int = 0
    team_summary: dict = field(default_factory=dict)
    forecast: dict = field(default_factory=dict)      # Probabilistic forecast
    risks: list = field(default_factory=list)
    recommendations: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def to_dict(self): return asdict(self)


# ═══════════════════════════════════════════════════════════════
# RESOURCE PLANNER
# ═══════════════════════════════════════════════════════════════

class ResourcePlanner:
    """
    Plans resource allocation across sprints with capacity-aware scheduling.
    
    Usage:
        planner = ResourcePlanner(knowledge_base=kb)
        plan = planner.plan(
            breakdown=task_breakdown_result.to_dict(),
            assignments=assignment_result.to_dict(),
            team=team_members,
            sprint_length_weeks=2,
            num_sprints=6,
        )
        for sprint in plan.sprints:
            print(f"Sprint {sprint['sprint_number']}: {sprint['goal']}")
            print(f"  Points: {sprint['total_points']}, Utilization: {sprint['capacity_utilization']:.0%}")
    """

    def __init__(self, knowledge_base=None):
        self.kb = knowledge_base
        logger.info("✅ Resource Planner ready")

    def plan(
        self,
        breakdown: dict,
        assignments: dict,
        team: list,
        sprint_length_weeks: int = 2,
        num_sprints: int = 6,
        velocity_override: Optional[int] = None,
        buffer_percentage: float = 0.15,      # 15% buffer for unplanned work
        customer_profile: Optional[str] = None,
    ) -> ResourcePlan:
        """
        Create a sprint-by-sprint resource plan.
        
        Args:
            breakdown: TaskBreakdownResult.to_dict()
            assignments: AssignmentResult.to_dict()
            team: List of TeamMember objects
            sprint_length_weeks: Sprint duration
            num_sprints: Planning horizon
            velocity_override: Override calculated velocity
            buffer_percentage: Reserve capacity for bugs/interruptions (from agile_scrum.txt Part 17)
            customer_profile: For RAG context
        """
        logger.info(f"📊 Planning resources: {num_sprints} sprints × {sprint_length_weeks} weeks...")

        # ── Calculate team capacity per sprint ──
        team_capacity = self._calculate_capacity(team, sprint_length_weeks, buffer_percentage)
        total_capacity_hours = sum(c["effective_hours"] for c in team_capacity.values())
        
        # ── Extract stories with assignments ──
        stories = self._extract_stories_with_assignments(breakdown, assignments)
        total_points = sum(s.get("story_points", 0) for s in stories)
        total_hours = sum(s.get("total_hours", 0) for s in stories)

        # ── Calculate velocity ──
        if velocity_override:
            velocity = velocity_override
        else:
            velocity = self._estimate_velocity(total_capacity_hours, stories)

        # ── Allocate stories to sprints ──
        sprints = self._allocate_to_sprints(
            stories, team_capacity, velocity, num_sprints, sprint_length_weeks,
        )

        # ── Forecast ──
        forecast = self._generate_forecast(total_points, velocity, num_sprints)

        # ── Risk analysis ──
        risks = self._analyze_risks(sprints, team_capacity, stories, assignments)

        # ── Recommendations ──
        recommendations = self._generate_recommendations(
            sprints, team_capacity, forecast, risks, customer_profile,
        )

        # ── Team summary ──
        team_summary = {}
        for member in team:
            cap = team_capacity.get(member.id, {})
            total_assigned = sum(
                s.get("assigned_hours", {}).get(member.id, 0) 
                for s in sprints
            )
            team_summary[member.name] = {
                "role": member.role,
                "seniority": member.seniority,
                "capacity_per_sprint": cap.get("effective_hours", 0),
                "total_assigned": round(total_assigned, 1),
                "sprints_active": sum(
                    1 for s in sprints 
                    if s.get("team_allocation", {}).get(member.name, 0) > 0
                ),
            }

        needed_sprints = math.ceil(total_points / max(velocity, 1))
        timeline_weeks = needed_sprints * sprint_length_weeks

        result = ResourcePlan(
            sprints=[s for s in sprints],
            total_sprints=len(sprints),
            total_story_points=total_points,
            total_hours=round(total_hours, 1),
            timeline_weeks=timeline_weeks,
            team_summary=team_summary,
            forecast=forecast,
            risks=risks,
            recommendations=recommendations,
            metadata={
                "velocity": velocity,
                "sprint_length_weeks": sprint_length_weeks,
                "buffer_percentage": buffer_percentage,
                "total_capacity_per_sprint": round(total_capacity_hours, 1),
            },
        )

        logger.info(
            f"✅ Plan complete: {len(sprints)} sprints, {total_points} points, "
            f"~{timeline_weeks} weeks, velocity {velocity}"
        )
        return result

    # ───────────────────────────────────────────
    # Capacity Calculation
    # ───────────────────────────────────────────

    def _calculate_capacity(self, team: list, sprint_weeks: int, buffer: float) -> dict:
        """
        Calculate effective capacity per team member per sprint.
        
        Formula from agile_scrum.txt Part 4:
        Effective = (available_hours) × focus_factor × (1 - buffer)
        
        Focus factor accounts for meetings, context-switching, overhead.
        Typical: 60-80% (we use 70% as default).
        """
        FOCUS_FACTOR = 0.70  # 30% lost to meetings, Slack, context switching
        capacity = {}

        for member in team:
            raw = member.capacity_hours_per_sprint
            effective = raw * FOCUS_FACTOR * (1 - buffer)

            # Seniority adjustment (seniors spend more time reviewing, mentoring)
            if member.seniority == "lead":
                effective *= 0.7   # 30% to leadership
            elif member.seniority == "senior":
                effective *= 0.85  # 15% to mentoring/review

            capacity[member.id] = {
                "name": member.name,
                "raw_hours": raw,
                "effective_hours": round(effective, 1),
                "focus_factor": FOCUS_FACTOR,
                "buffer": buffer,
                "role": member.role,
            }

        return capacity

    # ───────────────────────────────────────────
    # Story Extraction
    # ───────────────────────────────────────────

    def _extract_stories_with_assignments(self, breakdown: dict, assignments: dict) -> list:
        """Merge stories with their task assignments."""
        # Build assignment map: task_id → assignee
        assignment_map = {}
        for a in assignments.get("assignments", []):
            assignment_map[a["task_id"]] = {
                "assignee_id": a["assignee_id"],
                "assignee_name": a["assignee_name"],
                "hours": a["estimated_hours"],
            }

        stories = []
        for epic in breakdown.get("epics", []):
            for story in epic.get("stories", []):
                story_hours = 0
                assignees = {}
                for task in story.get("tasks", []):
                    tid = task.get("id", "")
                    if tid in assignment_map:
                        a = assignment_map[tid]
                        story_hours += a["hours"]
                        aid = a["assignee_id"]
                        assignees[aid] = assignees.get(aid, 0) + a["hours"]

                stories.append({
                    "id": story.get("id", ""),
                    "title": story.get("title", ""),
                    "story_points": story.get("story_points", 0),
                    "priority": story.get("priority", "P1"),
                    "dependencies": story.get("dependencies", []),
                    "total_hours": story_hours,
                    "assigned_hours": assignees,
                    "epic_title": epic.get("title", ""),
                })

        return stories

    # ───────────────────────────────────────────
    # Velocity Estimation
    # ───────────────────────────────────────────

    def _estimate_velocity(self, capacity_hours: float, stories: list) -> int:
        """
        Estimate velocity from capacity and story size distribution.
        
        Simple approach: avg_hours_per_point from stories, then capacity / avg.
        More sophisticated: Monte Carlo from agile_scrum.txt Part 21.
        """
        if not stories:
            return 30  # Default

        total_pts = sum(s["story_points"] for s in stories)
        total_hrs = sum(s["total_hours"] for s in stories)

        if total_pts == 0 or total_hrs == 0:
            return 30

        hours_per_point = total_hrs / total_pts
        velocity = int(capacity_hours / max(hours_per_point, 1))
        return max(5, min(velocity, 100))  # Sanity bounds

    # ───────────────────────────────────────────
    # Sprint Allocation
    # ───────────────────────────────────────────

    def _allocate_to_sprints(
        self, stories: list, team_capacity: dict,
        velocity: int, num_sprints: int, sprint_weeks: int,
    ) -> list:
        """
        Allocate stories to sprints respecting:
        - Priority (P0 first)
        - Dependencies (dependent stories after their dependencies)
        - Capacity constraints
        - Velocity limits
        """
        # Sort: P0 first, then by dependency depth, then by points (smaller first for bin-packing)
        sorted_stories = sorted(stories, key=lambda s: (
            {"P0":0,"P1":1,"P2":2,"P3":3}.get(s["priority"], 2),
            len(s.get("dependencies", [])),
            s["story_points"],
        ))

        sprints = []
        allocated_ids = set()
        remaining = list(sorted_stories)

        for sprint_num in range(1, num_sprints + 1):
            sprint_points = 0
            sprint_hours = 0
            sprint_stories = []
            sprint_team = defaultdict(float)
            total_cap = sum(c["effective_hours"] for c in team_capacity.values())

            still_remaining = []
            for story in remaining:
                # Check dependencies
                deps = story.get("dependencies", [])
                deps_met = all(d in allocated_ids for d in deps)
                if not deps_met:
                    still_remaining.append(story)
                    continue

                # Check capacity
                s_pts = story["story_points"]
                s_hrs = story["total_hours"]

                if sprint_points + s_pts > velocity:
                    still_remaining.append(story)
                    continue
                if sprint_hours + s_hrs > total_cap:
                    still_remaining.append(story)
                    continue

                # Allocate
                sprint_stories.append({
                    "id": story["id"],
                    "title": story["title"],
                    "points": s_pts,
                    "hours": round(s_hrs, 1),
                    "priority": story["priority"],
                    "epic": story.get("epic_title", ""),
                })
                sprint_points += s_pts
                sprint_hours += s_hrs
                allocated_ids.add(story["id"])

                # Track team allocation
                for aid, hrs in story.get("assigned_hours", {}).items():
                    cap = team_capacity.get(aid, {})
                    sprint_team[cap.get("name", aid)] += hrs

            remaining = still_remaining
            utilization = sprint_hours / total_cap if total_cap > 0 else 0

            # Generate sprint goal from stories
            goal = self._generate_sprint_goal(sprint_stories, sprint_num)

            sprint_risks = []
            if utilization > 0.85:
                sprint_risks.append("High utilization — no room for unplanned work")
            if any(s["priority"] == "P0" for s in sprint_stories):
                sprint_risks.append("Contains P0 items — sprint goal is critical")

            sprints.append({
                "sprint_number": sprint_num,
                "goal": goal,
                "stories": sprint_stories,
                "total_points": sprint_points,
                "total_hours": round(sprint_hours, 1),
                "team_allocation": dict(sprint_team),
                "capacity_utilization": round(utilization, 2),
                "risks": sprint_risks,
            })

            if not remaining:
                break  # All stories allocated

        return sprints

    def _generate_sprint_goal(self, stories: list, sprint_num: int) -> str:
        """Generate a Sprint Goal from the stories in the sprint."""
        if not stories:
            return f"Sprint {sprint_num} — Buffer / unplanned work"

        # Group by epic
        epics = defaultdict(list)
        for s in stories:
            epics[s.get("epic", "General")].append(s["title"])

        parts = []
        for epic, titles in epics.items():
            if len(titles) <= 2:
                parts.append(f"{epic}: {', '.join(titles)}")
            else:
                parts.append(f"{epic}: {len(titles)} stories")

        return " | ".join(parts[:3])  # Keep goal concise

    # ───────────────────────────────────────────
    # Forecasting
    # ───────────────────────────────────────────

    def _generate_forecast(self, total_points: int, velocity: int, max_sprints: int) -> dict:
        """
        Probabilistic forecast using simple Monte Carlo-like approach.
        From agile_scrum.txt Part 21: throughput-based forecasting with percentiles.
        
        Assumes velocity has ±20% variance (typical for stable teams).
        """
        if velocity == 0:
            return {"status": "Cannot forecast — zero velocity"}

        # Simulate with variance
        variance = 0.20
        scenarios = {
            "optimistic": math.ceil(total_points / (velocity * (1 + variance))),
            "likely": math.ceil(total_points / velocity),
            "pessimistic": math.ceil(total_points / (velocity * (1 - variance))),
        }

        return {
            "total_story_points": total_points,
            "velocity_assumed": velocity,
            "sprints_optimistic": scenarios["optimistic"],
            "sprints_likely": scenarios["likely"],
            "sprints_pessimistic": scenarios["pessimistic"],
            "confidence": f"80% chance of completing in {scenarios['likely']}–{scenarios['pessimistic']} sprints",
            "fits_in_plan": scenarios["likely"] <= max_sprints,
        }

    # ───────────────────────────────────────────
    # Risk Analysis
    # ───────────────────────────────────────────

    def _analyze_risks(self, sprints, team_capacity, stories, assignments) -> list:
        risks = []

        # Scope vs capacity
        total_pts = sum(s.get("total_points", 0) for s in sprints)
        remaining_pts = sum(s["story_points"] for s in stories) - total_pts
        if remaining_pts > 0:
            risks.append({
                "risk": f"{remaining_pts} story points don't fit in the planned sprints",
                "impact": "HIGH",
                "mitigation": "Cut scope (deprioritize P2 stories) or extend timeline",
            })

        # Single point of failure
        assignment_counts = defaultdict(int)
        for a in assignments.get("assignments", []):
            assignment_counts[a["assignee_name"]] += 1
        for name, count in assignment_counts.items():
            total_tasks = len(assignments.get("assignments", []))
            if total_tasks > 0 and count / total_tasks > 0.4:
                risks.append({
                    "risk": f"{name} owns {count}/{total_tasks} tasks ({count/total_tasks:.0%}) — single point of failure",
                    "impact": "HIGH",
                    "mitigation": f"Cross-train team on {name}'s tasks; pair programming on critical items",
                })

        # Dependency chains
        dep_depths = {}
        for s in stories:
            depth = len(s.get("dependencies", []))
            if depth >= 3:
                risks.append({
                    "risk": f"Story '{s['title']}' has {depth} dependencies — long chain",
                    "impact": "MEDIUM",
                    "mitigation": "Parallelize where possible; mock dependencies",
                })

        # High utilization sprints
        for sprint in sprints:
            if sprint.get("capacity_utilization", 0) > 0.85:
                risks.append({
                    "risk": f"Sprint {sprint['sprint_number']} at {sprint['capacity_utilization']:.0%} utilization — no slack",
                    "impact": "MEDIUM",
                    "mitigation": "Move P2 stories to next sprint; reserve 15-20% for unplanned",
                })

        # Unassigned tasks
        unassigned = assignments.get("unassigned", [])
        if unassigned:
            risks.append({
                "risk": f"{len(unassigned)} tasks unassigned — skill gaps in team",
                "impact": "HIGH",
                "mitigation": assignments.get("hiring_suggestions", ["Hire for missing skills"])[0] if assignments.get("hiring_suggestions") else "Hire for missing skills",
            })

        return risks

    # ───────────────────────────────────────────
    # Recommendations
    # ───────────────────────────────────────────

    def _generate_recommendations(self, sprints, capacity, forecast, risks, profile) -> list:
        recs = []

        # Scope recommendation
        if not forecast.get("fits_in_plan", True):
            recs.append("🔴 Scope exceeds capacity — cut P2 stories or extend timeline by "
                        f"{forecast.get('sprints_pessimistic', '?') - len(sprints)} sprints")

        # Team size
        high_util = sum(1 for s in sprints if s.get("capacity_utilization", 0) > 0.8)
        if high_util > len(sprints) * 0.5:
            recs.append("🟡 Most sprints are >80% utilized — consider adding 1 engineer to create slack")

        # Sprint 0
        infra_stories = [s for sprint in sprints for s in sprint.get("stories", []) if "infra" in s.get("epic", "").lower() or "setup" in s.get("title", "").lower()]
        if infra_stories:
            recs.append("💡 Consider a Sprint 0 for infrastructure setup before feature work begins")

        # Profile-specific
        if profile == "financial_services":
            recs.append("📋 Financial services: add 1-2 weeks for compliance review and CAB approval before production deployment")
        elif profile == "it_services":
            recs.append("📋 IT services: align sprint boundaries with client governance gates and reporting cadence")
        elif profile == "startup":
            recs.append("📋 Startup: consider 1-week sprints for faster feedback loops; 80% discovery / 20% delivery if pre-PMF")

        # General
        recs.append("💡 Review sprint plan with the full team in Sprint Planning — this plan is a starting point, not a commitment")

        return recs

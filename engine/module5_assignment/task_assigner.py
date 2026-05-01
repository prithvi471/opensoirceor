"""
Aegis PM — Task Assigner (Module 5)
pm-ai-engine/engine/module5_assignment/task_assigner.py

Pipeline: Task breakdown + Team roster → Skill matching → Capacity check → Load balancing → Assignments
"""

import logging
from typing import Optional
from dataclasses import dataclass, field, asdict
from collections import defaultdict

logger = logging.getLogger(__name__)


@dataclass
class TeamMember:
    id: str
    name: str
    role: str                                    # backend | frontend | fullstack | design | qa | devops | ml
    skills: list = field(default_factory=list)
    capacity_hours_per_sprint: float = 60.0
    seniority: str = "mid"                       # junior | mid | senior | lead
    current_load_hours: float = 0.0
    timezone: str = "IST"

    @property
    def available_hours(self) -> float:
        return max(0, self.capacity_hours_per_sprint - self.current_load_hours)
    def to_dict(self): return asdict(self)


@dataclass
class AssignmentResult:
    assignments: list = field(default_factory=list)
    unassigned: list = field(default_factory=list)
    team_load: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    hiring_suggestions: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    def to_dict(self): return asdict(self)


SKILL_COMPATIBILITY = {
    "backend":   {"python","java","node","go","sql","api","fastapi","flask","django","express","backend"},
    "frontend":  {"react","vue","angular","html","css","javascript","typescript","frontend","ui","vite"},
    "fullstack": {"python","java","node","react","vue","sql","api","javascript","fullstack"},
    "design":    {"figma","sketch","design","ux","ui","wireframe","prototype"},
    "qa":        {"testing","qa","selenium","cypress","pytest","jest","test","automation"},
    "devops":    {"docker","kubernetes","ci/cd","aws","gcp","azure","terraform","devops","jenkins"},
    "data":      {"sql","python","pandas","spark","etl","data","analytics","dbt","airflow"},
    "ml":        {"python","pytorch","tensorflow","ml","ai","model","nlp","llm","rag"},
}


def compute_skill_match(member: TeamMember, required_skills: list) -> float:
    if not required_skills:
        return 0.5
    member_skills = set(s.lower() for s in member.skills)
    role_skills = SKILL_COMPATIBILITY.get(member.role.lower(), set())
    required = set(s.lower() for s in required_skills)
    direct = len(required & member_skills) / len(required)
    role = len(required & role_skills) / len(required)
    score = 0.6 * direct + 0.4 * role
    if len(required_skills) >= 3 and member.seniority in ("senior", "lead"):
        score = min(1.0, score + 0.1)
    return round(score, 3)


class TaskAssigner:
    """
    Usage:
        assigner = TaskAssigner()
        team = [TeamMember(id="1", name="Rahul", role="backend", skills=["python","fastapi"])]
        result = assigner.assign(tasks=breakdown.to_dict(), team=team)
    """

    def __init__(self, knowledge_base=None):
        self.kb = knowledge_base
        logger.info("✅ Task Assigner ready")

    def assign(
        self,
        tasks: dict,
        team: list,
        strategy: str = "balanced",
    ) -> AssignmentResult:
        """
        strategy: "balanced" (even load) | "specialist" (best match) | "speed" (senior-first)
        """
        logger.info(f"👥 Assigning tasks (strategy: {strategy}, team: {len(team)})...")
        flat_tasks = self._flatten_tasks(tasks)
        load = {m.id: m.current_load_hours for m in team}
        assignments, unassigned, warnings = [], [], []

        # P0 first, then larger tasks first (better bin-packing)
        flat_tasks.sort(key=lambda t: (
            {"P0":0,"P1":1,"P2":2,"P3":3}.get(t.get("priority","P1"), 2),
            -t.get("estimated_hours", 4),
        ))

        for task in flat_tasks:
            tid = task.get("id", "?")
            title = task.get("title", "Untitled")
            req_skills = task.get("skills_required", [])
            est_h = task.get("estimated_hours", 4)

            candidates = []
            for m in team:
                avail = m.capacity_hours_per_sprint - load.get(m.id, 0)
                if avail < est_h:
                    continue
                skill_score = compute_skill_match(m, req_skills)
                util = load.get(m.id, 0) / max(m.capacity_hours_per_sprint, 1)
                load_factor = 1.0 - util

                if strategy == "specialist":
                    combined = 0.8 * skill_score + 0.2 * load_factor
                elif strategy == "speed":
                    sen = {"lead":0.3,"senior":0.2,"mid":0.1,"junior":0.0}
                    combined = 0.5 * skill_score + 0.2 * load_factor + 0.3 * sen.get(m.seniority, 0)
                else:
                    combined = 0.5 * skill_score + 0.5 * load_factor
                candidates.append((m, combined, skill_score))

            if not candidates:
                unassigned.append({"task_id": tid, "title": title, "reason": "No capacity/skill match"})
                continue

            candidates.sort(key=lambda x: x[1], reverse=True)
            best, _, skill_score = candidates[0]

            task_warnings = []
            if skill_score < 0.3:
                task_warnings.append(f"Low skill match ({skill_score:.0%}) — pair with senior")
            remain = best.capacity_hours_per_sprint - load[best.id] - est_h
            if remain < 8:
                task_warnings.append(f"Near capacity ({remain:.0f}h remaining after)")

            assignments.append({
                "task_id": tid, "task_title": title,
                "assignee_id": best.id, "assignee_name": best.name,
                "estimated_hours": est_h, "match_score": skill_score,
                "warnings": task_warnings,
            })
            load[best.id] = load.get(best.id, 0) + est_h

        # Team load summary
        team_load = {}
        for m in team:
            assigned = load.get(m.id, 0) - m.current_load_hours
            util = load.get(m.id, 0) / max(m.capacity_hours_per_sprint, 1)
            team_load[m.name] = {
                "assigned_hours": round(assigned, 1),
                "capacity": m.capacity_hours_per_sprint,
                "utilization": f"{util:.0%}",
            }
            if util > 0.9:
                warnings.append(f"🔴 {m.name} at {util:.0%} — overload risk")
            elif util < 0.3 and flat_tasks:
                warnings.append(f"🟡 {m.name} at {util:.0%} — underutilized")

        # Hiring suggestions
        hiring = self._suggest_hiring(unassigned)

        result = AssignmentResult(
            assignments=assignments, unassigned=unassigned,
            team_load=team_load, warnings=warnings,
            hiring_suggestions=hiring,
            metadata={"strategy": strategy, "team_size": len(team), "total_tasks": len(flat_tasks)},
        )
        logger.info(f"✅ Assigned {len(assignments)}/{len(flat_tasks)}, {len(unassigned)} unassigned")
        return result

    def _flatten_tasks(self, breakdown: dict) -> list:
        tasks = []
        for epic in breakdown.get("epics", []):
            ep = epic.get("priority", "P1")
            for story in epic.get("stories", []):
                story_tasks = story.get("tasks", [])
                if story_tasks:
                    for t in story_tasks:
                        t.setdefault("priority", story.get("priority", ep))
                        tasks.append(t)
                else:
                    tasks.append({
                        "id": story.get("id",""), "title": story.get("title",""),
                        "estimated_hours": story.get("story_points",3) * 2,
                        "skills_required": story.get("skills_required",[]),
                        "priority": story.get("priority", ep),
                    })
        return tasks

    def _suggest_hiring(self, unassigned: list) -> list:
        if not unassigned: return []
        gaps = defaultdict(int)
        for t in unassigned:
            for s in t.get("skills_required", ["general"]):
                gaps[s] += 1
        return [f"Hire: {skill} — {cnt} unassigned tasks" for skill, cnt in sorted(gaps.items(), key=lambda x: -x[1])]

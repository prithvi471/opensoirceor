"""
Aegis PM — Sprint Tracker (Module 7)
pm-ai-engine/engine/module7_tracker/sprint_tracker.py

The final module. Consumes output from all upstream modules
and provides ongoing sprint management:

  1. Sprint init from resource plan
  2. Task status updates (todo > in_progress > in_review > done)
  3. Daily standup generation (async summaries)
  4. Burndown tracking (planned vs actual)
  5. Sprint health scoring (5 dimensions, 100 points)
  6. Risk and blocker auto-detection
  7. Reminder generation (overdue, blocked, approaching deadline)
  8. Sprint review preparation
  9. Retrospective data with AI-suggested topics and format recommendation

Human stays in control:
  - Human updates task status (AI does NOT auto-complete)
  - Human resolves flagged blockers (AI identifies them)
  - Human approves sprint review before sharing
  - Human decides retro action items (AI suggests from patterns)
"""

import logging
import math
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from enum import Enum
from collections import defaultdict

logger = logging.getLogger(__name__)


# =====================================================================
# ENUMS
# =====================================================================

class TaskStatus(str, Enum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    BLOCKED = "blocked"
    DONE = "done"
    CARRIED_OVER = "carried_over"


class SprintStatus(str, Enum):
    PLANNING = "planning"
    ACTIVE = "active"
    REVIEW = "review"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


# Health thresholds (from agile_scrum.txt Part 10, Part 22)
HEALTH = {
    "blocked_warn": 0.10,
    "blocked_critical": 0.25,
    "scope_change_warn": 0.15,
    "carryover_warn": 0.20,
}


# =====================================================================
# DATA STRUCTURES
# =====================================================================

@dataclass
class TrackedTask:
    task_id: str
    title: str
    assignee_id: str
    assignee_name: str
    estimated_hours: float
    actual_hours: float = 0.0
    story_points: int = 0
    status: str = "todo"
    priority: str = "P1"
    epic_id: str = ""
    blocked_by: str = ""
    blocked_since: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    notes: List[str] = field(default_factory=list)
    def to_dict(self): return asdict(self)


@dataclass
class SprintDay:
    day_number: int
    date: str
    total_points: int
    completed_points: int
    remaining_points: int
    ideal_remaining: float
    tasks_completed_today: List[str] = field(default_factory=list)
    tasks_blocked: List[str] = field(default_factory=list)
    def to_dict(self): return asdict(self)


@dataclass
class SprintRisk:
    risk_id: str
    title: str
    description: str
    level: str = "medium"
    category: str = "general"     # blocker | scope_creep | capacity | quality
    detected_at: str = ""
    resolved: bool = False
    resolved_at: Optional[str] = None
    action_taken: str = ""
    def to_dict(self): return asdict(self)


@dataclass
class Reminder:
    reminder_id: str
    message: str
    target_person: str
    reminder_type: str            # overdue | blocked | approaching | review_needed
    priority: str = "medium"
    created_at: str = ""
    acknowledged: bool = False
    def to_dict(self): return asdict(self)


@dataclass
class StandupSummary:
    date: str
    sprint_day: int
    sprint_health: str
    health_score: int
    individual_updates: List[Dict] = field(default_factory=list)
    completed_yesterday: List[str] = field(default_factory=list)
    in_progress_today: List[str] = field(default_factory=list)
    blockers: List[str] = field(default_factory=list)
    points_completed: int = 0
    points_remaining: int = 0
    points_total: int = 0
    burndown_status: str = ""
    risks: List[str] = field(default_factory=list)
    reminders: List[str] = field(default_factory=list)
    def to_dict(self): return asdict(self)


@dataclass
class SprintReviewData:
    sprint_number: int = 0
    sprint_goal: str = ""
    goal_achieved: bool = False
    completed_stories: List[Dict] = field(default_factory=list)
    completed_points: int = 0
    incomplete_stories: List[Dict] = field(default_factory=list)
    carried_over_points: int = 0
    velocity: int = 0
    scope_changes: int = 0
    blockers_encountered: int = 0
    blockers_resolved: int = 0
    what_went_well: List[str] = field(default_factory=list)
    what_didnt: List[str] = field(default_factory=list)
    def to_dict(self): return asdict(self)


# =====================================================================
# SPRINT TRACKER
# =====================================================================

class SprintTracker:
    """
    Usage:
        tracker = SprintTracker(knowledge_base=kb)

        # Init from resource plan
        tracker.init_sprint(
            sprint_number=1,
            sprint_plan=resource_plan["sprints"][0],
            assignments=assignment_result.to_dict(),
            start_date="2026-05-01",
        )

        # Human updates (the core interaction)
        tracker.update_task("S1.1", status="in_progress")
        tracker.update_task("S1.1", status="done", actual_hours=5)
        tracker.update_task("S1.2", status="blocked", blocked_by="API key missing")

        # AI generates (human reviews)
        standup = tracker.generate_standup()
        print(tracker.format_standup_message(standup))

        reminders = tracker.get_reminders()

        # End of sprint
        review = tracker.prepare_sprint_review()
        retro = tracker.prepare_retro_data()
    """

    def __init__(self, knowledge_base=None, llm_client=None):
        self.kb = knowledge_base
        self.llm = llm_client

        # Sprint state
        self.sprint_number = 0
        self.sprint_goal = ""
        self.sprint_status = SprintStatus.PLANNING
        self.start_date = None
        self.end_date = None
        self.sprint_length_days = 10

        # Tracking
        self.tasks: Dict[str, TrackedTask] = {}
        self.daily_snapshots: List[SprintDay] = []
        self.risks: List[SprintRisk] = []
        self.reminders: List[Reminder] = []

        # Scope tracking
        self.original_scope_points = 0
        self.scope_additions = 0
        self.scope_removals = 0

        logger.info("✅ Sprint Tracker initialized")

    # -----------------------------------------------------------------
    # Sprint Initialization
    # -----------------------------------------------------------------

    def init_sprint(
        self,
        sprint_number: int,
        sprint_plan: dict,
        assignments: dict,
        start_date: str,
        sprint_length_days: int = 10,
    ):
        """Initialize sprint from resource planner output."""
        logger.info(f"🚀 Initializing Sprint {sprint_number}...")

        self.sprint_number = sprint_number
        self.sprint_goal = sprint_plan.get("goal", f"Sprint {sprint_number}")
        self.sprint_status = SprintStatus.ACTIVE
        self.sprint_length_days = sprint_length_days
        self.start_date = datetime.strptime(start_date, "%Y-%m-%d")
        self.end_date = self.start_date + timedelta(days=sprint_length_days + 4)

        # Build assignment map
        amap = {}
        for a in assignments.get("assignments", []):
            amap[a["task_id"]] = a

        total_pts = 0
        for story in sprint_plan.get("stories", []):
            sid = story.get("id", "")
            pts = story.get("points", 0)
            total_pts += pts
            a = amap.get(sid, {})
            self.tasks[sid] = TrackedTask(
                task_id=sid,
                title=story.get("title", "Untitled"),
                assignee_id=a.get("assignee_id", "unassigned"),
                assignee_name=a.get("assignee_name", "Unassigned"),
                estimated_hours=story.get("hours", pts * 2),
                story_points=pts,
                priority=story.get("priority", "P1"),
                epic_id=story.get("epic", ""),
            )

        self.original_scope_points = total_pts
        self.scope_additions = 0
        self.scope_removals = 0
        self.daily_snapshots = []
        self.risks = []
        self.reminders = []

        logger.info(
            f"✅ Sprint {sprint_number}: '{self.sprint_goal}' | "
            f"{len(self.tasks)} items | {total_pts} pts | "
            f"{start_date} → {self.end_date.strftime('%Y-%m-%d')}"
        )

    # -----------------------------------------------------------------
    # Task Updates (Human-driven)
    # -----------------------------------------------------------------

    def update_task(
        self,
        task_id: str,
        status: Optional[str] = None,
        actual_hours: Optional[float] = None,
        blocked_by: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Dict:
        """Update task status. Primary human interaction point."""
        if task_id not in self.tasks:
            return {"error": f"Task {task_id} not found"}

        task = self.tasks[task_id]
        changes = []
        now = datetime.now().isoformat()

        if status:
            old = task.status
            task.status = status
            changes.append(f"{old} → {status}")

            if status == "in_progress" and not task.started_at:
                task.started_at = now
            if status == "done":
                task.completed_at = now
                task.blocked_by = ""
                task.blocked_since = None
            if status == "blocked":
                task.blocked_since = now
                if blocked_by:
                    task.blocked_by = blocked_by
                self._create_risk(
                    f"Blocked: {task.title}",
                    f"'{task.title}' ({task.assignee_name}): {blocked_by or 'unspecified'}",
                    level="medium", category="blocker",
                )

        if actual_hours is not None:
            task.actual_hours = actual_hours
            changes.append(f"hours: {actual_hours}")
            if actual_hours > task.estimated_hours * 1.5:
                self._create_risk(
                    f"Overrun: {task.title}",
                    f"Actual {actual_hours}h vs estimated {task.estimated_hours}h",
                    level="low", category="capacity",
                )

        if blocked_by is not None:
            task.blocked_by = blocked_by

        if notes:
            task.notes.append(f"[{now[:10]}] {notes}")

        logger.info(f"📝 {task_id}: {', '.join(changes)}")
        return {"task_id": task_id, "changes": changes, "status": task.status}

    def add_task(self, task: Dict) -> Dict:
        """Add task mid-sprint (scope addition)."""
        tid = task.get("id", f"added_{len(self.tasks)}")
        pts = task.get("story_points", 0)

        self.tasks[tid] = TrackedTask(
            task_id=tid,
            title=task.get("title", ""),
            assignee_id=task.get("assignee_id", "unassigned"),
            assignee_name=task.get("assignee_name", "Unassigned"),
            estimated_hours=task.get("estimated_hours", 4),
            story_points=pts,
            priority=task.get("priority", "P1"),
        )
        self.scope_additions += pts

        change_pct = self.scope_additions / max(self.original_scope_points, 1)
        risk = None
        if change_pct > HEALTH["scope_change_warn"]:
            risk = self._create_risk(
                "Scope creep",
                f"Scope grew {change_pct:.0%} (+{self.scope_additions} pts)",
                level="high", category="scope_creep",
            )

        return {"task_id": tid, "added_points": pts, "risk": risk.to_dict() if risk else None}

    def remove_task(self, task_id: str, reason: str = "") -> Dict:
        """Remove task from sprint (scope reduction)."""
        if task_id not in self.tasks:
            return {"error": f"Task {task_id} not found"}
        task = self.tasks.pop(task_id)
        self.scope_removals += task.story_points
        return {"removed": task_id, "points": task.story_points, "reason": reason}

    # -----------------------------------------------------------------
    # Daily Standup Generation (AI-driven)
    # -----------------------------------------------------------------

    def generate_standup(self, date: Optional[str] = None) -> StandupSummary:
        """Generate async standup summary from current task states."""
        today = date or datetime.now().strftime("%Y-%m-%d")
        day_num = self._sprint_day(today)

        done = [t for t in self.tasks.values() if t.status == "done"]
        wip = [t for t in self.tasks.values() if t.status in ("in_progress", "in_review")]
        blocked = [t for t in self.tasks.values() if t.status == "blocked"]

        total_pts = sum(t.story_points for t in self.tasks.values())
        done_pts = sum(t.story_points for t in done)
        remain_pts = total_pts - done_pts

        # Burndown
        ideal = self._ideal_burndown(day_num, total_pts)
        if remain_pts <= ideal:
            burn = "ahead" if remain_pts < ideal * 0.7 else "on_track"
        else:
            dev = (remain_pts - ideal) / max(total_pts, 1)
            burn = "behind" if dev < 0.2 else "at_risk"

        # Per-person
        by_person = defaultdict(list)
        for t in self.tasks.values():
            by_person[t.assignee_name].append(t)

        individual = []
        for name, tasks in sorted(by_person.items()):
            individual.append({
                "name": name,
                "completed": [t.title for t in tasks if t.status == "done"],
                "working_on": [t.title for t in tasks if t.status in ("in_progress", "in_review")],
                "blocked": [f"{t.title}: {t.blocked_by}" for t in tasks if t.status == "blocked"],
                "remaining_hours": round(sum(
                    max(0, t.estimated_hours - t.actual_hours)
                    for t in tasks if t.status != "done"
                ), 1),
            })

        health_score, health_label = self._health()

        # Snapshot
        self.daily_snapshots.append(SprintDay(
            day_number=day_num, date=today,
            total_points=total_pts, completed_points=done_pts,
            remaining_points=remain_pts,
            ideal_remaining=round(ideal, 1),
            tasks_completed_today=[t.task_id for t in done if t.completed_at and t.completed_at[:10] == today],
            tasks_blocked=[t.task_id for t in blocked],
        ))

        # Reminders
        day_rems = self._gen_reminders(day_num)

        standup = StandupSummary(
            date=today, sprint_day=day_num,
            sprint_health=health_label, health_score=health_score,
            individual_updates=individual,
            completed_yesterday=[t.title for t in done if t.completed_at and t.completed_at[:10] >= (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")],
            in_progress_today=[t.title for t in wip],
            blockers=[f"{t.title}: {t.blocked_by}" for t in blocked],
            points_completed=done_pts, points_remaining=remain_pts, points_total=total_pts,
            burndown_status=burn,
            risks=[r.title for r in self.risks if not r.resolved],
            reminders=[r.message for r in day_rems],
        )

        logger.info(
            f"📊 Day {day_num}: {done_pts}/{total_pts} pts | "
            f"Health: {health_score} ({health_label}) | Burn: {burn}"
        )
        return standup

    # -----------------------------------------------------------------
    # Reminders
    # -----------------------------------------------------------------

    def get_reminders(self) -> List[Dict]:
        day = self._sprint_day()
        return [r.to_dict() for r in self._gen_reminders(day)]

    def _gen_reminders(self, day: int) -> List[Reminder]:
        rems = []
        now = datetime.now().isoformat()
        idx = len(self.reminders)

        # Blocked tasks
        for t in self.tasks.values():
            if t.status != "blocked":
                continue
            days_blocked = 1
            if t.blocked_since:
                try:
                    days_blocked = max(1, (datetime.now() - datetime.fromisoformat(t.blocked_since)).days)
                except (ValueError, TypeError):
                    pass
            rems.append(Reminder(
                reminder_id=f"rem_{idx}", priority="high" if days_blocked >= 2 else "medium",
                message=f"🔴 '{t.title}' blocked {days_blocked}d: {t.blocked_by}",
                target_person=t.assignee_name, reminder_type="blocked", created_at=now,
            ))
            idx += 1

        # P0 not started after day 3
        if day >= 3:
            for t in self.tasks.values():
                if t.status == "todo" and t.priority == "P0":
                    rems.append(Reminder(
                        reminder_id=f"rem_{idx}", priority="high",
                        message=f"⚠️ P0 '{t.title}' not started — Day {day}",
                        target_person=t.assignee_name, reminder_type="overdue", created_at=now,
                    ))
                    idx += 1

        # Sprint ending soon with open work
        if day >= self.sprint_length_days - 2:
            open_tasks = [t for t in self.tasks.values() if t.status not in ("done", "carried_over")]
            if open_tasks:
                pts = sum(t.story_points for t in open_tasks)
                rems.append(Reminder(
                    reminder_id=f"rem_{idx}", priority="high",
                    message=f"⏰ {self.sprint_length_days - day}d left — {len(open_tasks)} items ({pts} pts) open",
                    target_person="team", reminder_type="approaching", created_at=now,
                ))
                idx += 1

        # Stuck in review
        for t in self.tasks.values():
            if t.status == "in_review" and t.started_at:
                try:
                    days_wip = (datetime.now() - datetime.fromisoformat(t.started_at)).days
                    if days_wip >= 3:
                        rems.append(Reminder(
                            reminder_id=f"rem_{idx}", priority="medium",
                            message=f"🔍 '{t.title}' in review {days_wip}d — needs attention",
                            target_person=t.assignee_name, reminder_type="review_needed", created_at=now,
                        ))
                        idx += 1
                except (ValueError, TypeError):
                    pass

        # Mid-sprint health check
        if day == self.sprint_length_days // 2:
            score, _ = self._health()
            if score < 60:
                rems.append(Reminder(
                    reminder_id=f"rem_{idx}", priority="high",
                    message=f"📋 Mid-sprint: health {score}/100 — consider scope adjustment",
                    target_person="team", reminder_type="approaching", created_at=now,
                ))

        self.reminders.extend(rems)
        return rems

    def acknowledge_reminder(self, reminder_id: str):
        for r in self.reminders:
            if r.reminder_id == reminder_id:
                r.acknowledged = True
                return {"ok": True}
        return {"error": "not found"}

    # -----------------------------------------------------------------
    # Sprint Health (5 dimensions, 100 pts)
    # -----------------------------------------------------------------

    def _health(self) -> Tuple[int, str]:
        """
        Health scoring (from agile_scrum.txt Part 10):
        - Burndown trajectory (40 pts)
        - Blocker ratio (20 pts)
        - Scope stability (15 pts)
        - Task flow (15 pts)
        - Team balance (10 pts)
        """
        n = len(self.tasks)
        if n == 0:
            return 100, "healthy"

        score = 0
        day = self._sprint_day()
        total_pts = sum(t.story_points for t in self.tasks.values())
        done_pts = sum(t.story_points for t in self.tasks.values() if t.status == "done")
        remain = total_pts - done_pts

        # 1. Burndown (40)
        if total_pts > 0:
            ideal = self._ideal_burndown(day, total_pts)
            dev = abs(remain - ideal) / total_pts
            if dev < 0.1: score += 40
            elif dev < 0.2: score += 30
            elif dev < 0.35: score += 20
            else: score += max(0, 40 - int(dev * 100))

        # 2. Blockers (20)
        blocked = sum(1 for t in self.tasks.values() if t.status == "blocked")
        br = blocked / n
        if br == 0: score += 20
        elif br < HEALTH["blocked_warn"]: score += 15
        elif br < HEALTH["blocked_critical"]: score += 8

        # 3. Scope stability (15)
        sc = (self.scope_additions + self.scope_removals) / max(self.original_scope_points, 1)
        if sc == 0: score += 15
        elif sc < 0.10: score += 12
        elif sc < HEALTH["scope_change_warn"]: score += 8
        else: score += 3

        # 4. Task flow (15)
        wip = sum(1 for t in self.tasks.values() if t.status in ("in_progress", "in_review"))
        done_count = sum(1 for t in self.tasks.values() if t.status == "done")
        if day >= 2 and done_count == 0 and wip == 0:
            score += 0
        elif done_count > 0 or wip > 0:
            score += min(15, int((done_count + wip) / n * 20))
        else:
            score += 10

        # 5. Team balance (10)
        loads = defaultdict(int)
        for t in self.tasks.values():
            if t.status not in ("done", "carried_over"):
                loads[t.assignee_name] += t.story_points
        if loads:
            vals = list(loads.values())
            avg = sum(vals) / len(vals)
            if avg > 0:
                imb = (max(vals) - min(vals)) / avg
                if imb < 0.3: score += 10
                elif imb < 0.6: score += 7
                else: score += 3
            else:
                score += 10
        else:
            score += 10

        label = "healthy" if score >= 75 else "at_risk" if score >= 50 else "critical"
        return score, label

    # -----------------------------------------------------------------
    # Sprint Review
    # -----------------------------------------------------------------

    def prepare_sprint_review(self) -> SprintReviewData:
        """Prepare data for sprint review meeting."""
        done = [t for t in self.tasks.values() if t.status == "done"]
        incomplete = [t for t in self.tasks.values() if t.status != "done"]
        done_pts = sum(t.story_points for t in done)
        carry_pts = sum(t.story_points for t in incomplete)

        well = []
        if done_pts > 0:
            well.append(f"Delivered {done_pts} points ({len(done)} items)")
        on_time = [t for t in done if t.actual_hours <= t.estimated_hours * 1.2]
        if on_time:
            well.append(f"{len(on_time)}/{len(done)} tasks within estimate")
        if not any(t.status == "blocked" for t in self.tasks.values()):
            well.append("No blockers at sprint end")

        bad = []
        if carry_pts > 0:
            bad.append(f"{carry_pts} pts carried over ({len(incomplete)} items)")
        overrun = [t for t in done if t.actual_hours > t.estimated_hours * 1.5]
        if overrun:
            bad.append(f"{len(overrun)} tasks exceeded estimates significantly")
        if self.scope_additions > 0:
            bad.append(f"{self.scope_additions} pts added mid-sprint")
        bl = sum(1 for r in self.risks if r.category == "blocker")
        if bl > 2:
            bad.append(f"{bl} blockers during sprint")

        achieved = carry_pts == 0 or done_pts / max(done_pts + carry_pts, 1) > 0.8

        return SprintReviewData(
            sprint_number=self.sprint_number, sprint_goal=self.sprint_goal,
            goal_achieved=achieved,
            completed_stories=[{"id": t.task_id, "title": t.title, "points": t.story_points} for t in done],
            completed_points=done_pts,
            incomplete_stories=[{"id": t.task_id, "title": t.title, "points": t.story_points, "status": t.status} for t in incomplete],
            carried_over_points=carry_pts, velocity=done_pts,
            scope_changes=self.scope_additions + self.scope_removals,
            blockers_encountered=sum(1 for r in self.risks if r.category == "blocker"),
            blockers_resolved=sum(1 for r in self.risks if r.category == "blocker" and r.resolved),
            what_went_well=well, what_didnt=bad,
        )

    # -----------------------------------------------------------------
    # Retrospective Data
    # -----------------------------------------------------------------

    def prepare_retro_data(self) -> Dict:
        """Prepare retro data with AI-suggested topics and format recommendation."""
        score, label = self._health()
        done = [t for t in self.tasks.values() if t.status == "done"]
        incomplete = [t for t in self.tasks.values() if t.status != "done"]
        carry_pct = sum(t.story_points for t in incomplete) / max(self.original_scope_points, 1)

        # Estimation accuracy
        est_acc = []
        for t in done:
            if t.estimated_hours > 0:
                ratio = t.actual_hours / t.estimated_hours
                est_acc.append({
                    "task": t.title,
                    "estimated": t.estimated_hours, "actual": t.actual_hours,
                    "ratio": round(ratio, 2),
                    "verdict": "accurate" if 0.8 <= ratio <= 1.2 else "over" if ratio < 0.8 else "under",
                })

        # Burndown pattern
        pattern = "unknown"
        if len(self.daily_snapshots) >= 4:
            mid = len(self.daily_snapshots) // 2
            total = self.daily_snapshots[-1].total_points
            if total > 0:
                early_pct = self.daily_snapshots[mid].completed_points / total
                if early_pct < 0.2: pattern = "late_burst"
                elif early_pct > 0.6: pattern = "front_loaded"
                else: pattern = "steady"

        # AI-suggested topics
        topics = []
        if pattern == "late_burst":
            topics.append("Most work completed late — are stories too large? Testing happening late?")
        if self.scope_additions > 0:
            topics.append(f"Scope grew by {self.scope_additions} pts — how to protect sprint scope?")
        if any(t.status == "blocked" for t in self.tasks.values()):
            topics.append("Blockers persisted — how to resolve faster?")
        if carry_pct > HEALTH["carryover_warn"]:
            topics.append(f"Carryover at {carry_pct:.0%} — overcommitting or stories too large?")
        under = [e for e in est_acc if e["verdict"] == "under"]
        if len(under) > len(est_acc) * 0.3:
            topics.append("Many tasks underestimated — calibrate estimation or split smaller")

        # Recommend retro format (from agile_scrum.txt Part 6)
        if label == "critical":
            fmt = "5 Whys — drill into the single biggest problem"
        elif len(topics) >= 3:
            fmt = "Lean Coffee — many topics; let team vote on priority"
        elif label == "at_risk":
            fmt = "Sailboat — wind (propelling), anchors (slowing), rocks (threatening)"
        else:
            fmt = "4 Ls (Liked/Learned/Lacked/Longed For) — balanced reflection"

        return {
            "sprint_number": self.sprint_number,
            "sprint_goal": self.sprint_goal,
            "health_score": score, "health_label": label,
            "velocity": sum(t.story_points for t in done),
            "carryover_pct": round(carry_pct * 100, 1),
            "scope_changes": self.scope_additions + self.scope_removals,
            "estimation_accuracy": est_acc,
            "burndown_pattern": pattern,
            "suggested_topics": topics,
            "recommended_format": fmt,
        }

    # -----------------------------------------------------------------
    # Burndown & Metrics
    # -----------------------------------------------------------------

    def get_burndown(self) -> Dict:
        total = sum(t.story_points for t in self.tasks.values())
        ideal = [{"day": d, "remaining": round(self._ideal_burndown(d, total), 1)}
                 for d in range(self.sprint_length_days + 1)]
        actual = [{"day": s.day_number, "date": s.date, "remaining": s.remaining_points}
                  for s in self.daily_snapshots]
        return {"total_points": total, "ideal": ideal, "actual": actual}

    def get_velocity(self) -> Dict:
        done_pts = sum(t.story_points for t in self.tasks.values() if t.status == "done")
        return {
            "sprint": self.sprint_number,
            "planned": self.original_scope_points,
            "completed": done_pts,
            "carried": sum(t.story_points for t in self.tasks.values() if t.status != "done"),
            "added": self.scope_additions,
            "removed": self.scope_removals,
            "completion_rate": round(done_pts / max(self.original_scope_points, 1), 2),
        }

    def get_team_metrics(self) -> Dict:
        metrics = defaultdict(lambda: {
            "tasks": 0, "done": 0, "blocked": 0,
            "points": 0, "done_points": 0,
            "est_hours": 0, "actual_hours": 0,
        })
        for t in self.tasks.values():
            m = metrics[t.assignee_name]
            m["tasks"] += 1
            m["points"] += t.story_points
            m["est_hours"] += t.estimated_hours
            m["actual_hours"] += t.actual_hours
            if t.status == "done":
                m["done"] += 1
                m["done_points"] += t.story_points
            elif t.status == "blocked":
                m["blocked"] += 1
        return dict(metrics)

    # -----------------------------------------------------------------
    # Full State (for persistence / API)
    # -----------------------------------------------------------------

    def get_state(self) -> Dict:
        score, label = self._health()
        return {
            "sprint_number": self.sprint_number,
            "sprint_goal": self.sprint_goal,
            "status": self.sprint_status.value,
            "start": self.start_date.strftime("%Y-%m-%d") if self.start_date else None,
            "end": self.end_date.strftime("%Y-%m-%d") if self.end_date else None,
            "day": self._sprint_day(),
            "health": {"score": score, "label": label},
            "tasks": {k: v.to_dict() for k, v in self.tasks.items()},
            "summary": {
                "total": len(self.tasks),
                "todo": sum(1 for t in self.tasks.values() if t.status == "todo"),
                "wip": sum(1 for t in self.tasks.values() if t.status in ("in_progress", "in_review")),
                "blocked": sum(1 for t in self.tasks.values() if t.status == "blocked"),
                "done": sum(1 for t in self.tasks.values() if t.status == "done"),
            },
            "points": {
                "total": sum(t.story_points for t in self.tasks.values()),
                "done": sum(t.story_points for t in self.tasks.values() if t.status == "done"),
                "remaining": sum(t.story_points for t in self.tasks.values() if t.status != "done"),
            },
            "scope": {"original": self.original_scope_points, "added": self.scope_additions, "removed": self.scope_removals},
            "risks": [r.to_dict() for r in self.risks if not r.resolved],
            "burndown": self.get_burndown(),
        }

    # -----------------------------------------------------------------
    # Formatting
    # -----------------------------------------------------------------

    def format_standup_message(self, s: StandupSummary) -> str:
        """Format standup as Slack/Teams message."""
        icon = "🟢" if s.health_score >= 75 else "🟡" if s.health_score >= 50 else "🔴"
        lines = [
            f"📊 *Sprint {self.sprint_number} — Day {s.sprint_day}*",
            f"Goal: _{self.sprint_goal}_",
            f"Health: {icon} {s.health_score}/100 ({s.sprint_health})",
            f"Progress: {s.points_completed}/{s.points_total} pts ({s.burndown_status})",
            "",
        ]

        if s.blockers:
            lines.append("*🔴 Blockers:*")
            for b in s.blockers:
                lines.append(f"  • {b}")
            lines.append("")

        for p in s.individual_updates:
            lines.append(f"*{p['name']}:*")
            if p["completed"]: lines.append(f"  ✅ {', '.join(p['completed'][:3])}")
            if p["working_on"]: lines.append(f"  🔨 {', '.join(p['working_on'][:3])}")
            if p["blocked"]: lines.append(f"  🔴 {', '.join(p['blocked'])}")

        if s.risks:
            lines.append("\n*⚠️ Risks:*")
            for r in s.risks[:3]:
                lines.append(f"  • {r}")

        if s.reminders:
            lines.append("\n*📌 Reminders:*")
            for r in s.reminders[:3]:
                lines.append(f"  • {r}")

        return "\n".join(lines)

    # -----------------------------------------------------------------
    # Utilities
    # -----------------------------------------------------------------

    def _ideal_burndown(self, day: int, total: int) -> float:
        if self.sprint_length_days == 0: return 0
        return max(0, total * (1 - day / self.sprint_length_days))

    def _sprint_day(self, date_str: str = None) -> int:
        if not self.start_date: return 1
        target = datetime.strptime(date_str, "%Y-%m-%d") if date_str else datetime.now()
        working = 0
        for d in range(max(0, (target - self.start_date).days) + 1):
            if (self.start_date + timedelta(days=d)).weekday() < 5:
                working += 1
        return min(working, self.sprint_length_days)

    def _create_risk(self, title: str, desc: str, level: str = "medium", category: str = "general") -> SprintRisk:
        r = SprintRisk(
            risk_id=f"risk_{len(self.risks)}", title=title, description=desc,
            level=level, category=category, detected_at=datetime.now().isoformat(),
        )
        self.risks.append(r)
        return r

    def resolve_risk(self, risk_id: str, action: str = "") -> Dict:
        for r in self.risks:
            if r.risk_id == risk_id:
                r.resolved = True
                r.resolved_at = datetime.now().isoformat()
                r.action_taken = action
                return {"resolved": risk_id}
        return {"error": "not found"}
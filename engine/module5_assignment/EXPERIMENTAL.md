# Module 5 — Task Assignment: EXPERIMENTAL

**Status:** experimental. Not part of the Phase-1 product surface.
**Gated by:** environment variable `AEGIS_ENABLE_EXPERIMENTAL=1`.
**Do not deploy to production.**

## Why experimental

- **Skill match is bag-of-words intersection.** No embeddings, no
  proficiency levels, no skill ontology. A member with `["python"]`
  matches `["python"]` and `["Python 3.11 async asyncio FastAPI"]`
  identically. Acceptable for a 5-person team; nonsensical at 50.
- **Bin-packing is greedy with no backtracking.** Sort by P0 + size, fill
  highest-scorer first. Globally suboptimal. For real assignment problems
  (fairness, constraints, multi-team) use OR-Tools CP-SAT.
- **Capacity model is fictional.** `60h/sprint` default, `FOCUS_FACTOR=0.70`
  hardcoded. No PTO calendar, no on-call schedule, no holidays, no part-time.
- **No tests.** Zero coverage today.
- **In-process state only.** No persistence; identical inputs called twice
  produce two assignments.

## What works today

- Imports cleanly. Produces a sensible assignment for small teams (5–10).
- Generates hiring suggestions from unfilled skill gaps.
- Identifies basic overload / underutilization patterns.

## To graduate to production

1. Replace bag-of-words skill match with embedding-based similarity over
   a normalized skill ontology.
2. Replace greedy bin-packing with OR-Tools CP-SAT (constraints: capacity,
   skill match, fairness, P0 priority, dependency-respecting order).
3. Calendar integration (Google/Outlook) for real availability.
4. Tests covering: empty team, all-overloaded team, all-junior team
   (seniority-bonus path), unassignable tasks (hiring-gap path),
   dependency cycles.
5. Persistence layer; idempotent re-runs.

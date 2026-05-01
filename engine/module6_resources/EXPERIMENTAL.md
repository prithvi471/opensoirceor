# Module 6 — Resource Planner: EXPERIMENTAL

**Status:** experimental. Not part of the Phase-1 product surface.
**Gated by:** environment variable `AEGIS_ENABLE_EXPERIMENTAL=1`.
**Do not deploy to production.**

## Why experimental

- **The "Monte Carlo forecast" is three deterministic divisions.**
  `_generate_forecast` computes `total/(velocity·1.2)`, `total/velocity`,
  `total/(velocity·0.8)`. That's not Monte Carlo; that's three points on a line.
  The docstring claim is misleading.
- **Velocity defaults to 30** when no data. There is no historical-velocity
  feedback loop — every plan starts from the same prior.
- **Hard-coded magic numbers**: `FOCUS_FACTOR=0.70`, lead capacity ×0.7,
  senior capacity ×0.85, `buffer_percentage=0.15`. None of these are
  derived from anything; they are PM-folklore values.
- **No tests.** Zero coverage today.

## What works today

- Sprint allocation respects priority, dependencies, and capacity bounds.
- Generates a structured plan with risks and recommendations.
- Useful for demo / illustrative purposes.

## To graduate to production

1. Real probabilistic forecast: throughput-based simulation with cycle-time
   distributions per team (see Vacanti, *Actionable Agile Metrics*).
2. Velocity learned from historical sprints (input: prior `SprintTracker`
   results); fall back to per-role estimates when no history.
3. Capacity from calendar APIs, not hardcoded factors.
4. Tests: empty backlog, all-P0 backlog, dependency-cycle detection,
   over-capacity detection.

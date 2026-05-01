# Module 4 — Task Breakdown: EXPERIMENTAL

**Status:** experimental. Not part of the Phase-1 product surface.
**Gated by:** environment variable `AEGIS_ENABLE_EXPERIMENTAL=1`.
**Do not deploy to production.**

## Why experimental

- LLM call returns JSON parsed by a single `re.search` — no retries, no
  schema validation, no graceful degradation.
- Rule-based fallback is keyword-based requirement extraction with hard-coded
  point estimates (`{low: 2, medium: 5, high: 8}`) — not calibrated against
  any historical data.
- No tests. Module 4 has zero coverage today.
- Output schema is loose; downstream modules trust shape but it is not
  enforced.

## What works today

- The orchestrator import path is wired and the module imports cleanly.
- The rule-based fallback produces a usable structure for demos.

## To graduate to production

1. JSON-schema validation on the LLM response with retry on failure.
2. Calibrate `_estimate_complexity` against a labeled set of real backlog items.
3. Tests covering: rule-based path, LLM happy path, LLM malformed-JSON path,
   empty PRD path.
4. Idempotency — same PRD in, same breakdown out.

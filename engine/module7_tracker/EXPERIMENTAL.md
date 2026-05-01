# Module 7 — Sprint Tracker: EXPERIMENTAL

**Status:** experimental. Not part of the Phase-1 product surface.
**Gated by:** environment variable `AEGIS_ENABLE_EXPERIMENTAL=1`.
**Do not deploy to production.**

## Why experimental

- **In-memory state only.** Lose the process, lose the sprint. No DB,
  no event log, no persistence.
- **No integrations.** Generates Slack-formatted standup messages but
  does not send them anywhere. No Jira / Linear / GitHub adapters.
- **No tests.** Zero coverage today.
- **No concurrency model.** Two callers updating the same task race.

## What works today

- The state machine for tasks (todo → in_progress → in_review → done) is sound.
- Health scoring on five dimensions is well-defined.
- Retro-format recommendation logic is reasonable.
- Standup formatter produces clean Slack-ready output.

## To graduate to production

1. Persistence layer (Postgres) with optimistic-locking on task updates.
2. Adapter pattern for issue trackers (Jira/Linear/GitHub Issues).
3. Adapter pattern for messaging (Slack/Teams/Discord) — actually send messages.
4. Tests: state-machine transitions, scope-creep detection, blocker auto-risk,
   reminder generation, retro topic suggestions.
5. Multi-sprint state (currently only one active sprint at a time).

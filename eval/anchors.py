"""
Aegis PM — PRD Analyzer Evaluation Anchors
pm-ai-engine/eval/anchors.py

Ten hand-crafted anchor PRDs spanning the six quality bands:
  Incomplete (0-24), Poor (25-39), Weak (40-54),
  Adequate (55-69), Strong (70-84), Exceptional (85-100).

Each anchor declares an expected score *range* (not a point value) and the
dimensions that should be especially strong or weak. The runner asserts the
analyzer falls within range — not exact equality. Models drift; bands don't.

Anchors are deliberately written to exercise specific failure modes:
  - vague metrics, missing non-goals, no risks, TBD soup, etc.

To extend: add an Anchor with an expected_band that matches BANDS in
prd_analyzer.py and rerun fixtures.py.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Anchor:
    id: str
    band: str                              # one of: incomplete, poor, weak, adequate, strong, exceptional
    expected_min: int
    expected_max: int
    expected_profile: Optional[str] = None
    must_flag_dimensions: list = field(default_factory=list)   # these dims should score < 50%
    must_pass_dimensions: list = field(default_factory=list)   # these dims should score >= 70%
    customer_profile: Optional[str] = None  # passed to analyzer as profile hint
    text: str = ""


# ═══════════════════════════════════════════════════════════════
# 1. INCOMPLETE — 4 lines, no structure
# ═══════════════════════════════════════════════════════════════

ANCHOR_INCOMPLETE = Anchor(
    id="A01_incomplete_stub",
    band="incomplete", expected_min=0, expected_max=24,
    must_flag_dimensions=["problem_statement", "target_user", "success_metrics",
                          "solution_clarity", "risk_dependencies"],
    text="""# Notes

We should build something better. Users want it. Let's ship.
TBD.
""",
)


# ═══════════════════════════════════════════════════════════════
# 2. POOR — has sections but vague throughout
# ═══════════════════════════════════════════════════════════════

ANCHOR_POOR = Anchor(
    id="A02_poor_vague_throughout",
    band="poor", expected_min=25, expected_max=39,
    must_flag_dimensions=["problem_statement", "success_metrics", "risk_dependencies"],
    text="""# PRD: New Dashboard

## Problem
Users are unhappy with the current dashboard. Engagement is low.

## Solution
Build a better dashboard with more features.

## Success Metrics
We will improve engagement and increase adoption. Better experience for everyone.

## Risks
Things might be delayed.

## Plan
Timeline: TBD.
Team: TBD.
Scope: TBD.
""",
)


# ═══════════════════════════════════════════════════════════════
# 3. WEAK — basic structure, no rigor
# ═══════════════════════════════════════════════════════════════

ANCHOR_WEAK = Anchor(
    id="A03_weak_basic_structure",
    band="weak", expected_min=40, expected_max=54,
    must_flag_dimensions=["success_metrics", "risk_dependencies", "launch_plan"],
    text="""# PRD: Notification Preferences

## Problem Statement
Users in our SaaS product receive too many emails. Some have complained
in support tickets that they get notified for low-priority events and
miss the important ones in the noise.

## Target User
Active users of our product, especially admins who manage multiple workspaces.

## Goals
- Let users control which notifications they receive.
- Reduce notification fatigue.

## Solution
Add a preferences page with toggles for each notification category. Users
can opt in or out per category, and choose digest frequency (immediate,
daily, weekly).

## Success Metrics
- 30% of active users update their preferences within 60 days.
- Email-related support tickets reduce.

## Risks
- Users might disable critical notifications.
""",
)


# ═══════════════════════════════════════════════════════════════
# 4. ADEQUATE — most sections present, some rigor
# ═══════════════════════════════════════════════════════════════

ANCHOR_ADEQUATE = Anchor(
    id="A04_adequate_most_sections",
    band="adequate", expected_min=55, expected_max=69,
    must_pass_dimensions=["problem_statement", "target_user"],
    must_flag_dimensions=["risk_dependencies"],
    text="""# PRD: Two-Factor Authentication for Admin Accounts

## TL;DR
Add TOTP-based 2FA for admin accounts to reduce account-takeover risk
flagged by Q3 security audit. Mandatory for admins, optional for all users.
Ship in Q1.

## Problem Statement
We had two confirmed account-takeover incidents in the last 90 days, both
on admin accounts using only password authentication. The security audit
team flagged 2FA-for-admins as a P0 finding. Admin accounts can read
customer data across workspaces.

## Target User
- Workspace admins (estimated 12,000 across customer base)
- Anti-persona: end users — we are NOT making 2FA mandatory for them in v1

## Goals & Non-Goals
**Goals**
- Reduce admin account-takeover incidents to zero in 6 months.
- Pass the Q4 security re-audit on this finding.

**Non-Goals**
- SSO / SAML (separate initiative, Q3).
- Hardware key support (v2).
- Mandatory 2FA for end users.

## Success Metrics
- 100% of admin accounts have 2FA enabled within 30 days of mandate.
- Account-takeover incidents on admin accounts: 0 in 90 days post-launch.
- Counter-metric: admin login failures should not exceed 2x baseline.

## Solution
TOTP via Google Authenticator / Authy. Recovery codes (10) issued at setup.
Admin without 2FA enabled is blocked from sensitive actions after a 30-day
grace period.

User flow: Settings → Security → Enable 2FA → scan QR → confirm code → save recovery codes.

## Risks
- Admins lose phone and recovery codes → support burden.

## Stakeholders
- Sponsor: Head of Security
- Engineering: Auth team
- Reviewer: SRE on-call

## Launch
Phase 1: opt-in for 30 days. Phase 2: mandate.
""",
)


# ═══════════════════════════════════════════════════════════════
# 5. STRONG — well-structured, evidence-backed
# ═══════════════════════════════════════════════════════════════

ANCHOR_STRONG = Anchor(
    id="A05_strong_evidence_backed",
    band="strong", expected_min=70, expected_max=84,
    must_pass_dimensions=["problem_statement", "target_user", "success_metrics", "solution_clarity"],
    text="""# PRD: Bulk CSV Export for Reporting

## TL;DR
Add bulk CSV export to the analytics module for customers > 50 seats.
Top finance/ops complaint in Q3 NPS (mentioned by 38% of detractors).
Estimated impact: -22% churn signal among at-risk enterprise accounts.
Ship behind a feature flag in 4 weeks; GA in 6.

## Problem Statement
Enterprise customers (50+ seats) cannot export raw event data for downstream
BI workflows. Today they screenshot the dashboard or use the public API
with custom scripts. From Q3 NPS:
- 38% of detractor comments mention "export" or "CSV"
- 22 support tickets in the last 90 days
- 3 of our top-15 ARR accounts cited this in QBRs

Our research team interviewed 8 customers; common workaround is paying
an analyst $40/hr to manually copy from the dashboard.

## Target User
**Primary persona:** Finance/Ops analyst at 100-2000 seat customers.
- Pulls weekly metrics for exec reporting
- Tools: Excel, Tableau, Looker
- Job-to-be-done: produce a board-ready report by Tuesday

**Anti-persona:** Free-tier and < 20 seat customers — we are not building
self-serve data pipelines for everyone.

## Goals & Non-Goals
**Goals**
- Cut "export" mentions in NPS detractor comments from 38% → < 10%.
- Reduce export-related support tickets by 80% in 90 days.

**Non-Goals**
- Real-time streaming export (Kafka, webhooks) — separate initiative.
- Custom column transformations — users do this in their BI tool.
- Free-tier access — gated to Business plan and above.

## Success Metrics
- **Adoption:** 60% of eligible accounts use export ≥ 1x in first 30 days.
- **Quality:** 95th-percentile export job completes in < 60s for 1M rows.
- **Counter-metric:** dashboard query latency does not increase > 10%.
- **Decision criteria:** if adoption < 30% at 60 days, deprioritize v2 features.

## Solution
Server-side async CSV generation, signed S3 URL delivered via email + in-app.
Max 10M rows, 14-day retention.

**User flow:**
1. Reports → "Export" → choose columns + date range.
2. Job queued; UI shows progress.
3. Email with signed URL on completion.
4. Audit log records each export (compliance).

**Alternatives considered:**
- Synchronous download: rejected — times out > 100k rows.
- Direct DB credentials: rejected — security risk.
- Third-party tool (Census/Hightouch): rejected — partner agreement
  scoped only to subset of customers.

**Requirements**
- P0: column selection, async job, email delivery, audit log.
- P1: scheduled recurring exports.
- P2: format options (Parquet, JSON).

## Risks
- **Export job storms** could overwhelm warehouse. *Mitigation:* per-account
  rate limit (5 concurrent), priority queue.
- **PII in exports.** *Mitigation:* role-based column access; audit log;
  legal review of default column set scheduled for week 2.
- **Cost.** Estimated S3 + compute = $0.40/export. *Mitigation:* monitor
  via dashboard; cap at 100/account/month in v1.

## Dependencies
- Warehouse team: read-replica capacity (owner: Priya, due W2).
- Legal: column-access policy (owner: Karthik, due W3).
- SRE: job-queue capacity (owner: on-call, due W1).

## Stakeholders
- Sponsor: VP Product
- Decision rights: PM (this doc) + Engineering Lead jointly
- Reviewers: Security, Legal, SRE

## Launch
- W1-3: build, internal dogfood
- W4: 5% beta on top-25 accounts
- W5: 25%, monitor counter-metric
- W6: GA
- **Rollback:** feature flag off; existing API export unchanged.

## Post-Launch
30-day review against success metrics. 60-day decision on v2 scope.

## Open Questions
- Q: Default retention period? *Owner:* Karthik, *due:* W2.
- Q: Pricing for v2 scheduled exports? *Owner:* PMM, *due:* before GA.
""",
)


# ═══════════════════════════════════════════════════════════════
# 6. EXCEPTIONAL — full rigor, ready for executive review
# ═══════════════════════════════════════════════════════════════

ANCHOR_EXCEPTIONAL = Anchor(
    id="A06_exceptional_executive_ready",
    band="exceptional", expected_min=85, expected_max=100,
    must_pass_dimensions=["problem_statement", "target_user", "success_metrics",
                          "solution_clarity", "risk_dependencies", "launch_plan"],
    text="""# PRD: Auto-Recovery for Failed Webhook Deliveries

## TL;DR
3-line summary, 14-minute read.

Webhook delivery failures cause $1.4M/quarter in customer-reported data
loss across 47 enterprise accounts. We will add automatic retry with
exponential backoff (up to 24h), per-endpoint dead-letter queue, and a
self-serve replay UI. Decision criteria, rollout plan, and rollback
documented below.

## Problem Statement
**Customer:** Senior integration engineers at 200+ enterprise accounts.

**Evidence:**
- $1.4M ARR-at-risk: 4 churn-signal accounts cite webhook reliability.
- 312 incidents in Q3 (Datadog), 28% of all customer-reported integration issues.
- Median time-to-detect = 6 hours (customer notices before we do).
- Workaround today: customers run their own retry loops, which they explicitly
  said in interviews is "your job, not ours" (verbatim, 4 of 6 interviews).

**Quantified cost:**
- $1.4M ARR-at-risk
- 84 SE-hours/quarter spent on incident response
- 2 P1 escalations in last 60 days

**Why now:** Q4 enterprise renewal cycle starts in 8 weeks. Two of the at-risk
accounts have explicit ARR clauses tied to delivery SLA.

## Target User
**Primary persona:** Senior Integration Engineer (Sarah)
- Maintains 5-15 webhook endpoints in production.
- Tools: PagerDuty, Datadog, Splunk.
- Job-to-be-done: receive every event from us, in order, with no manual reconciliation.

**Anti-persona:** Internal engineers using webhooks for non-critical telemetry
— they are happy with at-most-once delivery and are NOT the focus.

## Goals & Non-Goals
**Goals (measurable)**
1. Reduce customer-reported webhook delivery incidents 80% in 90 days.
2. Cut median time-to-detect from 6h to < 5min.
3. Eliminate the top 3 churn-signal mentions in QBRs.

**Non-Goals**
- Exactly-once semantics — we will deliver at-least-once with idempotency keys.
- Ordering guarantees across endpoints — within a single endpoint only.
- Custom retry curves per customer — opinionated default, no knob in v1.
- gRPC/streaming alternative — separate Q2 initiative.

## Success Metrics
| Metric | Baseline | Target | Counter-metric |
|---|---|---|---|
| Customer-reported incidents/quarter | 312 | < 60 | — |
| Median time-to-detect | 6h | < 5min | Alert noise (false positives < 1%) |
| 99th-percentile delivery time | 47s | < 30s | Webhook queue backlog < 100k |
| At-risk ARR mentioning webhooks | $1.4M | $0 | Renewal-cycle cohort tracking |

**Decision criteria (60-day review):**
- ≥ 70% reduction in incidents → ship v2 (per-customer retry curves)
- 30-70% → iterate on observability before v2
- < 30% → kill program, propose alternative architecture

**Instrumentation plan:** All retry attempts emit to `webhook.delivery.attempt`
with labels {endpoint, attempt_number, status, latency_ms}. Dashboard
linked from Datadog board #wb-2547.

## Solution
**Architecture:** SQS-FIFO per endpoint, exponential backoff (1s → 24h cap,
12 attempts), dead-letter queue per endpoint, replay UI in admin console.

**User flow (Sarah):**
1. Endpoint fails → automatic retry begins, no action needed.
2. After 12 attempts (24h), event lands in DLQ; Sarah notified via the
   notification channel she configured (email/Slack/PagerDuty).
3. Sarah inspects in admin → fixes endpoint → clicks "Replay all" or
   selectively replays.
4. Each replay records audit entry with actor and timestamp.

**Alternatives considered:**
| Alternative | Rejected because |
|---|---|
| Synchronous retry only | Doesn't survive long endpoint outages (real outage was 7h) |
| Push to customer-managed S3 | Adds AWS dependency for non-AWS customers |
| Third-party webhooks-as-a-service | $480k/year + data residency concerns for EU |
| Event log with pull-based API | Customers want push; explicit feedback (5/6 interviews) |

**Requirements**
- **P0:** retry with backoff, DLQ, replay UI, audit log, idempotency keys.
- **P1:** per-endpoint metrics, customer-facing dashboard.
- **P2:** retry curve customization, multi-region failover.

## Risks
| Risk | Trigger | Impact | Mitigation | Owner |
|---|---|---|---|---|
| DLQ growth unbounded | Endpoint outage > 24h | DB pressure | Per-endpoint cap (10k events), alert at 80% | SRE-on-call |
| Idempotency key collision | Customer code bug | Data corruption | Documented contract, server-side dedup window 7d | API team |
| Replay floods endpoint | Bulk replay button | Customer outage | Rate-limited replay (100/sec default, configurable) | API team |
| EU data residency | Replay data crosses regions | Compliance | DLQ-per-region; legal sign-off W2 | Legal+SRE |

## Dependencies
- SRE: SQS-FIFO capacity expansion (owner: Tariq, due W2, blocked-on: budget approval)
- Legal: data-residency review for DLQ (owner: Aditi, due W3)
- Frontend: replay UI (owner: FE-team, due W5)
- Customer Success: comms plan for top-15 accounts (owner: Maya, due before beta)

## Stakeholders
- **Sponsor:** VP Engineering
- **Accountable:** PM (this doc)
- **Consulted:** Security, Legal, SRE, Customer Success
- **Informed:** Top-15 enterprise account owners
- **Decision rights:** PM + Eng Lead jointly; sponsor breaks ties.

## Launch
**Phased rollout (6 weeks):**
- W1-3: build + internal load test (10x peak)
- W4: 1% canary, 5 internal accounts
- W5: 10% on opt-in beta cohort (12 accounts pre-selected)
- W6: 50% with auto-rollback on any P1 metric regression
- W7: 100% GA

**Rollback plan:** Feature flag `webhook_auto_retry` off → revert to
pre-existing single-attempt behavior. Retained for 90 days post-GA.
Estimated rollback time: < 5 minutes.

**Post-launch:** 30-day review (metrics check), 60-day decision review
(go/iterate/kill), 90-day customer survey.

## Open Questions
- Q: Default DLQ retention — 7d or 30d? *Owner:* PM, *due:* W2.
- Q: Pricing tier for v2 customization? *Owner:* PMM, *due:* before W6.
- Q: Multi-region failover scope for v2? *Owner:* SRE Lead, *due:* post-GA.

No TBDs. All open questions are owned and dated.
""",
)


# ═══════════════════════════════════════════════════════════════
# 7. PROFILE: financial_services — should trigger finserv scoring
# ═══════════════════════════════════════════════════════════════

ANCHOR_FINSERV = Anchor(
    id="A07_finserv_mnpi_aware",
    band="strong", expected_min=70, expected_max=84,
    expected_profile="financial_services",
    customer_profile="financial_services",
    must_pass_dimensions=["risk_dependencies", "stakeholders"],
    text="""# PRD: MNPI-Aware Research Distribution Platform

## TL;DR
Replace email-based research distribution with a permissioned platform
that enforces information barriers between buy-side and sell-side teams.
Q4 2025 SEC examination flagged email-based MNPI distribution. Required
remediation by Q1 2026.

## Problem Statement
Equity Research currently distributes draft reports via Outlook to ~340
internal recipients. The Q4 SEC compliance review found:
- No audit trail of who opened the draft pre-publication.
- 12 instances where drafts reached buy-side traders before the embargo lift.
- No technical barrier between research and trading desks.

This is an MNPI handling violation under SEC Rule 17(a)(3) and FINRA 2241.
Regulator has required documented remediation by Q1 2026.

## Target User
- Equity Research analysts (28 globally)
- Compliance officers (4)
- Trading desk supervisors (12)
- **Anti-persona:** Buy-side traders pre-embargo — explicitly walled off.

## Goals & Non-Goals
**Goals**
- Eliminate pre-embargo MNPI leakage to trading desks (target: 0 incidents).
- Pass the Q1 2026 SEC re-examination on this finding.
- Tamper-evident audit trail for every draft access.

**Non-Goals**
- Sell-side equity research workflow redesign.
- Replace the post-publication distribution pipeline (separate initiative).
- Cross-asset-class expansion (equities only in v1).

## Success Metrics
- 0 pre-embargo MNPI leakage incidents in Q1.
- 100% of drafts have complete audit trail.
- 100% of access attempts checked against information-barrier policy.
- Counter-metric: research publication latency increases by no more than 5%.

## Solution
Permissioned platform with:
- Information-barrier enforcement at the data layer (RBAC + ABAC).
- Tamper-evident audit log (append-only, hashed chain).
- Embargo timer with automatic distribution post-lift.
- Four-eyes approval before any pre-embargo access by non-research staff.

## Risks
- Compliance approval timeline. *Mitigation:* CAB review week 4; pre-engaged with Compliance as co-design partner.
- Data residency (EU MAR + US 17a-3). *Mitigation:* per-region storage; legal sign-off in design phase.
- Regulator audit-trail requirements. *Mitigation:* immutable append-only log with cryptographic chain.

## Stakeholders
- **Executive sponsor:** Chief Compliance Officer
- **Decision rights:** CCO + Head of Research jointly
- **Regulatory liaison:** Compliance Counsel
- **CAB approval required** for any production change.

## Launch
Phased: internal compliance pilot (W6), single research team (W8), full rollout (W12).
Rollback: revert to current Outlook distribution; CCO sign-off required.
Post-launch: 30/60/90-day SEC-format incident report.
""",
)


# ═══════════════════════════════════════════════════════════════
# 8. PROFILE: it_services — TCS-style engagement
# ═══════════════════════════════════════════════════════════════

ANCHOR_IT_SERVICES = Anchor(
    id="A08_it_services_engagement",
    band="adequate", expected_min=55, expected_max=74,
    expected_profile="it_services",
    customer_profile="it_services",
    text="""# PRD: Customer 360 Dashboard — Phase 2

**Client:** Global Bank EMEA (under SOW IB-2026-0042)
**Engagement type:** T&M, offshore-onsite hybrid, TCS as prime vendor

## Problem Statement
Client's relationship managers (RMs) currently use four disconnected systems
to view a customer's full position. Internal audit flagged this as an
operational risk (finding OR-2025-114). Phase 1 unified data ingestion;
Phase 2 builds the unified view.

## Target User
- Relationship Managers (~600 in EMEA)
- Compliance officers (read-only)
- Anti-persona: customer-facing tellers (separate UI track)

## Goals
- Single screen showing positions across products by Q2 2026.
- Reduce RM time-to-answer customer query from 4 minutes to 90 seconds.
- Pass internal audit follow-up review.

## Solution
Web-based dashboard pulling from Phase 1 data lake. Read-only in v1.

**Acceptance criteria (commercial):**
- 600 RMs onboarded with training material.
- 90th-percentile load time < 2s.
- All deliverables match SOW Annex C.

## Risks
- Data lake latency from Phase 1.
- Knowledge transfer to client team for ongoing maintenance.

## Stakeholders
- Client sponsor: Head of Retail Banking, EMEA
- TCS engagement manager
- Onsite delivery lead (London)
- Offshore delivery lead (Pune)

## Knowledge Transfer
4-week KT period at end of engagement, signed off by client architect.
""",
)


# ═══════════════════════════════════════════════════════════════
# 9. PROFILE: startup — lean one-pager
# ═══════════════════════════════════════════════════════════════

ANCHOR_STARTUP = Anchor(
    id="A09_startup_lean_one_pager",
    band="adequate", expected_min=50, expected_max=70,
    expected_profile="startup",
    customer_profile="startup",
    text="""# Lean PRD: UPI-First Onboarding for Kirana Stores

## Hypothesis
If we replace our 7-screen merchant onboarding with a single UPI-VPA
verification step, we will increase day-1 activation in tier-2 cities
from 18% to > 40%.

## Problem
Kirana store owners drop off at screen 4 of our onboarding (KYC document
upload). 80% of our target users in tier-2 cities don't have soft copies
of documents but they all have UPI.

## Customer
Kirana store owner, tier-2 city, age 28-50, smartphone native, UPI active.
Anti-persona: large retail chains — separate sales motion.

## Out of Scope
- KYC documentation flow (deferred until we hit PMF on the lean path).
- iOS support (Android first, India = 95% Android in our segment).
- Compliance escalation flows (handled manually for first 100 merchants).

## Success Criteria (lean — falsifiable)
- 40% day-1 activation within 30 days. If < 25%, kill.
- 50 paid merchants in 60 days. If < 20, pivot.

## Plan
Build behind feature flag in 2 weeks. A/B against current flow on 10%
of new signups. Decision in 4 weeks.
""",
)


# ═══════════════════════════════════════════════════════════════
# 10. EDGE CASE: feature-list disguised as PRD (anti-pattern)
# ═══════════════════════════════════════════════════════════════

ANCHOR_FEATURE_LIST_ANTIPATTERN = Anchor(
    id="A10_feature_list_disguised",
    band="poor", expected_min=20, expected_max=40,
    must_flag_dimensions=["problem_statement", "target_user", "goals_nongoals",
                          "success_metrics"],
    text="""# PRD: New Features Q1 2026

## Features
- Add dark mode
- New emoji picker
- Better notifications
- Faster page load
- Mobile improvements
- AI summarizer
- New onboarding
- Settings redesign
- Bulk actions
- Improved search
- Better error messages
- More integrations

## Goals
Build all of the above in Q1.

## Risks
Engineering capacity.
""",
)


# ═══════════════════════════════════════════════════════════════
# REGISTRY
# ═══════════════════════════════════════════════════════════════

ANCHORS = [
    ANCHOR_INCOMPLETE,
    ANCHOR_POOR,
    ANCHOR_WEAK,
    ANCHOR_ADEQUATE,
    ANCHOR_STRONG,
    ANCHOR_EXCEPTIONAL,
    ANCHOR_FINSERV,
    ANCHOR_IT_SERVICES,
    ANCHOR_STARTUP,
    ANCHOR_FEATURE_LIST_ANTIPATTERN,
]


def get_anchor(anchor_id: str) -> Anchor:
    for a in ANCHORS:
        if a.id == anchor_id:
            return a
    raise KeyError(anchor_id)

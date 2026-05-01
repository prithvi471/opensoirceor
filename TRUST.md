# Trust & Data Handling — Aegis PM

**Last reviewed:** 2026-05-01

This page is the one-page version. For the full technical detail
(redaction patterns, audit-log schema, env vars, etc.) see
[SECURITY.md](SECURITY.md).

---

## TL;DR

| If you're worried about… | Aegis's answer |
|---|---|
| **Sensitive PRDs going to the cloud** | Don't use the cloud path. Use **rules-only mode** or **local Ollama** — both run entirely on your machine, zero network. |
| **PII / customer data leaking** | Turn on `AEGIS_REDACT=1`. Emails, phones, PAN, Aadhaar, SSN, card numbers, API keys, JWTs are stripped *before* the prompt leaves your box. |
| **Audit trail for compliance** | Every LLM call appends a JSONL row with **only hashes** — no cleartext prompts, no cleartext responses. The log is yours; we never see it. |
| **MNPI / regulated content** | Aegis flags MNPI markers in prompts (it does not strip them — surfaces the flag for you). For SEC/FINRA work, run rules-only or local-only mode. |
| **Vendor lock-in** | None. The free, offline path uses no vendor at all. The cloud path is provider-agnostic (Groq, OpenRouter, Gemini, OpenAI, Anthropic, Azure, your own self-hosted endpoint — all interchangeable). |
| **SOC2 / HIPAA** | We don't have an attestation. Don't paste regulated data into the cloud path. Rules-only / local-Ollama path is the right answer for your use case. |

---

## What data goes where, by mode

There are three modes. Pick the one that matches your data sensitivity.

### Mode 1: Rules-only (regex + heuristics, no LLM)

```
Your PRD ──────────► Aegis (your machine) ──────────► Score
                            │
                            └─── never leaves your machine
```

- **Network calls:** Zero.
- **Cloud LLM calls:** Zero.
- **What gets logged:** Optionally, an audit row to `aegis_audit.jsonl` *on your machine* with input/output **hashes only**.
- **Eval pass rate:** 82% (see [LEADERBOARD.md](LEADERBOARD.md))
- **Best for:** Anyone whose data-handling policy forbids sending PRD content to a third-party API.

How to use:
```bash
python -m eval.runner --mode rules_only
```

### Mode 2: Local Ollama (LLM, your machine, no cloud)

```
Your PRD ──────────► Aegis ──HTTP──► Ollama (localhost:11434) ──────────► Score
                                          │
                                          └─── 8B-parameter Llama on your CPU/GPU
                                               never leaves your machine
```

- **Network calls:** Zero (Ollama is `localhost`).
- **Cloud LLM calls:** Zero.
- **What gets logged:** Audit row with hashes only.
- **Eval pass rate:** 84% (see [LEADERBOARD.md](LEADERBOARD.md))
- **Best for:** Finserv, healthcare, government, or any team whose data residency policy forbids cross-border data flow. The LLM runs in your data center / on your laptop.

How to use:
```bash
ollama pull llama3.1:8b
echo "AEGIS_LOCAL_BASE_URL=http://localhost:11434/v1" >> .env
echo "AEGIS_LOCAL_MODEL=llama3.1:8b" >> .env
python -m engine.verify --live      # confirms local path works
python -m eval.runner --mode llm
```

### Mode 3: Cloud LLM (Groq / OpenRouter / Gemini / OpenAI / Anthropic)

```
Your PRD ──[redacted if AEGIS_REDACT=1]──► <Provider> API ──────────► Score
                                              │
                                              └─── data leaves your machine
                                                   subject to provider's terms
```

- **Network calls:** One per analysis, to whichever provider key you set.
- **Cloud LLM calls:** Yes, to your chosen provider.
- **What we send:** The PRD text (redacted if `AEGIS_REDACT=1`), our 100-point rubric system prompt, no metadata about you or your org.
- **What we don't send:** Anything from previous calls. There is no per-user "memory."
- **What gets logged:** Audit row to your local `aegis_audit.jsonl` — hashes only. We (Aegis project) never see the log; it's a file on your disk.
- **Eval pass rate:** Varies by model, see [LEADERBOARD.md](LEADERBOARD.md).
- **Best for:** Teams comfortable sending PRD content to a public LLM provider and who want the highest-quality scoring.

⚠ **Each provider has its own data-handling policy.** Aegis does not control what they do with your prompts. If your data-handling policy is strict, use Mode 1 or Mode 2.

---

## The redaction layer

When `AEGIS_REDACT=1`, every cloud-bound prompt is run through a regex
sweep that strips these patterns *before* the network call:

| Pattern | Examples |
|---|---|
| Email | `user@example.com` → `[REDACTED:EMAIL]` |
| Phone | `+1-555-123-4567` → `[REDACTED:PHONE]` |
| US SSN | `123-45-6789` → `[REDACTED:SSN]` |
| Indian PAN | `ABCDE1234F` → `[REDACTED:PAN]` |
| Indian Aadhaar | `1234 5678 9012` → `[REDACTED:AADHAAR]` |
| Credit card | `4111-1111-1111-1111` → `[REDACTED:CARD]` |
| AWS access key | `AKIA…` → `[REDACTED:AWS_KEY]` |
| AWS secret | 40-char base64 → `[REDACTED:AWS_SECRET]` |
| OpenAI key | `sk-…` → `[REDACTED:OPENAI_KEY]` |
| Anthropic key | `sk-ant-…` → `[REDACTED:ANTHROPIC_KEY]` |
| GitHub PAT | `ghp_…` → `[REDACTED:GITHUB_PAT]` |
| JWT | three-segment base64-url → `[REDACTED:JWT]` |

**MNPI markers** ("MNPI", "material non-public", "inside information",
"earnings pre-announcement") are **flagged but not stripped**. The flag
goes into the audit log so a compliance officer can review which
prompts contained MNPI markers. The text itself stays — your code
chooses whether to proceed.

The redaction layer is conservative: when a pattern is ambiguous it
errs on *not* stripping. It is **not a substitute for a proper DLP
system**. Treat it as a defense-in-depth layer, not the only layer.

Tested by [tests/test_llm_client.py](tests/test_llm_client.py) — every
pattern has a test that proves the cleartext does NOT reach the
dispatcher.

---

## The audit log

Every LLM call appends one JSONL row to the path in `AEGIS_AUDIT_LOG`
(default: `./aegis_audit.jsonl`).

**Sample row (real schema, fictional values):**

```json
{
  "ts": "2026-05-01T14:32:01.421Z",
  "purpose": "prd_analyze",
  "provider": "openrouter",
  "model": "minimax/minimax-m2.5:free",
  "outcome": "ok",
  "used_fallback": false,
  "fallback_path": null,
  "fallback_provider": null,
  "duration_ms": 8920,
  "system_hash": "a3f9b1c0d4e6f8a2",
  "user_hash":   "1c2d3e4f5a6b7c8d",
  "response_hash": "9e8d7c6b5a4f3e2d",
  "system_chars": 4231,
  "user_chars": 6217,
  "response_chars": 3104,
  "redaction": {"EMAIL": 2, "PHONE": 1, "_mnpi_detected": false},
  "error": null
}
```

**The audit log NEVER contains prompt or response text.** Only
SHA-256 hashes (truncated to 16 chars). Rationale: the log is evidence
of *what was sent*, not the content. To reconstruct the original you
need both the hash *and* the source PRD — and you keep the source PRD
under your own retention policy, separate from the log.

For production, point `AEGIS_AUDIT_LOG` at append-only / immutable
storage:
- **AWS:** S3 with object lock
- **Azure:** Blob with immutable storage policy
- **On-prem:** Append-only filesystem mount

Tested by [tests/test_llm_client.py::TestAuditLog](tests/test_llm_client.py) —
the test deliberately writes known cleartext markers into a prompt and
asserts that those markers do NOT appear in the audit file.

---

## What this system is *not*

Honest list of claims we don't make:

- ❌ **Not SOC2-attested.** A SOC2 review is on the roadmap; not yet done. Don't rely on Aegis for SOC2 boundary evidence.
- ❌ **Not HIPAA-eligible.** Don't paste PHI into the cloud path.
- ❌ **Not a regulator-acceptable audit trail by itself.** The audit log captures *that something happened*, not the content. You still need source-document retention separately.
- ❌ **Not data-residency-aware in cloud mode.** Cloud LLM providers route to their default regions. Use Azure with a regional endpoint, or use Mode 2 (local Ollama), if you have residency requirements.
- ❌ **Not a replacement for human PM review.** Aegis scores PRDs; it doesn't decide whether to ship them.

---

## Operator checklist

If you're a security / compliance officer evaluating Aegis for your team, these are the questions to ask and where to find the answers:

| Question | Where to look |
|---|---|
| What data leaves the box, in each mode? | [SECURITY.md §"What gets sent off-box"](SECURITY.md) and the per-mode diagrams above |
| Is redaction tested? | [tests/test_llm_client.py::TestRedaction](tests/test_llm_client.py) — 15 tests, one per pattern |
| Is the audit log tested to never contain cleartext? | [tests/test_llm_client.py::TestAuditLog::test_audit_contains_only_hashes_no_cleartext](tests/test_llm_client.py) |
| What providers are supported, and how do I lock to one? | [BUDGET.md](BUDGET.md) for the list; `AEGIS_PROVIDER=<name>` to lock |
| Can I run with no cloud at all? | Yes — Mode 1 (rules-only) or Mode 2 (Ollama). Set neither `OPENAI_API_KEY` nor `ANTHROPIC_API_KEY` etc. |
| Are there third-party penetration test results? | Not yet. The codebase is open-source; you can audit it directly |
| What is the patch cadence for security issues? | Best-effort. The repo's security advisories flow is the right channel: https://github.com/prithvi471/opensoirceor/security/advisories/new |

---

## Reporting issues

For a security vulnerability or DLP gap, **do not file a public GitHub issue**.
Use the GitHub private security advisory:
https://github.com/prithvi471/opensoirceor/security/advisories/new

For a non-security data-handling clarification, open a regular issue
using the [bug report template](.github/ISSUE_TEMPLATE/bug_report.yml).

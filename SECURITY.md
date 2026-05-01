# Security & Data Handling

This document is the authoritative source on what Aegis sends where, when,
and how to control it. Read it before pasting any non-public document
into the system.

---

## What gets sent off-box

| Operation | Network call | Data sent |
|---|---|---|
| `eng.scan_prd(text)` | **None** | All processing local (regex on `text`) |
| `eng.search_knowledge(query)` | None (after first model download) | Local |
| `eng.analyze_prd(text)` | One call to your LLM provider | The PRD text + system prompt |
| `eng.generate_prd(input)` | One call to your LLM provider | The user's input fields + RAG context |

The structural-scan path (`scan_prd`, `eng.kb.search`) makes **no network
calls**. The full analysis path (`analyze_prd`, `generate_prd`) sends the
input text to whichever LLM provider is configured.

---

## Controls

All controls are environment variables. They take effect at process start.

| Variable | Default | Effect |
|---|---|---|
| `AEGIS_REDACT` | `0` (off) | When `1`, applies the [redaction layer](#redaction) before each LLM call. Prompts are never logged in cleartext regardless. |
| `AEGIS_AUDIT` | `1` (on) | When `1`, every LLM call appends a JSONL row to the audit log. Disable only if you have a stricter audit requirement that handles this elsewhere. |
| `AEGIS_AUDIT_LOG` | `./aegis_audit.jsonl` | Path to the audit log. Use a path that's owned by an immutable storage class in production. |
| `AEGIS_LOCAL_BASE_URL` | unset | OpenAI-compatible URL (Ollama, vLLM, llama.cpp). When set, **on cloud failure** the call is retried against this endpoint once. |
| `AEGIS_LOCAL_MODEL` | `llama-3-8b-instruct` | Model name to use for the local fallback. |
| `AEGIS_LOCAL_API_KEY` | `no-key-needed` | API key for the local endpoint, if it requires one. |
| `AEGIS_ENABLE_EXPERIMENTAL` | unset | Required to call modules 4–7. Off by default. |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `AZURE_OPENAI_API_KEY` | unset | Per-provider key. Auto-detected by the factory. |

---

## Redaction

When `AEGIS_REDACT=1`, the following patterns are replaced with
`[REDACTED:LABEL]` **before the prompt leaves the box**:

| Label | Pattern |
|---|---|
| `EMAIL` | RFC-5322-ish addresses |
| `PHONE` | International phone numbers |
| `SSN` | US Social Security numbers |
| `PAN` | Indian Permanent Account Numbers |
| `AADHAAR` | Indian Aadhaar (12 digits, 4-4-4 grouping ok) |
| `CARD` | 13–19 digit credit card numbers (with separators) |
| `AWS_KEY` | AKIA... access keys |
| `AWS_SECRET` | 40-char base64 secret strings |
| `OPENAI_KEY` | `sk-...` |
| `ANTHROPIC_KEY` | `sk-ant-...` |
| `GITHUB_PAT` | `ghp_...` |
| `JWT` | Three-segment base64-url tokens |

Plus a **non-stripping flag** (`_mnpi_detected: true`) is set in the audit
record when the prompt mentions: `MNPI`, `material non-public`,
`inside information`, or `earnings pre-announcement`. The text is **not**
stripped — surfacing the flag is the responsibility of the calling code,
which should refuse to proceed unless the caller has finserv approval.

**The redaction layer is conservative.** It will miss novel formats. It
is not a substitute for a proper DLP system. We err on the side of
not stripping when a pattern is ambiguous, because stripping a non-secret
that *looks* like one (e.g. a 14-digit SKU number that triggers `CARD`)
will silently degrade analysis quality.

If your data classification requires DLP-grade redaction, do that
upstream of Aegis and pass already-cleaned text in.

---

## Audit log

Every LLM call appends one JSONL row. The row records:

```json
{
  "ts": "2026-04-28T14:32:01.421Z",
  "purpose": "prd_analyze",
  "provider": "anthropic",
  "model": "claude-sonnet-4-20250514",
  "outcome": "ok",
  "used_fallback": false,
  "duration_ms": 2841,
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

**The audit log never contains prompt or response text.** Only SHA-256
hashes (truncated to 16 chars, sufficient to recognize duplicates and
prove non-repudiation if the source text is provided separately).

For production, point `AEGIS_AUDIT_LOG` at a path on append-only storage
(S3 with object lock, immutable Azure Blob, etc.) and rotate periodically.

---

## Local-model fallback

If `AEGIS_LOCAL_BASE_URL` is set, **and** the cloud call raises any
exception, the request is retried once against the local endpoint.

```bash
export AEGIS_LOCAL_BASE_URL=http://localhost:11434/v1   # Ollama default
export AEGIS_LOCAL_MODEL=llama3:8b
```

The fallback is opportunistic. It is not a guarantee of equivalent quality
— a local 8B model produces lower-quality analysis than Claude or GPT-4.
If your compliance posture requires *only* local processing, run with
`OPENAI_API_KEY` and `ANTHROPIC_API_KEY` unset and configure the local
endpoint as the primary via `base_url`:

```python
from engine.llm_client import LLMClient
llm = LLMClient(
    provider="openai",
    base_url="http://localhost:11434/v1",
    model="llama3:8b",
)
```

This forces all calls to the local endpoint with no cloud fallback.

---

## What this system is *not*

- **Not SOC2-attested.** A SOC2 review is on the roadmap; not yet done.
- **Not HIPAA-eligible.** Do not paste PHI in.
- **Not a regulator-acceptable audit trail by itself.** The audit log is
  hashes; it is evidence of *what was sent*, but reconstructing the
  original requires you to keep the source documents under your own
  retention policy.
- **Not data-residency aware.** Cloud LLM providers route to their default
  regions. Use `AZURE_OPENAI_API_KEY` with a regional endpoint, or run
  the local fallback exclusively, if you have residency requirements.

---

## Reporting issues

Found a redaction-pattern bypass or audit-log gap? Open a private security
issue. Do not file a public GitHub issue with example payloads.

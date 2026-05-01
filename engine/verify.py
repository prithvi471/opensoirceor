"""
Aegis PM — Setup Verification CLI
pm-ai-engine/engine/verify.py

Confirms a client's LLM provider setup before they run the analyzer.

Usage:
    python -m engine.verify           # config check only (no API call)
    python -m engine.verify --live    # actually round-trip a tiny prompt
    python -m engine.verify --json    # machine-readable output

Exit codes:
    0 — everything OK
    1 — no provider configured
    2 — provider configured but live call failed
"""

import argparse
import json
import os
import sys


# ═══════════════════════════════════════════════════════════════
# CONFIG INSPECTION (no network)
# ═══════════════════════════════════════════════════════════════

PROVIDER_DESCRIPTIONS = {
    "groq":       ("Groq",       "FREE — Llama 3.3 70B, ~30 req/min, no card"),
    "gemini":     ("Gemini",     "FREE — Gemini 2.0 Flash, 60 req/min"),
    "openrouter": ("OpenRouter", "FREE models available — DeepSeek, Llama"),
    "anthropic":  ("Claude",     "PAID — strongest baseline"),
    "openai":     ("OpenAI",     "PAID — gpt-4o-mini ~$0.15 per eval"),
    "azure":      ("Azure",      "ENTERPRISE — Azure OpenAI"),
    "ollama":     ("Ollama",     "LOCAL — zero cost, weaker quality"),
}


def inspect_config() -> dict:
    """Inspect env vars and return a configuration summary. No network calls."""
    from engine.llm_client import (
        _autodetect_provider, PROVIDER_PRESETS, create_llm_client,
    )
    from engine._env import dotenv_path

    primary = _autodetect_provider()
    fallback = os.environ.get("AEGIS_FALLBACK_PROVIDER", "").lower() or None
    local = os.environ.get("AEGIS_LOCAL_BASE_URL")

    summary = {
        "dotenv_loaded": dotenv_path() or None,
        "primary_provider": primary,
        "primary_description": None,
        "fallback_provider": fallback,
        "fallback_configured": False,
        "local_endpoint": local,
        "redact_enabled": os.environ.get("AEGIS_REDACT", "").lower() in ("1", "true", "yes", "on"),
        "audit_log": os.environ.get("AEGIS_AUDIT_LOG", "./aegis_audit.jsonl"),
        "warnings": [],
        "errors": [],
    }

    if primary:
        name_label, desc = PROVIDER_DESCRIPTIONS.get(primary, (primary, ""))
        summary["primary_description"] = f"{name_label} — {desc}"
        # Probe the client to confirm it constructs cleanly
        try:
            client = create_llm_client()
            info = client.get_info()
            summary["primary_model"] = info["model"]
            summary["primary_base_url"] = info.get("base_url")
        except Exception as e:
            summary["errors"].append(f"client construction failed: {e}")
    else:
        summary["errors"].append(
            "No LLM provider configured. Set GROQ_API_KEY (recommended) or "
            "GEMINI_API_KEY for free tier. See BUDGET.md."
        )

    if fallback:
        # Verify the fallback's env key is also set
        fb_preset = PROVIDER_PRESETS.get(fallback)
        if not fb_preset:
            summary["warnings"].append(
                f"AEGIS_FALLBACK_PROVIDER={fallback!r} is unknown; supported: "
                f"{', '.join(PROVIDER_PRESETS.keys())}"
            )
        elif fb_preset.get("env_key") and not os.environ.get(fb_preset["env_key"]):
            summary["warnings"].append(
                f"AEGIS_FALLBACK_PROVIDER={fallback} but {fb_preset['env_key']} is not set "
                f"— fallback will fail at runtime."
            )
        else:
            summary["fallback_configured"] = True

    if primary and fallback and primary == fallback:
        summary["warnings"].append(
            f"AEGIS_FALLBACK_PROVIDER={fallback} matches the primary provider "
            f"— the chain offers no redundancy."
        )

    if not summary["redact_enabled"]:
        summary["warnings"].append(
            "AEGIS_REDACT is off. Prompts go to the cloud unredacted. "
            "Set AEGIS_REDACT=1 if you handle PII / regulated data."
        )

    return summary


# ═══════════════════════════════════════════════════════════════
# LIVE ROUNDTRIP (one tiny call)
# ═══════════════════════════════════════════════════════════════

def live_check() -> dict:
    """
    Round-trip a 5-token prompt through the configured client.
    Returns {"ok": bool, "outcome": "...", "error": "..."}
    """
    from engine.llm_client import create_llm_client

    result = {"ok": False, "outcome": None, "error": None,
              "response_preview": None, "duration_ms": None}
    try:
        client = create_llm_client()
    except Exception as e:
        result["error"] = f"client construction failed: {e}"
        return result

    try:
        import time
        started = time.time()
        text = client.generate(
            system_prompt="Reply with exactly one word: pong",
            user_prompt="ping",
            temperature=0.0,
            max_tokens=10,
            audit=False,    # don't pollute audit log with verify pings
            purpose="verify_ping",
        )
        result["duration_ms"] = int((time.time() - started) * 1000)
        result["ok"] = True
        result["outcome"] = "ok"
        result["response_preview"] = (text or "").strip()[:50]
    except Exception as e:
        result["outcome"] = "live_call_failed"
        result["error"] = f"{type(e).__name__}: {str(e)[:300]}"

    return result


# ═══════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════

def _format_human(cfg: dict, live: dict = None) -> str:
    lines = []
    lines.append("Aegis PM — Provider Setup Check")
    lines.append("=" * 50)

    if cfg.get("dotenv_loaded"):
        lines.append(f"  .env file:  ✓ loaded from {cfg['dotenv_loaded']}")
    else:
        lines.append(f"  .env file:  — not loaded (using OS env vars only)")

    if cfg["primary_provider"]:
        lines.append(f"  Primary:    ✓ {cfg['primary_description']}")
        lines.append(f"              model={cfg.get('primary_model','?')}")
        if cfg.get("primary_base_url"):
            lines.append(f"              endpoint={cfg['primary_base_url']}")
    else:
        lines.append(f"  Primary:    ✗ NOT CONFIGURED")

    if cfg["fallback_provider"]:
        marker = "✓" if cfg["fallback_configured"] else "✗"
        lines.append(f"  Fallback:   {marker} {cfg['fallback_provider']} (cloud)")
    else:
        lines.append(f"  Fallback:   — none (set AEGIS_FALLBACK_PROVIDER for cross-provider redundancy)")

    if cfg["local_endpoint"]:
        lines.append(f"  Local:      ✓ {cfg['local_endpoint']}")
    else:
        lines.append(f"  Local:      — none")

    lines.append(f"  Redaction:  {'✓ on' if cfg['redact_enabled'] else '— off'}")
    lines.append(f"  Audit log:  {cfg['audit_log']}")

    if cfg["warnings"]:
        lines.append("")
        lines.append("Warnings:")
        for w in cfg["warnings"]:
            lines.append(f"  ⚠  {w}")

    if cfg["errors"]:
        lines.append("")
        lines.append("Errors:")
        for e in cfg["errors"]:
            lines.append(f"  ✗  {e}")

    if live is not None:
        lines.append("")
        lines.append("Live round-trip:")
        if live["ok"]:
            lines.append(f"  ✓ ok  ({live['duration_ms']}ms)  reply: {live.get('response_preview','')!r}")
        else:
            lines.append(f"  ✗ {live.get('outcome','failed')}: {live.get('error','')}")

    lines.append("=" * 50)
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Verify Aegis LLM provider setup.")
    ap.add_argument("--live", action="store_true",
                    help="Make a tiny live API call to verify credentials work.")
    ap.add_argument("--json", action="store_true",
                    help="Output machine-readable JSON instead of human text.")
    args = ap.parse_args()

    cfg = inspect_config()

    live = None
    if args.live and not cfg["errors"]:
        live = live_check()

    if args.json:
        out = {"config": cfg, "live": live}
        print(json.dumps(out, indent=2, default=str))
    else:
        print(_format_human(cfg, live))

    # Exit code
    if cfg["errors"]:
        sys.exit(1)
    if live is not None and not live["ok"]:
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()

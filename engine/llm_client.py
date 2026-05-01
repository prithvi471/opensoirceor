"""
Aegis PM — LLM Client (Provider-Agnostic, Audited)
pm-ai-engine/engine/llm_client.py

Wraps OpenAI / Anthropic / Azure OpenAI / local OpenAI-compatible servers
behind one interface. Every call goes through:

  1. Redaction layer  — strips obvious PII (emails, phones, SSN/PAN, card numbers,
                        AWS keys, JWTs, MNPI markers) before the prompt leaves the box.
                        Off by default; enable with redact=True or AEGIS_REDACT=1.
  2. Audit log        — append-only JSONL at AEGIS_AUDIT_LOG (default ./aegis_audit.jsonl).
                        Records prompt hashes, model, token counts, redaction stats,
                        and outcomes. Never records prompt or response text.
  3. Local fallback   — if cloud call fails AND a local OpenAI-compatible endpoint is
                        configured (AEGIS_LOCAL_BASE_URL), retry against it once.

The redaction layer is conservative — it errs toward NOT stripping when ambiguous.
It is not a replacement for a proper DLP system.
"""

import os
import re
import json
import time
import hashlib
import logging
from datetime import datetime
from typing import Optional, Tuple, Callable

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# Redaction patterns
# ═══════════════════════════════════════════════════════════════

REDACTION_PATTERNS = [
    # Order matters — MORE SPECIFIC FIRST.
    ("ANTHROPIC_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("OPENAI_KEY",  re.compile(r"\bsk-(?!ant-)[A-Za-z0-9_\-]{20,}\b")),
    ("AWS_KEY",     re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("AWS_SECRET",  re.compile(r"\b(?<![A-Za-z0-9/+])[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])\b")),
    ("GITHUB_PAT",  re.compile(r"\bghp_[A-Za-z0-9]{36,}\b")),
    ("JWT",         re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")),
    ("EMAIL",       re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    # Indian PAN (e.g. ABCDE1234F)
    ("PAN",         re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")),
    # Indian Aadhaar (12 digits, often spaced 4-4-4)
    ("AADHAAR",     re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")),
    # US SSN
    ("SSN",         re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    # Credit card (Luhn-ish — 13-19 digits with optional separators)
    ("CARD",        re.compile(r"\b(?:\d[ \-]?){13,19}\b")),
    # Phone numbers (international)
    ("PHONE",       re.compile(r"(?<!\d)\+?\d{1,3}[\s\-]?\(?\d{2,4}\)?[\s\-]?\d{3,4}[\s\-]?\d{3,4}(?!\d)")),
    # MNPI / regulatory markers — flag but DO NOT strip; surface to caller
]

MNPI_MARKERS = re.compile(
    r"\b(MNPI|material\s+non.?public|inside\s+information|earnings\s+pre.?announcement)\b",
    re.IGNORECASE,
)


def redact(text: str) -> Tuple[str, dict]:
    """
    Apply redaction patterns. Returns (redacted_text, stats).

    Stats: {"AWS_KEY": 0, "EMAIL": 2, ...}, plus "_mnpi_detected": bool.
    """
    if not text:
        return text, {}

    stats = {}
    out = text
    for label, pat in REDACTION_PATTERNS:
        # Skip very-loose CARD if there are no digit groups long enough
        matches = pat.findall(out)
        if matches:
            stats[label] = len(matches)
            out = pat.sub(f"[REDACTED:{label}]", out)

    if MNPI_MARKERS.search(text):
        stats["_mnpi_detected"] = True

    return out, stats


# Internal alias so methods that take a `redact: bool` parameter can still call
# the function without name-shadowing collisions.
_apply_redaction = redact


# ═══════════════════════════════════════════════════════════════
# Audit log
# ═══════════════════════════════════════════════════════════════

def _audit_path() -> str:
    return os.environ.get("AEGIS_AUDIT_LOG", "./aegis_audit.jsonl")


def _hash(s: str) -> str:
    if not s:
        return ""
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def write_audit(entry: dict) -> None:
    """Append a JSON line to the audit log. Never raises."""
    try:
        path = _audit_path()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True) if os.path.dirname(path) else None
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, default=str) + "\n")
    except Exception as e:
        # Never let audit failure break a request — log and move on.
        logger.warning(f"audit write failed: {e}")


# ═══════════════════════════════════════════════════════════════
# Default flag resolution
# ═══════════════════════════════════════════════════════════════

def _env_flag(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.lower() in ("1", "true", "yes", "on")


# ═══════════════════════════════════════════════════════════════
# LLMClient
# ═══════════════════════════════════════════════════════════════

class LLMClient:
    """
    Provider-agnostic LLM client with built-in redaction, audit logging,
    and local-model fallback.

    Construction:
        # Auto-detect from env
        llm = LLMClient()

        # Explicit
        llm = LLMClient(provider="anthropic", model="claude-sonnet-4-20250514")

        # Local OpenAI-compatible (Ollama, vLLM, etc.)
        llm = LLMClient(provider="openai", model="llama-3-70b",
                         base_url="http://localhost:11434/v1")

    Per-call overrides:
        llm.generate(system_prompt, user_prompt, redact=True)
    """

    def __init__(
        self,
        provider: str = "openai",
        model: str = "gpt-4o-mini",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        redact_default: Optional[bool] = None,
        audit_default: Optional[bool] = None,
        display_provider: Optional[str] = None,
    ):
        self.provider = provider.lower()
        # display_provider lets create_llm_client tell the user "ollama"
        # even though the underlying transport is "openai" (Ollama exposes
        # an OpenAI-compatible endpoint). Falls back to provider when unset.
        self.display_provider = (display_provider or provider).lower()
        self.model = model
        self.base_url = base_url
        self.client = None

        # Defaults from env, overridable per call
        self.redact_default = redact_default if redact_default is not None else _env_flag("AEGIS_REDACT", False)
        self.audit_default = audit_default if audit_default is not None else _env_flag("AEGIS_AUDIT", True)

        # ── Cloud fallback (e.g. Groq primary → Gemini secondary) ──
        # Set AEGIS_FALLBACK_PROVIDER=gemini (or any preset name) to enable.
        # The fallback provider must have its own env-key set; otherwise it's skipped.
        self.fallback_provider_name = os.environ.get("AEGIS_FALLBACK_PROVIDER", "").lower() or None
        self._fallback_client = None  # lazy-built on first failure

        # ── Local fallback (OpenAI-compatible endpoint, last resort) ──
        self.local_base_url = os.environ.get("AEGIS_LOCAL_BASE_URL")
        self.local_model = os.environ.get("AEGIS_LOCAL_MODEL", "llama-3-8b-instruct")

        # Resolve API key
        if not api_key:
            if self.provider == "anthropic":
                api_key = os.environ.get("ANTHROPIC_API_KEY")
            elif self.provider == "azure":
                api_key = os.environ.get("AZURE_OPENAI_API_KEY")
            else:
                api_key = os.environ.get("OPENAI_API_KEY")

        if not api_key and self.provider != "openai":
            # OpenAI-compat may not need a key for local servers
            logger.warning(f"⚠️ No API key for {self.provider}. Calls will fail unless using local endpoint.")

        if self.provider == "anthropic":
            self._init_anthropic(api_key)
        elif self.provider == "azure":
            self._init_azure(api_key, base_url)
        else:
            self._init_openai(api_key, base_url)

        logger.info(
            f"✅ LLM Client ready: {self.provider}/{self.model} "
            f"(redact={self.redact_default}, audit={self.audit_default}, "
            f"cloud_fallback={self.fallback_provider_name or 'off'}, "
            f"local_fallback={'on' if self.local_base_url else 'off'})"
        )

    # ───────────────────────────────────────────
    # Provider init
    # ───────────────────────────────────────────

    def _init_openai(self, api_key, base_url=None):
        try:
            import openai
            kwargs = {}
            if api_key: kwargs["api_key"] = api_key
            if base_url: kwargs["base_url"] = base_url
            self.client = openai.OpenAI(**kwargs)
        except ImportError:
            logger.error("openai not installed. pip install openai")
            raise

    def _init_anthropic(self, api_key):
        try:
            import anthropic
            kwargs = {}
            if api_key: kwargs["api_key"] = api_key
            self.client = anthropic.Anthropic(**kwargs)
        except ImportError:
            logger.error("anthropic not installed. pip install anthropic")
            raise

    def _init_azure(self, api_key, base_url=None):
        try:
            import openai
            self.client = openai.AzureOpenAI(
                api_key=api_key,
                azure_endpoint=base_url or os.environ.get("AZURE_OPENAI_ENDPOINT", ""),
                api_version="2024-02-15-preview",
            )
        except ImportError:
            logger.error("openai not installed. pip install openai")
            raise

    # ───────────────────────────────────────────
    # Public API
    # ───────────────────────────────────────────

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        max_tokens: int = 4000,
        json_mode: bool = False,
        redact: Optional[bool] = None,
        audit: Optional[bool] = None,
        purpose: str = "",
    ) -> str:
        """
        Generate text. Optionally redact + audit.

        purpose: short tag ("prd_generate", "prd_analyze", ...) recorded in audit log.
        """
        do_redact = self.redact_default if redact is None else redact
        do_audit = self.audit_default if audit is None else audit

        # ── 1. Redact ──
        red_stats = {}
        sys_used, usr_used = system_prompt, user_prompt
        if do_redact:
            sys_used, sys_stats = _apply_redaction(system_prompt)
            usr_used, usr_stats = _apply_redaction(user_prompt)
            for k, v in sys_stats.items():
                red_stats[k] = red_stats.get(k, 0) + (v if isinstance(v, int) else 0)
            for k, v in usr_stats.items():
                red_stats[k] = red_stats.get(k, 0) + (v if isinstance(v, int) else 0)
            if sys_stats.get("_mnpi_detected") or usr_stats.get("_mnpi_detected"):
                red_stats["_mnpi_detected"] = True

        # ── 2. Try the chain: primary → cloud_fallback → local ──
        started = time.time()
        outcome = "ok"
        errors = []                  # accumulated error strings across the chain
        response_text = ""
        used_fallback = False        # True if any non-primary step served the response
        fallback_path = None         # "cloud" | "local" | None — which step served it

        # Build the ordered attempt list dynamically (only steps actually configured)
        attempts = [("primary", lambda: self._dispatch(
            sys_used, usr_used, temperature, max_tokens, json_mode))]
        if self.fallback_provider_name:
            attempts.append(("cloud", lambda: self._call_cloud_fallback(
                sys_used, usr_used, temperature, max_tokens, json_mode)))
        if self.local_base_url:
            attempts.append(("local", lambda: self._call_local(
                sys_used, usr_used, temperature, max_tokens)))

        succeeded = False
        for stage_name, fn in attempts:
            try:
                response_text = fn()
                succeeded = True
                if stage_name == "primary":
                    outcome = "ok"
                else:
                    outcome = f"fallback_{stage_name}_ok"
                    used_fallback = True
                    fallback_path = stage_name
                break
            except Exception as e:
                errors.append(f"{stage_name}={str(e)[:200]}")
                logger.warning(f"LLM call stage={stage_name} failed: {str(e)[:200]}")
                if stage_name == "primary":
                    outcome = "primary_failed"

        if not succeeded:
            outcome = "all_failed" if len(attempts) > 1 else "primary_failed"
            error_msg = "; ".join(errors)
            logger.exception("LLM call failed (no recovery)")
            if do_audit:
                self._audit(purpose, sys_used, usr_used, response_text, red_stats,
                            started, outcome, error_msg, used_fallback,
                            fallback_path=fallback_path)
            raise RuntimeError(error_msg)

        # ── 4. Audit ──
        error_msg = "; ".join(errors) if errors else None
        if do_audit:
            self._audit(purpose, sys_used, usr_used, response_text, red_stats,
                        started, outcome, error_msg, used_fallback,
                        fallback_path=fallback_path)

        return response_text

    # ───────────────────────────────────────────
    # Dispatch
    # ───────────────────────────────────────────

    def _dispatch(self, system_prompt, user_prompt, temperature, max_tokens, json_mode):
        if self.client is None:
            raise RuntimeError(f"LLM client not initialized for provider: {self.provider}")
        if self.provider == "anthropic":
            return self._call_anthropic(system_prompt, user_prompt, temperature, max_tokens, json_mode)
        return self._call_openai(self.client, self.model, system_prompt, user_prompt,
                                 temperature, max_tokens, json_mode)

    def _call_openai(self, client, model, system_prompt, user_prompt, temperature, max_tokens, json_mode):
        # Groq, OpenRouter, Gemini-via-OpenAI, and Ollama all accept the OpenAI
        # chat.completions API but treat `response_format={"type":"json_object"}`
        # differently. Groq's validator is strict and 400s on the slightest
        # imperfection from llama-3.3-70b-versatile (extra commentary, trailing
        # comma, unescaped quote in a long string). Only ask for response_format
        # when we're hitting the genuine OpenAI endpoint.
        is_native_openai = self._is_native_openai_endpoint()

        if json_mode and not is_native_openai:
            # Append the JSON-only instruction to the system prompt instead.
            # Callers should be parsing the JSON robustly — see analyzer.
            system_prompt = system_prompt + (
                "\n\nIMPORTANT: Respond with ONLY a single valid JSON object. "
                "No markdown fences, no explanation, no commentary. "
                "Start with { and end with }."
            )

        kwargs = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode and is_native_openai:
            kwargs["response_format"] = {"type": "json_object"}
        response = client.chat.completions.create(**kwargs)
        return response.choices[0].message.content

    def _is_native_openai_endpoint(self) -> bool:
        """True only for the genuine OpenAI / Azure-OpenAI endpoint.
        For any custom base_url (Groq, OpenRouter, Gemini-compat, Ollama, vLLM),
        we cannot rely on response_format strict-mode behaving the same way."""
        if self.provider == "azure":
            return True
        if not self.base_url:
            return True   # default OpenAI endpoint
        return "openai.com" in (self.base_url or "")

    def _call_anthropic(self, system_prompt, user_prompt, temperature, max_tokens, json_mode):
        user_content = user_prompt
        if json_mode:
            user_content += "\n\nRespond with ONLY valid JSON. No markdown fences. No commentary."
        response = self.client.messages.create(
            model=self.model, max_tokens=max_tokens, temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_content}],
        )
        text = ""
        for block in response.content:
            if hasattr(block, "text"):
                text += block.text
        return text

    def _call_local(self, system_prompt, user_prompt, temperature, max_tokens):
        try:
            import openai
        except ImportError:
            raise RuntimeError("openai SDK required for local fallback")
        local = openai.OpenAI(
            api_key=os.environ.get("AEGIS_LOCAL_API_KEY", "no-key-needed"),
            base_url=self.local_base_url,
        )
        return self._call_openai(
            local, self.local_model, system_prompt, user_prompt,
            temperature, max_tokens, json_mode=False,
        )

    def _call_cloud_fallback(self, system_prompt, user_prompt, temperature, max_tokens, json_mode):
        """
        Call the configured cloud-fallback provider (e.g. Gemini if Groq is primary).
        Lazy-builds the secondary client on first use.
        """
        if not self.fallback_provider_name:
            raise RuntimeError("no cloud fallback provider configured")

        if self._fallback_client is None:
            # Build a fresh LLMClient for the fallback provider, with audit/redact
            # OFF (the primary call already handles those, and we don't want double-counting).
            self._fallback_client = create_llm_client(
                provider=self.fallback_provider_name,
                redact_default=False, audit_default=False,
            )

        return self._fallback_client.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=json_mode,
            redact=False,    # already redacted upstream if needed
            audit=False,     # parent client owns the audit row
        )

    # ───────────────────────────────────────────
    # Audit
    # ───────────────────────────────────────────

    def _audit(self, purpose, system_prompt, user_prompt, response_text,
               red_stats, started, outcome, error_msg, used_fallback,
               fallback_path=None):
        entry = {
            "ts": datetime.utcnow().isoformat() + "Z",
            "purpose": purpose,
            "provider": self.provider,
            "model": self.model,
            "outcome": outcome,
            "used_fallback": used_fallback,
            "fallback_path": fallback_path,    # "cloud" | "local" | None
            "fallback_provider": self.fallback_provider_name,
            "duration_ms": int((time.time() - started) * 1000),
            "system_hash": _hash(system_prompt),
            "user_hash": _hash(user_prompt),
            "response_hash": _hash(response_text),
            "system_chars": len(system_prompt or ""),
            "user_chars": len(user_prompt or ""),
            "response_chars": len(response_text or ""),
            "redaction": red_stats,
            "error": error_msg,
        }
        write_audit(entry)

    # ───────────────────────────────────────────
    # Introspection
    # ───────────────────────────────────────────

    def is_available(self) -> bool:
        return self.client is not None

    def get_info(self) -> dict:
        return {
            "provider": self.display_provider,
            "transport": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "available": self.is_available(),
            "redact_default": self.redact_default,
            "audit_default": self.audit_default,
            "cloud_fallback": self.fallback_provider_name,
            "local_fallback": bool(self.local_base_url),
            "audit_log": _audit_path(),
        }


# ═══════════════════════════════════════════════════════════════
# Provider presets
#
# All cloud providers below speak the OpenAI-compatible chat completions API,
# so we wire them up through provider="openai" with a custom base_url.
# Auto-detection picks the FIRST env var found, in the order listed.
#
# Detection priority:
#   1. ANTHROPIC_API_KEY    → Claude (paid)
#   2. GROQ_API_KEY         → Groq, free tier (Llama 3.3 70B)         ← recommended free path
#   3. OPENROUTER_API_KEY   → OpenRouter (free models available)
#   4. GEMINI_API_KEY       → Google Gemini (free tier)
#   5. AZURE_OPENAI_API_KEY → Azure OpenAI (enterprise)
#   6. OPENAI_API_KEY       → OpenAI (paid, default)
#   7. AEGIS_LOCAL_BASE_URL → Local Ollama / vLLM / llama.cpp (zero-cost)
# ═══════════════════════════════════════════════════════════════

PROVIDER_PRESETS = {
    "groq": {
        "env_key": "GROQ_API_KEY",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "transport": "openai",  # Groq is OpenAI-compatible
        "is_free_tier": True,
    },
    "openrouter": {
        "env_key": "OPENROUTER_API_KEY",
        "base_url": "https://openrouter.ai/api/v1",
        # Default model picked for apples-to-apples comparison with Groq's
        # llama-3.3-70b-versatile (same model class). OpenRouter's free-tier
        # model catalog rotates; check `curl https://openrouter.ai/api/v1/models`
        # for current options if you hit a 404. Override per-call with
        # AEGIS_MODEL=<other-id> if you want a different free model.
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
        "transport": "openai",
        "is_free_tier": True,
    },
    "gemini": {
        "env_key": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "default_model": "gemini-2.0-flash",
        "transport": "openai",
        "is_free_tier": True,
    },
    "ollama": {
        "env_key": None,  # No key — gated by AEGIS_LOCAL_BASE_URL
        "base_url": None,  # Comes from AEGIS_LOCAL_BASE_URL or http://localhost:11434/v1
        "default_model": "llama3.1:8b",
        "transport": "openai",
        "is_free_tier": True,
    },
    "openai": {
        "env_key": "OPENAI_API_KEY",
        "base_url": None,  # default OpenAI endpoint
        "default_model": "gpt-4o-mini",
        "transport": "openai",
        "is_free_tier": False,
    },
    "anthropic": {
        "env_key": "ANTHROPIC_API_KEY",
        "base_url": None,
        "default_model": "claude-sonnet-4-20250514",
        "transport": "anthropic",
        "is_free_tier": False,
    },
    "azure": {
        "env_key": "AZURE_OPENAI_API_KEY",
        "base_url": None,  # set via AZURE_OPENAI_ENDPOINT env var
        "default_model": "gpt-4o-mini",
        "transport": "azure",
        "is_free_tier": False,
    },
}


# Order in which auto-detection tries providers
AUTODETECT_ORDER = [
    "anthropic",     # if you've paid for Claude, prefer it
    "groq",          # otherwise prefer Groq (free, fast, capable)
    "openrouter",    # then OpenRouter free tier
    "gemini",        # then Gemini free tier
    "azure",         # enterprise
    "openai",        # paid OpenAI
]


def _autodetect_provider() -> Optional[str]:
    """Return the first provider whose env-var key is set."""
    for name in AUTODETECT_ORDER:
        preset = PROVIDER_PRESETS[name]
        env_key = preset.get("env_key")
        if env_key and os.environ.get(env_key):
            return name
    # Local fallback if nothing else is configured
    if os.environ.get("AEGIS_LOCAL_BASE_URL"):
        return "ollama"
    return None


def create_llm_client(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    **kwargs,
) -> LLMClient:
    """
    Auto-detect provider from env if not specified.

    Detection order (first env-var found wins):
        ANTHROPIC_API_KEY → Claude
        GROQ_API_KEY      → Groq free tier (recommended budget option)
        OPENROUTER_API_KEY→ OpenRouter free models
        GEMINI_API_KEY    → Google Gemini free tier
        AZURE_OPENAI_API_KEY → Azure
        OPENAI_API_KEY    → OpenAI
        (else) AEGIS_LOCAL_BASE_URL → local Ollama/vLLM
    """
    if not provider:
        provider = _autodetect_provider() or "openai"

    preset = PROVIDER_PRESETS.get(provider)
    if preset is None:
        # Unknown provider — fall back to raw OpenAI transport
        return LLMClient(provider=provider, model=model or "gpt-4o-mini",
                          api_key=api_key, base_url=base_url, **kwargs)

    # Resolve config from preset, with explicit args winning
    transport = preset["transport"]
    final_model = model or preset["default_model"]
    final_base_url = base_url or preset["base_url"]

    # Special-case Ollama: default to localhost if AEGIS_LOCAL_BASE_URL not set
    if provider == "ollama" and not final_base_url:
        final_base_url = os.environ.get("AEGIS_LOCAL_BASE_URL", "http://localhost:11434/v1")

    # Resolve api_key from preset's env var if not given
    if not api_key and preset.get("env_key"):
        api_key = os.environ.get(preset["env_key"])
    if provider == "ollama" and not api_key:
        # Ollama doesn't require a real key but the SDK insists on something
        api_key = os.environ.get("AEGIS_LOCAL_API_KEY", "ollama-no-key-needed")

    return LLMClient(
        provider=transport, model=final_model,
        api_key=api_key, base_url=final_base_url,
        display_provider=provider,
        **kwargs,
    )

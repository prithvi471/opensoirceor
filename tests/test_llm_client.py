"""
Tests for engine/llm_client.py
pm-ai-engine/tests/test_llm_client.py

Covers the three security-critical guarantees:

  1. REDACTION  — sensitive patterns are stripped BEFORE leaving the box.
                  We assert no cleartext PII reaches the dispatcher.
  2. AUDIT LOG  — every call writes a JSONL row containing only HASHES,
                  never raw prompt or response text.
  3. FALLBACK   — when the primary client raises, the local fallback is
                  attempted; on success the audit row reflects fallback_ok.

These run with no API key — all network calls are mocked.

Run:  pytest tests/test_llm_client.py -v
"""

import json
import os
import sys
import tempfile
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from engine.llm_client import (    # noqa: E402
    LLMClient, redact, write_audit, _hash, MNPI_MARKERS,
    create_llm_client, _autodetect_provider, PROVIDER_PRESETS, AUTODETECT_ORDER,
)


# ═══════════════════════════════════════════════════════════════
# Module-level env isolation
#
# `.env` is auto-loaded on `import engine` (see engine/__init__.py).
# That can leak AEGIS_FALLBACK_PROVIDER, AEGIS_LOCAL_BASE_URL, etc.
# into tests that mock only the primary `_dispatch` — leading to
# REAL network calls to whatever fallback is configured.
#
# This autouse fixture strips those, so each test gets a clean slate.
# Tests that need the fallback set use monkeypatch.setenv themselves.
# ═══════════════════════════════════════════════════════════════

@pytest.fixture(autouse=True)
def _strip_aegis_chain_env(monkeypatch):
    for key in ["AEGIS_FALLBACK_PROVIDER", "AEGIS_LOCAL_BASE_URL",
                "AEGIS_LOCAL_MODEL", "AEGIS_LOCAL_API_KEY",
                "AEGIS_REDACT", "AEGIS_AUDIT", "AEGIS_AUDIT_LOG"]:
        monkeypatch.delenv(key, raising=False)
    yield


# ═══════════════════════════════════════════════════════════════
# REDACTION
# ═══════════════════════════════════════════════════════════════

class TestRedaction:
    """The redaction layer must catch the documented patterns."""

    def test_email_redacted(self):
        out, stats = redact("Contact me at user@example.com please")
        assert "user@example.com" not in out
        assert "[REDACTED:EMAIL]" in out
        assert stats.get("EMAIL") == 1

    def test_phone_redacted(self):
        out, stats = redact("Call +1-555-123-4567 today")
        assert "555-123-4567" not in out
        assert stats.get("PHONE", 0) >= 1

    def test_openai_key_redacted(self):
        text = "key is sk-abc123def456ghi789jkl000mno111pqr"
        out, stats = redact(text)
        assert "sk-abc123def456" not in out
        assert stats.get("OPENAI_KEY") == 1

    def test_anthropic_key_redacted(self):
        text = "use sk-ant-api03-abc123def456ghi789jkl000mno111pqr"
        out, stats = redact(text)
        assert "sk-ant-api03" not in out
        assert stats.get("ANTHROPIC_KEY") == 1

    def test_aws_access_key_redacted(self):
        text = "AKIAIOSFODNN7EXAMPLE is the key"
        out, stats = redact(text)
        assert "AKIAIOSFODNN7EXAMPLE" not in out
        assert stats.get("AWS_KEY") == 1

    def test_github_pat_redacted(self):
        text = "token: ghp_abcdef0123456789ABCDEF0123456789abcdef"
        out, stats = redact(text)
        assert "ghp_abcdef" not in out
        assert stats.get("GITHUB_PAT") == 1

    def test_jwt_redacted(self):
        text = "Authorization: eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        out, stats = redact(text)
        assert "eyJhbGciOiJIUzI1NiJ9" not in out
        assert stats.get("JWT") == 1

    def test_indian_pan_redacted(self):
        out, stats = redact("My PAN is ABCDE1234F for KYC")
        assert "ABCDE1234F" not in out
        assert stats.get("PAN") == 1

    def test_aadhaar_redacted(self):
        out, stats = redact("Aadhaar: 1234 5678 9012 verified")
        assert "1234 5678 9012" not in out
        assert stats.get("AADHAAR") == 1

    def test_ssn_redacted(self):
        out, stats = redact("SSN 123-45-6789 confirmed")
        assert "123-45-6789" not in out
        assert stats.get("SSN") == 1

    def test_credit_card_redacted(self):
        out, stats = redact("Card 4111-1111-1111-1111 used")
        assert "4111-1111-1111-1111" not in out
        assert stats.get("CARD", 0) >= 1

    def test_clean_text_unchanged(self):
        clean = "We need a PRD for our notification preferences feature"
        out, stats = redact(clean)
        assert out == clean
        assert stats == {}

    def test_empty_text_returns_empty(self):
        out, stats = redact("")
        assert out == ""
        assert stats == {}

    def test_multiple_patterns_in_one_text(self):
        text = "Email me@example.com or call +1-555-987-6543 with key sk-abcdefghijklmnop1234567890qrstu"
        out, stats = redact(text)
        assert "me@example.com" not in out
        assert "555-987-6543" not in out
        assert "sk-abcdef" not in out
        assert stats.get("EMAIL") == 1
        assert stats.get("PHONE", 0) >= 1
        assert stats.get("OPENAI_KEY") == 1

    def test_mnpi_flagged_not_stripped(self):
        """MNPI markers raise a flag but the text is NOT stripped — caller decides."""
        text = "This document contains MNPI relating to upcoming earnings"
        out, stats = redact(text)
        assert "MNPI" in out                       # not stripped
        assert "upcoming earnings" in out          # not stripped
        assert stats.get("_mnpi_detected") is True

    def test_mnpi_marker_variants(self):
        for variant in [
            "material non-public information",
            "Material NonPublic Info",
            "earnings pre-announcement",
            "inside information",
        ]:
            assert MNPI_MARKERS.search(variant), f"missed: {variant!r}"

    def test_no_false_mnpi_on_innocent_text(self):
        out, stats = redact("Quarterly results announcement timing")
        assert not stats.get("_mnpi_detected")


# ═══════════════════════════════════════════════════════════════
# AUDIT LOG
# ═══════════════════════════════════════════════════════════════

class TestAuditLog:
    """The audit log must contain only hashes — never cleartext."""

    def _setup_client(self, audit_path):
        """Build a client whose dispatcher is mocked to return a fixed string."""
        with patch.dict(os.environ, {"AEGIS_AUDIT_LOG": audit_path}):
            client = LLMClient(provider="openai", model="gpt-4o-mini",
                                api_key="test-key", audit_default=True)
            client._dispatch = MagicMock(return_value="MODEL RESPONSE TEXT")
            return client

    def test_audit_writes_jsonl_row(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        try:
            client = LLMClient(provider="openai", api_key="x", audit_default=True)
            client._dispatch = MagicMock(return_value="some response")
            client.generate("system here", "user prompt", purpose="test_purpose")

            with open(audit) as f:
                lines = f.readlines()
            assert len(lines) == 1
            entry = json.loads(lines[0])
            assert entry["purpose"] == "test_purpose"
            assert entry["outcome"] == "ok"
            assert entry["used_fallback"] is False
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)

    def test_audit_contains_only_hashes_no_cleartext(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        try:
            client = LLMClient(provider="openai", api_key="x", audit_default=True)
            client._dispatch = MagicMock(return_value="SECRET_RESPONSE_TOKEN")
            client.generate(
                system_prompt="SECRET_SYSTEM_PROMPT_BANANA",
                user_prompt="SECRET_USER_PROMPT_KIWI",
            )

            content = open(audit).read()
            # Cleartext markers must NOT appear in the audit log
            assert "SECRET_SYSTEM_PROMPT_BANANA" not in content
            assert "SECRET_USER_PROMPT_KIWI" not in content
            assert "SECRET_RESPONSE_TOKEN" not in content
            # But hash fields must be present
            entry = json.loads(content)
            assert entry["system_hash"]
            assert entry["user_hash"]
            assert entry["response_hash"]
            assert len(entry["system_hash"]) == 16   # 16-char truncated SHA256
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)

    def test_audit_records_redaction_stats_when_redacting(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        try:
            client = LLMClient(provider="openai", api_key="x",
                                audit_default=True, redact_default=True)
            client._dispatch = MagicMock(return_value="ok")
            client.generate(
                system_prompt="reach me at admin@example.com",
                user_prompt="my key is sk-abcdefghijklmnopqrstuv1234567890",
            )

            entry = json.loads(open(audit).read())
            assert entry["redaction"].get("EMAIL") == 1
            assert entry["redaction"].get("OPENAI_KEY") == 1
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)

    def test_audit_can_be_disabled_per_call(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        try:
            client = LLMClient(provider="openai", api_key="x", audit_default=True)
            client._dispatch = MagicMock(return_value="ok")
            client.generate("sys", "usr", audit=False)
            # File should not exist (or be empty)
            assert not os.path.exists(audit) or os.path.getsize(audit) == 0
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)

    def test_audit_records_failure(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        try:
            client = LLMClient(provider="openai", api_key="x", audit_default=True)
            client._dispatch = MagicMock(side_effect=RuntimeError("boom"))
            with pytest.raises(RuntimeError):
                client.generate("sys", "usr", purpose="will_fail")
            entry = json.loads(open(audit).read())
            assert entry["outcome"] == "primary_failed"
            assert "boom" in (entry.get("error") or "")
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)

    def test_hash_is_stable(self):
        a = _hash("hello world")
        b = _hash("hello world")
        c = _hash("hello world!")
        assert a == b
        assert a != c
        assert len(a) == 16

    def test_hash_empty(self):
        assert _hash("") == ""
        assert _hash(None) == ""


# ═══════════════════════════════════════════════════════════════
# FALLBACK
# ═══════════════════════════════════════════════════════════════

class TestFallback:
    """Local-model fallback must trigger when primary fails AND fallback is configured."""

    def test_fallback_triggers_on_primary_failure(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        os.environ["AEGIS_LOCAL_BASE_URL"] = "http://localhost:11434/v1"
        try:
            client = LLMClient(provider="openai", api_key="x", audit_default=True)
            client._dispatch = MagicMock(side_effect=RuntimeError("primary down"))
            client._call_local = MagicMock(return_value="local fallback response")

            result = client.generate("sys", "usr", purpose="fallback_test")

            assert result == "local fallback response"
            client._call_local.assert_called_once()

            entry = json.loads(open(audit).read())
            assert entry["outcome"] == "fallback_local_ok"
            assert entry["used_fallback"] is True
            assert entry["fallback_path"] == "local"
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)
            os.environ.pop("AEGIS_LOCAL_BASE_URL", None)

    def test_no_fallback_when_unconfigured(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        os.environ.pop("AEGIS_LOCAL_BASE_URL", None)
        try:
            client = LLMClient(provider="openai", api_key="x", audit_default=True)
            client._dispatch = MagicMock(side_effect=RuntimeError("primary down"))

            with pytest.raises(RuntimeError, match="primary down"):
                client.generate("sys", "usr")

            entry = json.loads(open(audit).read())
            assert entry["outcome"] == "primary_failed"
            assert entry["used_fallback"] is False
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)

    def test_cloud_fallback_kicks_in_when_primary_fails(self, tmp_path, monkeypatch):
        """Groq → Gemini fallback chain. Primary fails, secondary cloud serves."""
        audit = str(tmp_path / "audit.jsonl")
        monkeypatch.setenv("AEGIS_AUDIT_LOG", audit)
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "gemini")
        monkeypatch.setenv("GEMINI_API_KEY", "AIza-fake")

        client = LLMClient(provider="openai", api_key="x", audit_default=True)
        client._dispatch = MagicMock(side_effect=RuntimeError("groq rate limit"))
        # Mock the fallback client's generate so we don't actually hit Gemini
        client._call_cloud_fallback = MagicMock(return_value="gemini served this")

        result = client.generate("sys", "usr", purpose="cloud_fb_test")

        assert result == "gemini served this"
        client._call_cloud_fallback.assert_called_once()

        entry = json.loads(open(audit).read())
        assert entry["outcome"] == "fallback_cloud_ok"
        assert entry["used_fallback"] is True
        assert entry["fallback_path"] == "cloud"
        assert entry["fallback_provider"] == "gemini"

    def test_cloud_fallback_then_local_then_fail(self, tmp_path, monkeypatch):
        """Full chain: primary fails → cloud fails → local fails → all_failed."""
        audit = str(tmp_path / "audit.jsonl")
        monkeypatch.setenv("AEGIS_AUDIT_LOG", audit)
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "gemini")
        monkeypatch.setenv("GEMINI_API_KEY", "AIza-fake")
        monkeypatch.setenv("AEGIS_LOCAL_BASE_URL", "http://localhost:11434/v1")

        client = LLMClient(provider="openai", api_key="x", audit_default=True)
        client._dispatch = MagicMock(side_effect=RuntimeError("groq down"))
        client._call_cloud_fallback = MagicMock(side_effect=RuntimeError("gemini down"))
        client._call_local = MagicMock(side_effect=RuntimeError("ollama down"))

        with pytest.raises(RuntimeError):
            client.generate("sys", "usr")

        entry = json.loads(open(audit).read())
        assert entry["outcome"] == "all_failed"
        # All three errors should be in the message
        for marker in ["groq down", "gemini down", "ollama down"]:
            assert marker in entry["error"], f"missing {marker!r} in error"

    def test_cloud_fallback_then_local_succeeds(self, tmp_path, monkeypatch):
        """Primary + cloud_fallback both fail, local picks up. Common in air-gapped tests."""
        audit = str(tmp_path / "audit.jsonl")
        monkeypatch.setenv("AEGIS_AUDIT_LOG", audit)
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "gemini")
        monkeypatch.setenv("GEMINI_API_KEY", "AIza-fake")
        monkeypatch.setenv("AEGIS_LOCAL_BASE_URL", "http://localhost:11434/v1")

        client = LLMClient(provider="openai", api_key="x", audit_default=True)
        client._dispatch = MagicMock(side_effect=RuntimeError("primary"))
        client._call_cloud_fallback = MagicMock(side_effect=RuntimeError("cloud_fb"))
        client._call_local = MagicMock(return_value="local saved us")

        result = client.generate("sys", "usr")
        assert result == "local saved us"
        entry = json.loads(open(audit).read())
        assert entry["outcome"] == "fallback_local_ok"
        assert entry["fallback_path"] == "local"

    def test_no_cloud_fallback_attempt_when_unconfigured(self, tmp_path, monkeypatch):
        """If AEGIS_FALLBACK_PROVIDER is unset, _call_cloud_fallback must NOT be invoked."""
        audit = str(tmp_path / "audit.jsonl")
        monkeypatch.setenv("AEGIS_AUDIT_LOG", audit)
        monkeypatch.delenv("AEGIS_FALLBACK_PROVIDER", raising=False)

        client = LLMClient(provider="openai", api_key="x", audit_default=True)
        client._dispatch = MagicMock(side_effect=RuntimeError("down"))
        # Spy on the cloud fallback method
        client._call_cloud_fallback = MagicMock(return_value="should not be called")

        with pytest.raises(RuntimeError):
            client.generate("sys", "usr")
        client._call_cloud_fallback.assert_not_called()

    def test_fallback_failure_records_both_errors(self, tmp_path):
        audit = str(tmp_path / "audit.jsonl")
        os.environ["AEGIS_AUDIT_LOG"] = audit
        os.environ["AEGIS_LOCAL_BASE_URL"] = "http://localhost:11434/v1"
        try:
            client = LLMClient(provider="openai", api_key="x", audit_default=True)
            client._dispatch = MagicMock(side_effect=RuntimeError("cloud down"))
            client._call_local = MagicMock(side_effect=RuntimeError("local also down"))

            with pytest.raises(RuntimeError):
                client.generate("sys", "usr")

            entry = json.loads(open(audit).read())
            assert entry["outcome"] == "all_failed"
            assert "cloud down" in entry["error"]
            assert "local also down" in entry["error"]
        finally:
            os.environ.pop("AEGIS_AUDIT_LOG", None)
            os.environ.pop("AEGIS_LOCAL_BASE_URL", None)


# ═══════════════════════════════════════════════════════════════
# CLIENT INFO / DEFAULTS
# ═══════════════════════════════════════════════════════════════

class TestClientDefaults:
    def test_get_info_reports_state(self):
        client = LLMClient(provider="openai", api_key="x",
                            redact_default=True, audit_default=False)
        info = client.get_info()
        assert info["provider"] == "openai"
        assert info["available"] is True
        assert info["redact_default"] is True
        assert info["audit_default"] is False

    def test_redact_env_default_off(self, monkeypatch):
        monkeypatch.delenv("AEGIS_REDACT", raising=False)
        client = LLMClient(provider="openai", api_key="x")
        assert client.redact_default is False

    def test_redact_env_default_on_when_set(self, monkeypatch):
        monkeypatch.setenv("AEGIS_REDACT", "1")
        client = LLMClient(provider="openai", api_key="x")
        assert client.redact_default is True

    def test_audit_env_default_on(self, monkeypatch):
        monkeypatch.delenv("AEGIS_AUDIT", raising=False)
        client = LLMClient(provider="openai", api_key="x")
        assert client.audit_default is True

    def test_audit_env_can_be_disabled(self, monkeypatch):
        monkeypatch.setenv("AEGIS_AUDIT", "0")
        client = LLMClient(provider="openai", api_key="x")
        assert client.audit_default is False


# ═══════════════════════════════════════════════════════════════
# INTEGRATION: redaction is applied BEFORE dispatch
# ═══════════════════════════════════════════════════════════════

class TestRedactionFlow:
    """The dispatcher must receive REDACTED text — proven by inspecting the call args."""

    def test_dispatcher_receives_redacted_text(self):
        client = LLMClient(provider="openai", api_key="x",
                            redact_default=True, audit_default=False)
        client._dispatch = MagicMock(return_value="ok")

        client.generate(
            system_prompt="my email is leak@example.com",
            user_prompt="card 4111111111111111",
        )

        # Inspect what dispatch was actually called with
        args, kwargs = client._dispatch.call_args
        sys_arg, usr_arg = args[0], args[1]
        assert "leak@example.com" not in sys_arg
        assert "[REDACTED:EMAIL]" in sys_arg
        assert "4111111111111111" not in usr_arg

    def test_dispatcher_receives_cleartext_when_redact_off(self):
        client = LLMClient(provider="openai", api_key="x",
                            redact_default=False, audit_default=False)
        client._dispatch = MagicMock(return_value="ok")

        client.generate(
            system_prompt="my email is leak@example.com",
            user_prompt="hello",
        )

        args, _ = client._dispatch.call_args
        # Without redaction, dispatcher sees the cleartext (this is documented behavior)
        assert "leak@example.com" in args[0]

    def test_per_call_redact_overrides_default(self):
        client = LLMClient(provider="openai", api_key="x",
                            redact_default=False, audit_default=False)
        client._dispatch = MagicMock(return_value="ok")

        client.generate(
            system_prompt="email leak@example.com",
            user_prompt="hi",
            redact=True,
        )
        args, _ = client._dispatch.call_args
        assert "leak@example.com" not in args[0]


# ═══════════════════════════════════════════════════════════════
# PROVIDER AUTO-DETECTION (free-tier alternatives)
# ═══════════════════════════════════════════════════════════════

class TestProviderAutodetect:
    """Auto-detection must walk env vars in the documented priority order."""

    @pytest.fixture(autouse=True)
    def _clear_env(self, monkeypatch):
        for key in ["ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                    "GEMINI_API_KEY", "AZURE_OPENAI_API_KEY", "OPENAI_API_KEY",
                    "AEGIS_LOCAL_BASE_URL"]:
            monkeypatch.delenv(key, raising=False)

    def test_no_env_returns_none(self):
        assert _autodetect_provider() is None

    def test_anthropic_takes_priority(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-y")
        monkeypatch.setenv("GROQ_API_KEY", "gsk-z")
        assert _autodetect_provider() == "anthropic"

    def test_groq_picked_over_openai(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-y")
        monkeypatch.setenv("GROQ_API_KEY", "gsk-z")
        # Groq is preferred over OpenAI (free tier preferred over paid)
        assert _autodetect_provider() == "groq"

    def test_openrouter_picked_over_openai(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-z")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-y")
        assert _autodetect_provider() == "openrouter"

    def test_gemini_picked_over_openai(self, monkeypatch):
        monkeypatch.setenv("GEMINI_API_KEY", "AIza-z")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-y")
        assert _autodetect_provider() == "gemini"

    def test_local_fallback_when_no_keys(self, monkeypatch):
        monkeypatch.setenv("AEGIS_LOCAL_BASE_URL", "http://localhost:11434/v1")
        assert _autodetect_provider() == "ollama"

    def test_known_providers_have_required_keys(self):
        """Every preset must declare these fields so the factory works."""
        for name, preset in PROVIDER_PRESETS.items():
            assert "transport" in preset, f"{name} missing transport"
            assert "default_model" in preset, f"{name} missing default_model"
            assert "is_free_tier" in preset, f"{name} missing is_free_tier"
            assert preset["transport"] in ("openai", "anthropic", "azure"), \
                f"{name} has unknown transport {preset['transport']}"

    def test_autodetect_order_includes_all_providers_with_env_keys(self):
        """Sanity: every provider that has env_key must appear in AUTODETECT_ORDER."""
        for name, preset in PROVIDER_PRESETS.items():
            if preset.get("env_key") and name != "ollama":  # ollama is path-based
                assert name in AUTODETECT_ORDER, f"{name} not in AUTODETECT_ORDER"


class TestFactoryProviders:
    """create_llm_client() must build a working LLMClient for each preset."""

    @pytest.fixture(autouse=True)
    def _clear_env(self, monkeypatch):
        for key in ["ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                    "GEMINI_API_KEY", "AZURE_OPENAI_API_KEY", "OPENAI_API_KEY",
                    "AEGIS_LOCAL_BASE_URL"]:
            monkeypatch.delenv(key, raising=False)

    def test_factory_groq(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
        client = create_llm_client()
        assert client.provider == "openai"  # transport is openai-compat
        assert "groq.com" in (client.base_url or "")
        assert client.model == "llama-3.3-70b-versatile"

    def test_factory_openrouter(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
        client = create_llm_client()
        assert "openrouter.ai" in (client.base_url or "")
        assert ":free" in client.model  # free model picked by default

    def test_factory_gemini(self, monkeypatch):
        monkeypatch.setenv("GEMINI_API_KEY", "AIza-test")
        client = create_llm_client()
        assert "googleapis.com" in (client.base_url or "")
        assert client.model.startswith("gemini")

    def test_factory_ollama_via_local_url(self, monkeypatch):
        monkeypatch.setenv("AEGIS_LOCAL_BASE_URL", "http://localhost:11434/v1")
        client = create_llm_client()
        assert client.base_url == "http://localhost:11434/v1"

    def test_factory_ollama_default_url_when_no_env(self, monkeypatch):
        # Explicit provider=ollama with no AEGIS_LOCAL_BASE_URL should default to localhost
        client = create_llm_client(provider="ollama")
        assert "localhost:11434" in (client.base_url or "")

    def test_factory_explicit_provider_beats_autodetect(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        client = create_llm_client(provider="openai")
        # Explicit openai shouldn't pick up groq's base_url
        assert client.base_url is None or "openai" in client.base_url.lower() or "groq" not in (client.base_url or "")

    def test_factory_explicit_model_beats_preset(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
        client = create_llm_client(model="llama-3.1-8b-instant")
        assert client.model == "llama-3.1-8b-instant"

    def test_factory_no_keys_raises_clearly(self, monkeypatch):
        """With no env vars set, factory falls through to OpenAI which raises a clear error."""
        # OpenAI SDK refuses to construct without a key — this is the right failure mode.
        with pytest.raises(Exception) as exc_info:
            create_llm_client()
        # Should mention api_key in some form
        assert "api_key" in str(exc_info.value).lower() or "openai" in str(exc_info.value).lower()

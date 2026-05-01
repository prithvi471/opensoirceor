"""
Tests for engine/verify.py
pm-ai-engine/tests/test_verify.py

Exercises the config-inspection path (no network). The --live path is not
tested here because it would require a real API key; coverage of the
underlying live_check() function is via the LLMClient mocks.
"""

import json
import os
import sys
import subprocess
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from engine.verify import inspect_config, _format_human    # noqa: E402


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch):
    for key in [
        "ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
        "GEMINI_API_KEY", "AZURE_OPENAI_API_KEY", "OPENAI_API_KEY",
        "AEGIS_LOCAL_BASE_URL", "AEGIS_FALLBACK_PROVIDER",
        "AEGIS_REDACT",
    ]:
        monkeypatch.delenv(key, raising=False)


class TestInspectConfig:
    def test_no_provider_records_error(self):
        cfg = inspect_config()
        assert cfg["primary_provider"] is None
        assert any("No LLM provider configured" in e for e in cfg["errors"])

    def test_groq_alone_is_clean(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        cfg = inspect_config()
        assert cfg["primary_provider"] == "groq"
        assert "groq.com" in (cfg.get("primary_base_url") or "")
        assert cfg["errors"] == []

    def test_groq_plus_gemini_fallback(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        monkeypatch.setenv("GEMINI_API_KEY", "AIza_test")
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "gemini")
        cfg = inspect_config()
        assert cfg["primary_provider"] == "groq"
        assert cfg["fallback_provider"] == "gemini"
        assert cfg["fallback_configured"] is True

    def test_fallback_without_its_env_key_warns(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "gemini")
        # GEMINI_API_KEY deliberately NOT set
        cfg = inspect_config()
        assert cfg["fallback_configured"] is False
        assert any("GEMINI_API_KEY" in w for w in cfg["warnings"])

    def test_unknown_fallback_warns(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "made_up_provider")
        cfg = inspect_config()
        assert any("unknown" in w.lower() for w in cfg["warnings"])

    def test_same_primary_and_fallback_warns(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "groq")
        cfg = inspect_config()
        assert any("no redundancy" in w.lower() for w in cfg["warnings"])

    def test_redaction_off_warns(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        # AEGIS_REDACT not set → off → warn
        cfg = inspect_config()
        assert any("redact" in w.lower() for w in cfg["warnings"])

    def test_redaction_on_no_warning(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        monkeypatch.setenv("AEGIS_REDACT", "1")
        cfg = inspect_config()
        assert not any("redact" in w.lower() for w in cfg["warnings"])

    def test_all_three_providers_set(self, monkeypatch):
        """Groq + Gemini fallback + local — the production-y setup."""
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        monkeypatch.setenv("GEMINI_API_KEY", "AIza_test")
        monkeypatch.setenv("AEGIS_FALLBACK_PROVIDER", "gemini")
        monkeypatch.setenv("AEGIS_LOCAL_BASE_URL", "http://localhost:11434/v1")
        monkeypatch.setenv("AEGIS_REDACT", "1")
        cfg = inspect_config()
        assert cfg["primary_provider"] == "groq"
        assert cfg["fallback_configured"] is True
        assert cfg["local_endpoint"] == "http://localhost:11434/v1"
        assert cfg["redact_enabled"] is True
        assert cfg["errors"] == []
        assert cfg["warnings"] == []     # the "perfect" config


class TestHumanFormat:
    def test_no_provider_shows_not_configured(self, monkeypatch):
        cfg = inspect_config()
        out = _format_human(cfg)
        assert "NOT CONFIGURED" in out

    def test_groq_shows_in_output(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
        cfg = inspect_config()
        out = _format_human(cfg)
        assert "Groq" in out
        assert "FREE" in out

    def test_dotenv_status_shown_in_output(self, monkeypatch):
        """The 'human' output always reports .env load status — loaded or not."""
        cfg = inspect_config()
        out = _format_human(cfg)
        assert ".env file:" in out


class TestCliExitCodes:
    """Run the CLI as a subprocess and check exit codes."""

    def _run(self, env_overrides=None, args=None):
        env = os.environ.copy()
        for k in ["ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                  "GEMINI_API_KEY", "AZURE_OPENAI_API_KEY", "OPENAI_API_KEY",
                  "AEGIS_LOCAL_BASE_URL", "AEGIS_FALLBACK_PROVIDER"]:
            env.pop(k, None)
        if env_overrides:
            env.update(env_overrides)
        # Force UTF-8 on Windows
        env["PYTHONIOENCODING"] = "utf-8"

        cmd = [sys.executable, "-m", "engine.verify"] + (args or [])
        result = subprocess.run(
            cmd, capture_output=True, text=True, env=env,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            timeout=30, encoding="utf-8", errors="replace",
        )
        return result

    def test_exit_1_when_no_provider(self):
        r = self._run()
        assert r.returncode == 1
        assert "NOT CONFIGURED" in r.stdout or "No LLM provider" in r.stdout

    def test_exit_0_when_groq_configured(self):
        r = self._run({"GROQ_API_KEY": "gsk_test"})
        assert r.returncode == 0, f"stdout={r.stdout!r} stderr={r.stderr!r}"

    def test_json_mode(self):
        r = self._run({"GROQ_API_KEY": "gsk_test"}, args=["--json"])
        assert r.returncode == 0
        data = json.loads(r.stdout)
        assert data["config"]["primary_provider"] == "groq"

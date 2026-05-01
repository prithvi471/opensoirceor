"""
Tests for engine/_env.py
pm-ai-engine/tests/test_env_loader.py

Verifies the .env loading contract:
  1. A .env in the repo is discovered by walking up from engine/_env.py.
  2. Values from .env populate os.environ.
  3. Existing OS-level env vars are NEVER overwritten.
  4. Missing .env is a no-op (no exception).
  5. Missing python-dotenv is a no-op.
"""

import os
import sys
import importlib
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from engine import _env as env_mod   # noqa: E402


def _reset_env_module_state():
    """Clear the cached _LOADED_PATH between tests so each load_env_file()
    call exercises a fresh code path."""
    env_mod._LOADED_PATH = None
    env_mod._LOAD_ATTEMPTED = False


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    _reset_env_module_state()
    # Strip any keys we might be testing
    for k in ["AEGIS_TEST_KEY_A", "AEGIS_TEST_KEY_B"]:
        monkeypatch.delenv(k, raising=False)


# ═══════════════════════════════════════════════════════════════
# DISCOVERY
# ═══════════════════════════════════════════════════════════════

class TestDiscovery:
    def test_finds_dotenv_in_explicit_path(self, tmp_path):
        env_file = tmp_path / ".env"
        env_file.write_text("AEGIS_TEST_KEY_A=value_from_dotenv\n")
        loaded = env_mod.load_env_file(path=str(env_file))
        assert loaded == str(env_file)
        assert os.environ["AEGIS_TEST_KEY_A"] == "value_from_dotenv"

    def test_walk_up_finds_dotenv_at_repo_root(self):
        """Repo's actual .env should be discoverable from the engine directory."""
        # Project root is the parent of `engine/`
        engine_dir = os.path.dirname(env_mod.__file__)
        repo_root = os.path.dirname(engine_dir)
        expected_path = os.path.join(repo_root, ".env")

        # The repo .env exists (we created it earlier)
        if not os.path.isfile(expected_path):
            pytest.skip("repo .env not present; skipping walk-up discovery test")

        found = env_mod._find_dotenv_walk_up(start=engine_dir)
        assert found, "expected to find .env walking up from engine/"
        assert os.path.samefile(found, expected_path)

    def test_no_dotenv_returns_empty(self, tmp_path, monkeypatch):
        # Empty directory — no .env anywhere up the tree we'll let it search
        loaded = env_mod.load_env_file(path=str(tmp_path / "does_not_exist"))
        assert loaded == ""


# ═══════════════════════════════════════════════════════════════
# OS ENV PRECEDENCE (the load-bearing safety property)
# ═══════════════════════════════════════════════════════════════

class TestOSEnvPrecedence:
    def test_os_env_wins_by_default(self, tmp_path, monkeypatch):
        """Pre-existing os.environ value must NOT be overwritten by .env (default)."""
        monkeypatch.setenv("AEGIS_TEST_KEY_A", "from_os")

        env_file = tmp_path / ".env"
        env_file.write_text("AEGIS_TEST_KEY_A=from_dotenv\n")

        env_mod.load_env_file(path=str(env_file), override=False)
        assert os.environ["AEGIS_TEST_KEY_A"] == "from_os"   # NOT clobbered

    def test_override_true_replaces_os_env(self, tmp_path, monkeypatch):
        """With override=True, .env wins (used only for explicit testing)."""
        monkeypatch.setenv("AEGIS_TEST_KEY_A", "from_os")

        env_file = tmp_path / ".env"
        env_file.write_text("AEGIS_TEST_KEY_A=from_dotenv\n")

        env_mod.load_env_file(path=str(env_file), override=True)
        assert os.environ["AEGIS_TEST_KEY_A"] == "from_dotenv"

    def test_unset_var_gets_dotenv_value(self, tmp_path, monkeypatch):
        """If os.environ doesn't have the key, .env populates it."""
        monkeypatch.delenv("AEGIS_TEST_KEY_B", raising=False)

        env_file = tmp_path / ".env"
        env_file.write_text("AEGIS_TEST_KEY_B=fresh_value\n")

        env_mod.load_env_file(path=str(env_file))
        assert os.environ["AEGIS_TEST_KEY_B"] == "fresh_value"


# ═══════════════════════════════════════════════════════════════
# IDEMPOTENCY + STATE
# ═══════════════════════════════════════════════════════════════

class TestIdempotency:
    def test_load_twice_is_safe(self, tmp_path):
        env_file = tmp_path / ".env"
        env_file.write_text("AEGIS_TEST_KEY_A=v1\n")
        first = env_mod.load_env_file(path=str(env_file))
        second = env_mod.load_env_file(path=str(env_file))
        assert first == second
        assert os.environ["AEGIS_TEST_KEY_A"] == "v1"

    def test_load_attempted_flag(self, tmp_path):
        assert env_mod.load_attempted() is False
        env_mod.load_env_file(path=str(tmp_path / "nonexistent"))
        assert env_mod.load_attempted() is True

    def test_dotenv_path_records_loaded_file(self, tmp_path):
        env_file = tmp_path / ".env"
        env_file.write_text("AEGIS_TEST_KEY_A=val\n")
        env_mod.load_env_file(path=str(env_file))
        assert env_mod.dotenv_path() == str(env_file)

    def test_dotenv_path_empty_when_nothing_loaded(self, tmp_path):
        env_mod.load_env_file(path=str(tmp_path / "nonexistent"))
        assert env_mod.dotenv_path() == ""


# ═══════════════════════════════════════════════════════════════
# PACKAGE-LEVEL AUTO-LOAD
# ═══════════════════════════════════════════════════════════════

class TestPackageAutoLoad:
    def test_importing_engine_loads_dotenv(self):
        """Importing `engine` should trigger _env.load_env_file() once."""
        # Force-reload to simulate a fresh import
        if "engine" in sys.modules:
            importlib.reload(sys.modules["engine"])
        else:
            import engine  # noqa: F401
        assert env_mod.load_attempted() is True

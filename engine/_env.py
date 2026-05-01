"""
Aegis PM — .env file loader (safe, idempotent, optional)
pm-ai-engine/engine/_env.py

Loads the project's .env into os.environ on package import.

Behavior:
  - Searches for a .env file walking up from this file toward the repo root.
  - If python-dotenv is not installed, becomes a no-op (logs a hint).
  - Existing os.environ values are NEVER overwritten by .env — environment
    set by the OS / CI / docker / shell wins. .env is for local dev defaults.
  - Idempotent: calling load_env_file() twice does no harm.

The loaded path (if any) is exposed via `dotenv_path()` for the verify CLI.
"""

import os
import logging

logger = logging.getLogger(__name__)

_LOADED_PATH = None        # filled in once load_env_file() succeeds
_LOAD_ATTEMPTED = False


def _find_dotenv_walk_up(start: str = None) -> str:
    """
    Walk up from `start` looking for a .env file. Returns the path or "".
    We don't require python-dotenv just to find the file.
    """
    here = os.path.abspath(start or os.path.dirname(__file__))
    # Walk at most 5 levels up — repo roots are never further than that
    for _ in range(6):
        candidate = os.path.join(here, ".env")
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    return ""


def load_env_file(path: str = None, override: bool = False) -> str:
    """
    Load a .env file into os.environ. Returns the path that was loaded
    (empty string if none was found / loaded).

    Args:
        path: Explicit .env path, or None to auto-discover.
        override: If False (default), values already in os.environ win.
                   This is the safe default: prod / CI env always overrides
                   local .env files.
    """
    global _LOADED_PATH, _LOAD_ATTEMPTED
    _LOAD_ATTEMPTED = True

    target = path or _find_dotenv_walk_up()
    if not target:
        return ""

    try:
        from dotenv import load_dotenv
    except ImportError:
        logger.info(
            "python-dotenv not installed; skipping %s. "
            "Run: pip install python-dotenv", target
        )
        return ""

    try:
        loaded = load_dotenv(target, override=override)
    except Exception as e:
        logger.warning("Failed to load %s: %s", target, e)
        return ""

    if loaded:
        _LOADED_PATH = target
        logger.info("Loaded environment from %s", target)
        return target
    return ""


def dotenv_path() -> str:
    """Return the path of the loaded .env file (empty if none was loaded)."""
    return _LOADED_PATH or ""


def load_attempted() -> bool:
    """Whether load_env_file() has been called yet (for diagnostics)."""
    return _LOAD_ATTEMPTED

"""
Aegis PM Engine package.

On import, this module:
  1. Attempts to load a .env file (walking up from this file's directory).
     OS-set env vars are NEVER overwritten — .env is for local dev defaults.
     Safe no-op if python-dotenv isn't installed.

After that, all submodules see the merged env, so callers don't need to
think about ordering.
"""

from engine._env import load_env_file as _load_env_file

# Side-effect: load .env so all downstream `os.environ.get(...)` calls see it.
# We swallow exceptions defensively — this should never break a working install.
try:
    _load_env_file()
except Exception:
    pass

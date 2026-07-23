"""Domain facade: settings (re-exports from server.service).

During Phase 3 migration, implementations still live in server.service to avoid
circular imports. Prefer importing domain capabilities from here in new code.
"""
from __future__ import annotations

from server import service as _service

__all__ = ['_env_llm_api_key', '_normalize_llm_timeout', '_legacy_llm_profile', '_normalize_llm_profiles', 'read_llm_config', 'update_llm_config', 'resolve_llm_config', 'call_llm_json']


def __getattr__(name: str):
    if name in __all__:
        return getattr(_service, name)
    raise AttributeError(name)

"""Domain facade: content_loop (re-exports from server.service).

During Phase 3 migration, implementations still live in server.service to avoid
circular imports. Prefer importing domain capabilities from here in new code.
"""
from __future__ import annotations

from server import service as _service

__all__ = ['ai_score_script', 'ai_revise_script_by_dimensions', 'ai_prediction_draft', 'append_retro', 'cheat_dashboard', 'list_cheat_scripts', 'list_cheat_predictions', 'ai_score_candidate', 'compose_script_from_candidates', 'save_prediction', 'append_candidate']


def __getattr__(name: str):
    if name in __all__:
        return getattr(_service, name)
    raise AttributeError(name)

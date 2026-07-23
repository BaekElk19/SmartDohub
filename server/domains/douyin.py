"""Domain facade: douyin (re-exports from server.service).

During Phase 3 migration, implementations still live in server.service to avoid
circular imports. Prefer importing domain capabilities from here in new code.
"""
from __future__ import annotations

from server import service as _service

__all__ = ['collect_author_metadata', 'download_author_video', 'list_authors', 'check_cookie_status', 'update_douyin_cookie', 'start_transcribe', 'get_post_detail', 'move_douyin_post_to_candidate', 'move_douyin_post_to_script']


def __getattr__(name: str):
    if name in __all__:
        return getattr(_service, name)
    raise AttributeError(name)

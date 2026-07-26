"""Compatibility dispatch while public APIs migrate to collector facades."""
from __future__ import annotations

from typing import Any

from .douyin import DouyinCollector
from .registry import collector_mode, get_collector


def douyin_mode() -> str:
    return collector_mode(channel="douyin")


def _douyin():
    return get_collector("douyin")


async def collect_douyin(raw_input: str, limit: int = 30) -> dict[str, Any]:
    collector = _douyin()
    if isinstance(collector, DouyinCollector):
        return await collector.collect_legacy_payload(raw_input, limit)
    return await collector.backend.collect_author_metadata(raw_input, limit)


async def download_douyin(account_id: str, external_id: str) -> dict[str, Any]:
    collector = _douyin()
    if isinstance(collector, DouyinCollector):
        return await collector.download_video(account_id, external_id)
    return await collector.backend.download_author_video(account_id, external_id)


def update_douyin_cookie(cookie: str, source: str) -> dict[str, Any] | None:
    collector = _douyin()
    if isinstance(collector, DouyinCollector):
        return collector.update_cookie(cookie, source)
    return None


def douyin_cookie_status() -> dict[str, Any] | None:
    collector = _douyin()
    if not isinstance(collector, DouyinCollector):
        return None
    health = collector.health()
    state = collector.public_cookie_state()
    return {
        "ok": health.ok,
        "checked_at": health.checked_at,
        "checks": [{"name": "inline_config", "ok": health.ok}],
        "login_url": "https://www.douyin.com/",
        "config_path": state["config_path"],
        "sync_state": state,
        "webhook_url": "http://127.0.0.1:8765/api/cookie-webhook",
        "message": health.message,
        "mode": "inline",
    }


async def douyin_provider_detail(external_id: str) -> dict[str, Any] | None:
    collector = _douyin()
    if isinstance(collector, DouyinCollector):
        return await collector.provider_detail(external_id)
    return None


async def douyin_provider_comments(external_id: str, count: int = 20) -> dict[str, Any] | None:
    collector = _douyin()
    if isinstance(collector, DouyinCollector):
        return await collector.provider_comments(external_id, count)
    return None

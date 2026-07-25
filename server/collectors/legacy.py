"""Adapters around the pre-inline SmartDohub collection functions."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from .contracts import (
    Account,
    AuthStatus,
    Capability,
    CollectionResult,
    CollectorHealth,
    MetricsResult,
    SourceItem,
    UnsupportedCapabilityError,
)
from .storage import CollectorStorage, default_storage, utc_now


def _value(item: Mapping[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = item.get(key)
        if value is not None and value != "":
            return value
    return default


def _call_sync(awaitable: Any) -> Any:
    if not hasattr(awaitable, "__await__"):
        return awaitable
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)
    raise RuntimeError("Synchronous collector status cannot await inside a running event loop.")


class LegacyCollectorBase:
    channel = ""
    collector_version = "legacy-1"

    def __init__(self, backend: Any | None = None, storage: CollectorStorage | None = None):
        self._backend_override = backend
        self.storage = storage or default_storage()

    @property
    def backend(self) -> Any:
        if self._backend_override is not None:
            return self._backend_override
        return self._load_backend()

    def _load_backend(self) -> Any:
        raise NotImplementedError

    def _unsupported(self, capability: Capability):
        raise UnsupportedCapabilityError(channel=self.channel, capability=capability)


class LegacyDouyinCollector(LegacyCollectorBase):
    channel = "douyin"
    capabilities = frozenset({Capability.HEALTH, Capability.AUTH_STATUS, Capability.COLLECT_ACCOUNT, Capability.FETCH_CONTENT})

    def _load_backend(self) -> Any:
        from server.domains import douyin
        return douyin

    def health(self) -> CollectorHealth:
        raw = _call_sync(self.backend.check_cookie_status())
        checked_at = str(raw.get("checked_at") or utc_now())
        return CollectorHealth(self.channel, bool(raw.get("ok")), "available" if raw.get("ok") else "degraded", checked_at, str(raw.get("message") or ""))

    def auth_status(self) -> AuthStatus:
        raw = _call_sync(self.backend.check_cookie_status())
        checked_at = str(raw.get("checked_at") or utc_now())
        return AuthStatus(self.channel, bool(raw.get("ok")), "authenticated" if raw.get("ok") else "expired", checked_at, str(raw.get("message") or ""))

    async def search_accounts(self, query: str) -> list[Account]:
        self._unsupported(Capability.SEARCH_ACCOUNTS)

    async def collect_account(self, account_id: str, limit: int) -> CollectionResult:
        raw = await self.backend.collect_author_metadata(account_id, limit)
        snapshot = self.storage.save_raw_snapshot(self.channel, "collect_account", raw)
        author = raw.get("author") or {}
        resolved_id = str(_value(author, "sec_user_id", default=account_id))
        account = Account(self.channel, resolved_id, str(_value(author, "nickname", default=resolved_id)), raw_snapshot_path=str(snapshot))
        collected_at = str(_value(raw.get("run_state") or {}, "last_run_at", default=utc_now()))
        items = [self._normalize_post(post, resolved_id, collected_at, snapshot) for post in raw.get("posts") or []]
        return CollectionResult(self.channel, account, items, collected_at, str(snapshot), self.collector_version, {"legacy": raw.get("run_state") or {}})

    def _normalize_post(self, post: Mapping[str, Any], account_id: str, collected_at: str, snapshot: Any) -> SourceItem:
        author = post.get("author") or {}
        stats = post.get("statistics") or {}
        video = post.get("video") or {}
        urls = (video.get("play_addr") or {}).get("url_list") or []
        external_id = str(_value(post, "aweme_id", default=""))
        return SourceItem(
            channel=self.channel,
            external_id=external_id,
            account_id=account_id,
            author=str(_value(author, "nickname", default="")),
            title=str(_value(post, "desc", default="")),
            source_url=f"https://www.douyin.com/video/{external_id}" if external_id else "",
            published_at=post.get("create_time"),
            metrics={
                "likes": stats.get("digg_count"),
                "comments": stats.get("comment_count"),
                "collects": stats.get("collect_count"),
                "shares": stats.get("share_count"),
                "playback_url": urls[0] if urls else "",
            },
            collected_at=collected_at,
            raw_snapshot_path=str(snapshot),
            collector_version=self.collector_version,
        )

    async def fetch_content(self, item: SourceItem) -> SourceItem:
        raw = self.backend.get_post_detail(item.account_id, item.external_id)
        snapshot = self.storage.save_raw_snapshot(self.channel, "fetch_content", raw)
        post = raw.get("post") or raw
        normalized = self._normalize_post(post, item.account_id, utc_now(), snapshot)
        normalized.content_text = str(_value(post, "desc", default=item.content_text))
        return normalized

    async def refresh_metrics(self, account_id: str) -> MetricsResult:
        self._unsupported(Capability.REFRESH_METRICS)


class LegacyWechatCollector(LegacyCollectorBase):
    channel = "wechat"
    capabilities = frozenset(Capability)

    def _load_backend(self) -> Any:
        from server.domains import wechat
        return wechat

    def health(self) -> CollectorHealth:
        raw = _call_sync(self.backend.wechat_status())
        snapshot = self.storage.save_raw_snapshot(self.channel, "health", raw)
        checked_at = str(raw.get("checked_at") or utc_now())
        return CollectorHealth(self.channel, bool(raw.get("ok")), "available" if raw.get("ok") else "degraded", checked_at, str(raw.get("message") or ""), {"raw_snapshot_path": str(snapshot)})

    def auth_status(self) -> AuthStatus:
        raw = _call_sync(self.backend.wechat_status())
        checked_at = str(raw.get("checked_at") or utc_now())
        checks = raw.get("checks") or []
        login = next((item for item in checks if item.get("name") == "login"), {})
        message = str(raw.get("message") or login.get("error") or "")
        requires_verification = "验证" in message or str(login.get("status") or "").lower() in {"verify", "verification_required"}
        authenticated = bool(raw.get("ok"))
        status = "verification_required" if requires_verification else ("authenticated" if authenticated else "expired")
        return AuthStatus(self.channel, authenticated, status, checked_at, message, requires_verification)

    async def search_accounts(self, query: str) -> list[Account]:
        raw = await self.backend.search_wechat_accounts(query)
        snapshot = self.storage.save_raw_snapshot(self.channel, "search_accounts", raw)
        return [
            Account(
                self.channel,
                str(_value(item, "fakeid", default="")),
                str(_value(item, "nickname", default="")),
                alias=str(_value(item, "alias", default="")),
                description=str(_value(item, "signature", default="")),
                avatar_url=str(_value(item, "round_head_img", default="")),
                raw_snapshot_path=str(snapshot),
            )
            for item in raw.get("accounts") or []
        ]

    async def collect_account(self, account_id: str, limit: int) -> CollectionResult:
        raw = await self.backend.collect_wechat_articles({"fakeid": account_id, "limit": limit})
        snapshot = self.storage.save_raw_snapshot(self.channel, "collect_account", raw)
        account_raw = raw.get("account") or {"fakeid": account_id}
        account = Account(
            self.channel,
            str(_value(account_raw, "fakeid", default=account_id)),
            str(_value(account_raw, "nickname", default=account_id)),
            alias=str(_value(account_raw, "alias", default="")),
            raw_snapshot_path=str(snapshot),
        )
        collected_at = str(_value(raw.get("run_state") or {}, "last_run_at", "collected_at", default=utc_now()))
        articles = raw.get("articles") or ([raw["article"]] if isinstance(raw.get("article"), dict) else [])
        items = [self._normalize_article(item, account.external_id, collected_at, snapshot) for item in articles]
        return CollectionResult(self.channel, account, items, collected_at, str(snapshot), self.collector_version, {"legacy": raw.get("run_state") or {}})

    def _normalize_article(self, article: Mapping[str, Any], account_id: str, collected_at: str, snapshot: Any) -> SourceItem:
        return SourceItem(
            channel=self.channel,
            external_id=str(_value(article, "article_id", "aid", default="")),
            account_id=account_id,
            author=str(_value(article, "author", default="")),
            title=str(_value(article, "title", default="")),
            source_url=str(_value(article, "url", "link", default="")),
            published_at=_value(article, "publish_time", "update_time", default=None),
            content_text=str(_value(article, "plain_text", "content_text", default="")),
            content_html=str(_value(article, "content_html", default="")),
            metrics=dict(article.get("metrics") or {}),
            collected_at=collected_at,
            raw_snapshot_path=str(snapshot),
            collector_version=self.collector_version,
        )

    async def fetch_content(self, item: SourceItem) -> SourceItem:
        raw = await self.backend.fetch_wechat_article_content(item.account_id, item.external_id)
        snapshot = self.storage.save_raw_snapshot(self.channel, "fetch_content", raw)
        article = raw.get("article") or raw
        normalized = self._normalize_article(article, item.account_id, utc_now(), snapshot)
        normalized.content_text = str(raw.get("plain_text") or article.get("plain_text") or item.content_text)
        detail = raw.get("detail") or {}
        normalized.content_html = str(detail.get("content_html") or article.get("content_html") or item.content_html)
        return normalized

    async def refresh_metrics(self, account_id: str) -> MetricsResult:
        raw = await self.backend.refresh_wechat_account_metrics(account_id)
        snapshot = self.storage.save_raw_snapshot(self.channel, "refresh_metrics", raw)
        refreshed_at = str(_value(raw.get("run_state") or {}, "metrics_last_run_at", "last_run_at", default=utc_now()))
        articles = raw.get("articles") or []
        items = [self._normalize_article(item, account_id, refreshed_at, snapshot) for item in articles]
        return MetricsResult(self.channel, account_id, items, refreshed_at, str(snapshot), self.collector_version, {"metrics": raw.get("metrics") or {}})

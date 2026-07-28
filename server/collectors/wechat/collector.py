"""Inline WeChat collector facade implementing the shared SmartDohub contract."""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from ..contracts import (
    Account,
    AuthStatus,
    Capability,
    CollectionResult,
    CollectorHealth,
    MetricsResult,
    SourceItem,
)
from ..storage import CollectorStorage, default_storage, utc_now
from .client import WechatClient
from .security import redact_structure


INLINE_WECHAT_VERSION = "inline-2"


def _value(item: Mapping[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = item.get(key)
        if value is not None and value != "":
            return value
    return default


class WechatCollector:
    channel = "wechat"
    collector_version = INLINE_WECHAT_VERSION
    capabilities = frozenset(
        {
            Capability.HEALTH,
            Capability.AUTH_STATUS,
            Capability.SEARCH_ACCOUNTS,
            Capability.COLLECT_ACCOUNT,
            Capability.FETCH_CONTENT,
            Capability.REFRESH_METRICS,
        }
    )

    def __init__(self, client: Any | None = None, storage: CollectorStorage | None = None):
        self.client = client or WechatClient()
        self.storage = storage or default_storage()

    def health(self) -> CollectorHealth:
        raw = self.client.health()
        checked_at = str(raw.get("checked_at") or utc_now())
        return CollectorHealth(
            self.channel,
            bool(raw.get("ok")),
            str(raw.get("status") or "available"),
            checked_at,
            str(raw.get("message") or ""),
            dict(raw.get("details") or {}),
        )

    def auth_status(self) -> AuthStatus:
        raw = self.client.auth_status()
        checked_at = str(raw.get("checked_at") or utc_now())
        status = str(raw.get("status") or ("authenticated" if raw.get("authenticated") else "expired"))
        requires_verification = bool(raw.get("requires_verification")) or status == "verification_required"
        return AuthStatus(
            self.channel,
            bool(raw.get("authenticated")),
            status,
            checked_at,
            str(raw.get("message") or ""),
            requires_verification,
            str(raw.get("expire_time") or "") or None,
        )

    async def search_accounts(self, query: str) -> list[Account]:
        raw = await self.client.search_accounts(query)
        snapshot = self.storage.save_raw_snapshot(self.channel, "search_accounts", raw)
        accounts = raw.get("accounts") or raw.get("list") or ((raw.get("data") or {}).get("list") if isinstance(raw.get("data"), dict) else []) or []
        return [
            Account(
                self.channel,
                str(_value(item, "fakeid", "external_id", default="")),
                str(_value(item, "nickname", "name", default="")),
                alias=str(_value(item, "alias", default="")),
                description=str(_value(item, "signature", "description", default="")),
                avatar_url=str(_value(item, "round_head_img", "avatar_url", default="")),
                raw_snapshot_path=str(snapshot),
            )
            for item in accounts
        ]

    def _normalize_article(
        self,
        article: Mapping[str, Any],
        account_id: str,
        collected_at: str,
        snapshot: Any,
        *,
        access_scope: str = "public",
    ) -> SourceItem:
        url = str(_value(article, "url", "link", "source_url", default=""))
        title = str(_value(article, "title", default=""))
        external_id = str(_value(article, "article_id", "aid", "external_id", default=""))
        if not external_id:
            external_id = hashlib.sha256((url or title).encode("utf-8")).hexdigest()[:16]
        return SourceItem(
            channel=self.channel,
            external_id=external_id,
            account_id=account_id,
            author=str(_value(article, "author", default="")),
            title=title,
            source_url=url,
            published_at=_value(article, "publish_time", "update_time", "published_at", default=None),
            content_text=str(_value(article, "plain_text", "plain_content", "content_text", default="")),
            content_html=str(_value(article, "content_html", "content", default="")),
            metrics=dict(article.get("metrics") or {}),
            collected_at=collected_at,
            raw_snapshot_path=str(snapshot),
            collector_version=self.collector_version,
            access_scope=str(_value(article, "access_scope", default=access_scope)),
            fetch_mode=str(_value(article, "fetch_mode", default="")),
            availability=str(_value(article, "availability", default="available")),
            retryable=bool(article.get("retryable", False)),
            content_type=str(_value(article, "content_type", "item_show_type", default="article")),
            images=[str(value) for value in (article.get("images") or []) if value],
            audios=[dict(value) for value in (article.get("audios") or []) if isinstance(value, Mapping)],
            media=[dict(value) for value in (article.get("media") or []) if isinstance(value, Mapping)],
            biz=str(_value(article, "biz", "__biz", default="")),
            mid=str(_value(article, "mid", default="")),
            idx=str(_value(article, "idx", default="")),
            sn=str(_value(article, "sn", default="")),
            identity=str(_value(article, "identity", default="")),
        )

    async def collect_account(self, account_id: str, limit: int, *, begin: int = 0, keyword: str = "") -> CollectionResult:
        raw = await self.client.collect_account(account_id, limit, begin=begin, keyword=keyword)
        snapshot = self.storage.save_raw_snapshot(self.channel, "collect_account", raw)
        account_raw = raw.get("account") or {"fakeid": account_id}
        account = Account(
            self.channel,
            str(_value(account_raw, "fakeid", "external_id", default=account_id)),
            str(_value(account_raw, "nickname", "name", default=account_id)),
            alias=str(_value(account_raw, "alias", default="")),
            raw_snapshot_path=str(snapshot),
        )
        collected_at = str(_value(raw.get("run_state") or {}, "last_run_at", "collected_at", default=utc_now()))
        articles = raw.get("articles") or ([raw["article"]] if isinstance(raw.get("article"), dict) else [])
        scope_resolver = getattr(self.client, "access_scope_for_account", None)
        access_scope = scope_resolver(account.external_id) if callable(scope_resolver) else "public"
        items = [
            self._normalize_article(item, account.external_id, collected_at, snapshot, access_scope=access_scope)
            for item in articles[:limit]
        ]
        return CollectionResult(
            self.channel,
            account,
            items,
            collected_at,
            str(snapshot),
            self.collector_version,
            {
                "inline": True,
                "total": int(raw.get("total") or len(items)),
                "begin": int(raw.get("begin") or begin),
                "count": len(items),
                "keyword": str(raw.get("keyword") or keyword),
                "next_begin": int(raw.get("next_begin") or (begin + int(raw.get("fetched_publish_count") or len(items)))),
            },
        )

    async def fetch_content(self, item: SourceItem) -> SourceItem:
        raw = await self.client.fetch_content(
            item.source_url,
            access_scope=item.access_scope or "public",
            account_id=item.account_id,
        )
        secret_provider = getattr(self.client, "secret_values", None)
        secrets = secret_provider() if callable(secret_provider) else ()
        snapshot = self.storage.save_raw_snapshot(self.channel, "fetch_content", redact_structure(raw, secrets))
        detail = raw.get("detail") or raw.get("article") or raw
        normalized = self._normalize_article(
            {
                **detail,
                "article_id": item.external_id,
                "url": item.source_url,
                "access_scope": raw.get("access_scope") or item.access_scope,
                "fetch_mode": raw.get("fetch_mode") or item.access_scope,
                "availability": raw.get("availability") or "available",
                "retryable": raw.get("retryable", False),
            },
            item.account_id,
            utc_now(),
            snapshot,
            access_scope=item.access_scope,
        )
        normalized.content_text = str(raw.get("plain_text") or detail.get("plain_text") or detail.get("plain_content") or item.content_text)
        normalized.content_html = str(detail.get("content_html") or detail.get("content") or item.content_html)
        return normalized

    async def refresh_metrics(self, account_id: str) -> MetricsResult:
        raw = await self.client.refresh_metrics(account_id)
        snapshot = self.storage.save_raw_snapshot(self.channel, "refresh_metrics", raw)
        refreshed_at = str(_value(raw.get("run_state") or {}, "metrics_last_run_at", "last_run_at", default=utc_now()))
        articles = raw.get("articles") or []
        items = [self._normalize_article(item, account_id, refreshed_at, snapshot) for item in articles]
        return MetricsResult(self.channel, account_id, items, refreshed_at, str(snapshot), self.collector_version, {"metrics": raw.get("metrics") or {}})

    async def login_request(
        self,
        method: str,
        path: str,
        *,
        cookie_header: str = "",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ):
        return await self.client.login_request(method, path, cookie_header=cookie_header, params=params, json_body=json_body)

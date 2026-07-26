"""SmartDohub facade for the curated in-process Douyin crawler."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from adapters import adapt_author_posts, adapt_comments, adapt_video_detail_web, normalize_post
from server.paths import DATA_ROOT, DOUYIN_COOKIE_CONFIG

from ..contracts import (
    Account,
    AuthStatus,
    Capability,
    CollectionResult,
    CollectorHealth,
    MetricsResult,
    SourceItem,
    UnsupportedCapabilityError,
)
from ..storage import CollectorStorage, default_storage, utc_now


INLINE_DOUYIN_VERSION = "inline-1"


class DouyinCollector:
    channel = "douyin"
    collector_version = INLINE_DOUYIN_VERSION
    capabilities = frozenset({Capability.HEALTH, Capability.AUTH_STATUS, Capability.COLLECT_ACCOUNT, Capability.FETCH_CONTENT})

    def __init__(
        self,
        crawler_factory: Callable[[], Any] | None = None,
        storage: CollectorStorage | None = None,
        data_root: Path | str | None = None,
        legacy_config: Path | str | None = None,
        legacy_cookie_reader: Callable[[Path], str] | None = None,
    ):
        self.storage = storage or default_storage()
        self.data_root = Path(data_root) if data_root is not None else DATA_ROOT
        self.config_path = self.data_root / "collectors" / "douyin" / "config.json"
        self.legacy_config = Path(legacy_config) if legacy_config is not None else DOUYIN_COOKIE_CONFIG
        self._legacy_cookie_reader = legacy_cookie_reader
        self._crawler_factory = crawler_factory or self._default_crawler_factory

    @staticmethod
    def _default_crawler_factory():
        from .upstream.crawlers.douyin.web.web_crawler import DouyinWebCrawler

        return DouyinWebCrawler()

    def _read_config(self) -> dict[str, Any]:
        config = self.storage.read_json(self.config_path, {})
        return config if isinstance(config, dict) else {}

    def _read_legacy_cookie(self) -> str:
        if not self.legacy_config.is_file():
            return ""
        if self._legacy_cookie_reader is not None:
            return str(self._legacy_cookie_reader(self.legacy_config) or "")
        try:
            import yaml

            payload = yaml.safe_load(self.legacy_config.read_text(encoding="utf-8")) or {}
            return str(payload.get("TokenManager", {}).get("douyin", {}).get("headers", {}).get("Cookie") or "")
        except Exception:
            return ""

    def cookie(self) -> str:
        config = self._read_config()
        cookie = str(config.get("cookie") or "")
        if cookie or config.get("migration_checked"):
            return cookie
        cookie = self._read_legacy_cookie()
        self.storage.write_json(
            self.config_path,
            {
                "cookie": cookie,
                "source": "legacy-readonly" if cookie else "empty",
                "migration_checked": True,
                "updated_at": utc_now(),
            },
        )
        return cookie

    def update_cookie(self, cookie: str, source: str = "manual") -> dict[str, Any]:
        cookie = str(cookie or "").strip()
        if len(cookie) < 20 or "=" not in cookie:
            raise ValueError("Cookie 内容过短或格式不正确。")
        self.storage.write_json(
            self.config_path,
            {
                "cookie": cookie,
                "source": source,
                "migration_checked": True,
                "updated_at": utc_now(),
            },
        )
        return self.public_cookie_state(source)

    def public_cookie_state(self, source: str | None = None) -> dict[str, Any]:
        config = self._read_config()
        cookie = str(config.get("cookie") or "")
        return {
            "service": self.channel,
            "ok": bool(cookie),
            "source": source or config.get("source") or "empty",
            "updated_at": config.get("updated_at"),
            "fingerprint": hashlib.sha256(cookie.encode("utf-8")).hexdigest()[:12] if cookie else None,
            "config_path": str(self.config_path),
        }

    def _crawler(self):
        crawler = self._crawler_factory()
        cookie = self.cookie()
        if cookie:
            module = __import__(crawler.__class__.__module__, fromlist=["config"])
            config = getattr(module, "config", None)
            if isinstance(config, dict):
                config["TokenManager"]["douyin"]["headers"]["Cookie"] = cookie
        return crawler

    def health(self) -> CollectorHealth:
        cookie = self.cookie()
        checked_at = utc_now()
        return CollectorHealth(
            self.channel,
            bool(cookie),
            "configured" if cookie else "authentication_required",
            checked_at,
            "Inline Douyin collector is configured." if cookie else "Douyin Cookie is not configured.",
            {"mode": "inline", "config_path": str(self.config_path)},
        )

    def auth_status(self) -> AuthStatus:
        health = self.health()
        return AuthStatus(
            self.channel,
            health.ok,
            "configured" if health.ok else "missing",
            health.checked_at,
            health.message,
        )

    async def search_accounts(self, query: str) -> list[Account]:
        raise UnsupportedCapabilityError(channel=self.channel, capability=Capability.SEARCH_ACCOUNTS)

    def _author_dir(self, account_id: str) -> Path:
        digest = hashlib.sha256(account_id.encode("utf-8")).hexdigest()[:16]
        return self.data_root / "authors" / digest

    def _write_author_state(self, author: dict[str, Any], posts: list[dict[str, Any]], run_state: dict[str, Any]) -> Path:
        author_dir = self._author_dir(str(author["sec_user_id"]))
        state_storage = CollectorStorage(self.data_root)
        state_storage.write_json(author_dir / "author_metadata.json", author)
        state_storage.write_json(author_dir / "posts_index.json", posts)
        state_storage.write_json(author_dir / "run_state.json", run_state)
        return author_dir

    async def collect_legacy_payload(self, raw_input: str, limit: int = 30, page_size: int = 20, max_pages: int = 2) -> dict[str, Any]:
        raw_input = str(raw_input or "").strip()
        if not raw_input:
            raise ValueError("请输入抖音名片分享链接、短链，或用户主页 URL。")
        limit = max(1, min(int(limit or 30), 100))
        page_size = max(1, min(int(page_size or 20), 20))
        max_pages = max(1, min(int(max_pages or 2), 5))
        crawler = self._crawler()
        account_id = await crawler.get_sec_user_id(raw_input)
        posts: list[dict[str, Any]] = []
        raw_pages: list[dict[str, Any]] = []
        cursor = 0
        last_response: dict[str, Any] = {}
        for page in range(max_pages):
            raw = await crawler.fetch_user_post_videos(account_id, cursor, page_size)
            self.storage.save_raw_snapshot(self.channel, "author_posts_page", raw)
            raw_pages.append(raw)
            adapted = adapt_author_posts(raw, {"sec_user_id": account_id, "cursor": cursor, "count": page_size})
            posts.extend(adapted["posts"])
            cursor = int(adapted.get("cursor") or 0)
            last_response = {
                "has_more": adapted.get("has_more"),
                "max_cursor": cursor,
                "page": page + 1,
                "item_count": adapted.get("item_count"),
                "provider": "inline-douyin",
                "latency_ms": None,
            }
            if len(posts) >= limit or not adapted.get("has_more") or not cursor:
                break
        posts = posts[:limit]
        collected_at = utc_now()
        first_author = (raw_pages[0].get("aweme_list") or [{}])[0].get("author") if raw_pages else {}
        author = {
            "sec_user_id": account_id,
            "nickname": (first_author or {}).get("nickname"),
            "input": raw_input,
            "resolved_url": raw_input,
            "updated_at": collected_at,
            "post_count": len(posts),
        }
        run_state = {
            "last_run_at": collected_at,
            "limit": limit,
            "page_size": page_size,
            "max_pages": max_pages,
            "last_response": last_response,
        }
        raw_snapshot = self.storage.save_raw_snapshot(self.channel, "collect_account", {"account_id": account_id, "pages": raw_pages})
        author_dir = self._write_author_state(author, posts, run_state)
        return {
            "author": author,
            "posts": posts,
            "author_dir": str(author_dir),
            "run_state": run_state,
            "raw_snapshot_path": str(raw_snapshot),
        }

    async def collect_account(self, account_id: str, limit: int) -> CollectionResult:
        payload = await self.collect_legacy_payload(account_id, limit)
        author_raw = payload["author"]
        snapshot = str(payload["raw_snapshot_path"])
        account = Account(self.channel, str(author_raw["sec_user_id"]), str(author_raw.get("nickname") or author_raw["sec_user_id"]), raw_snapshot_path=snapshot)
        collected_at = str(payload["run_state"]["last_run_at"])
        items = [self._source_item(post, account.external_id, collected_at, snapshot) for post in payload["posts"]]
        return CollectionResult(self.channel, account, items, collected_at, snapshot, self.collector_version, {"inline": payload["run_state"]})

    def _source_item(self, post: dict[str, Any], account_id: str, collected_at: str, snapshot: str) -> SourceItem:
        stats = post.get("statistics") or {}
        return SourceItem(
            channel=self.channel,
            external_id=str(post.get("aweme_id") or ""),
            account_id=account_id,
            author=str((post.get("author") or {}).get("nickname") or ""),
            title=str(post.get("desc") or ""),
            source_url=str(post.get("url") or ""),
            published_at=post.get("create_time"),
            metrics={
                "likes": stats.get("digg_count"),
                "comments": stats.get("comment_count"),
                "collects": stats.get("collect_count"),
                "shares": stats.get("share_count"),
            },
            collected_at=collected_at,
            raw_snapshot_path=snapshot,
            collector_version=self.collector_version,
        )

    async def fetch_content(self, item: SourceItem) -> SourceItem:
        raw = await self._crawler().fetch_one_video(item.external_id)
        snapshot = self.storage.save_raw_snapshot(self.channel, "fetch_content", raw)
        adapted = adapt_video_detail_web(raw, {"aweme_id": item.external_id})
        post = adapted.get("post") or {}
        normalized = self._source_item(post, item.account_id, utc_now(), str(snapshot))
        normalized.content_text = str(post.get("desc") or item.content_text)
        return normalized

    async def refresh_metrics(self, account_id: str) -> MetricsResult:
        raise UnsupportedCapabilityError(channel=self.channel, capability=Capability.REFRESH_METRICS)

    def local_posts(self, account_id: str) -> tuple[Path, list[dict[str, Any]]]:
        author_dir = self._author_dir(account_id)
        posts = CollectorStorage(self.data_root).read_json(author_dir / "posts_index.json", [])
        if not isinstance(posts, list):
            posts = []
        return author_dir, posts

    async def download_video(self, account_id: str, external_id: str) -> dict[str, Any]:
        import httpx

        author_dir, posts = self.local_posts(account_id)
        post = next((row for row in posts if str(row.get("aweme_id")) == external_id), None)
        if post is None:
            raise ValueError("这个视频不在当前博主的本地列表中。")
        raw = await self._crawler().fetch_one_video(external_id)
        self.storage.save_raw_snapshot(self.channel, "download_parse", raw)
        detail = raw.get("aweme_detail") or {}
        urls = ((detail.get("video") or {}).get("play_addr") or {}).get("url_list") or []
        if not urls:
            raise ValueError("未拿到可下载播放地址。")
        target = author_dir / "videos" / external_id / "source_01.mp4"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            size = target.stat().st_size
        else:
            headers = (await self._crawler().get_douyin_headers()).get("headers") or {}
            temp = target.with_suffix(".mp4.part")
            size = 0
            async with httpx.AsyncClient(timeout=None, follow_redirects=True) as client:
                async with client.stream("GET", urls[0], headers=headers) as response:
                    response.raise_for_status()
                    with temp.open("wb") as handle:
                        async for chunk in response.aiter_bytes():
                            if chunk:
                                handle.write(chunk)
                                size += len(chunk)
            temp.replace(target)
        post["downloaded"] = True
        post["download_path"] = str(target.relative_to(author_dir))
        post["downloaded_at"] = utc_now()
        CollectorStorage(self.data_root).write_json(author_dir / "posts_index.json", posts)
        return {"aweme_id": external_id, "media_file": str(target), "bytes_written": size}

    async def provider_detail(self, external_id: str) -> dict[str, Any]:
        raw = await self._crawler().fetch_one_video(external_id)
        self.storage.save_raw_snapshot(self.channel, "video_detail", raw)
        result = adapt_video_detail_web(raw, {"aweme_id": external_id})
        result.update({"_provider": "inline-douyin", "_latency_ms": None})
        return result

    async def provider_comments(self, external_id: str, count: int = 20) -> dict[str, Any]:
        raw = await self._crawler().fetch_post_comments(external_id, 0, count)
        self.storage.save_raw_snapshot(self.channel, "comments", raw)
        result = adapt_comments(raw, {"aweme_id": external_id, "cursor": 0, "count": count})
        result.update({"_provider": "inline-douyin", "_latency_ms": None})
        return result

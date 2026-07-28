from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any


FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "collectors"


def load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURE_ROOT / name).read_text(encoding="utf-8"))


def run_offline(awaitable):
    """Run a fixture coroutine that must complete without event-loop I/O."""
    try:
        awaitable.send(None)
    except StopIteration as completed:
        return completed.value
    finally:
        awaitable.close()
    raise AssertionError("fixture coroutine attempted to suspend for I/O")


class DouyinFixtureBackend:
    def __init__(self):
        self.payload = load_fixture("douyin_collect_response.json")

    def check_cookie_status(self):
        return {
            "ok": True,
            "checked_at": "2026-01-02T03:04:05+00:00",
            "message": "fixture authenticated",
        }

    async def collect_author_metadata(self, account_id: str, limit: int):
        payload = copy.deepcopy(self.payload)
        payload["author"]["input"] = account_id
        payload["posts"] = payload["posts"][:limit]
        return payload

    def get_post_detail(self, account_id: str, external_id: str):
        post = copy.deepcopy(self.payload["posts"][0])
        post["aweme_id"] = external_id
        return {"author": self.payload["author"], "post": post}


class DouyinFixtureCrawler:
    def __init__(self):
        self.payload = load_fixture("douyin_collect_response.json")

    async def get_sec_user_id(self, raw_input: str):
        return self.payload["author"]["sec_user_id"]

    async def fetch_user_post_videos(self, account_id: str, cursor: int, count: int):
        return {
            "aweme_list": copy.deepcopy(self.payload["posts"][:count]),
            "has_more": False,
            "max_cursor": 0,
        }

    async def fetch_one_video(self, external_id: str):
        post = copy.deepcopy(self.payload["posts"][0])
        post["aweme_id"] = external_id
        return {"aweme_detail": post}

    async def fetch_post_comments(self, external_id: str, cursor: int, count: int):
        return {"comments": [], "cursor": 0, "has_more": False}

    async def get_douyin_headers(self):
        return {"headers": {}}


class WechatFixtureBackend:
    def __init__(self, login_state: str = "success"):
        self.search_payload = load_fixture("wechat_search_response.json")
        self.article_payload = load_fixture("wechat_article_response.json")
        self.login_state = login_state

    def wechat_status(self):
        if self.login_state == "error":
            raise RuntimeError("fixture transport error")
        messages = {
            "success": "fixture authenticated",
            "expired": "fixture login expired",
            "verify": "需要验证后继续",
        }
        ok = self.login_state == "success"
        return {
            "ok": ok,
            "checked_at": "2026-01-02T03:04:05+00:00",
            "message": messages[self.login_state],
            "checks": [{"name": "login", "ok": ok, "status": self.login_state}],
        }

    async def search_wechat_accounts(self, query: str):
        payload = copy.deepcopy(self.search_payload)
        payload["query"] = query
        return payload

    async def collect_wechat_articles(self, body: dict[str, Any]):
        payload = copy.deepcopy(self.article_payload)
        return {
            "account": payload["account"],
            "articles": [payload["article"]][: int(body.get("limit") or 30)],
            "run_state": {"last_run_at": "2026-01-02T03:04:05+00:00"},
        }

    async def fetch_wechat_article_content(self, account_id: str, article_id: str):
        payload = copy.deepcopy(self.article_payload)
        payload["article"]["article_id"] = article_id
        return payload

    async def refresh_wechat_account_metrics(self, account_id: str):
        payload = copy.deepcopy(self.article_payload)
        article = payload["article"]
        article["metrics"] = {"views": 42, "likes": 7, "shares": 3}
        return {
            "account": payload["account"],
            "articles": [article],
            "metrics": {article["article_id"]: article["metrics"]},
            "run_state": {"metrics_last_run_at": "2026-01-02T03:04:05+00:00"},
        }


class WechatFixtureClient:
    """Framework-neutral fixture for the inline WeChat collector."""

    def __init__(self, state: str = "success"):
        self.search_payload = load_fixture("wechat_search_response.json")
        self.article_payload = load_fixture("wechat_article_response.json")
        self.state = state

    def health(self):
        return {
            "ok": self.state != "engine_error",
            "status": "available" if self.state != "engine_error" else "degraded",
            "checked_at": "2026-01-02T03:04:05+00:00",
            "message": "fixture inline core",
        }

    def auth_status(self):
        if self.state == "transport_error":
            raise RuntimeError("fixture transport error")
        authenticated = self.state == "success"
        status = {
            "success": "authenticated",
            "expired": "expired",
            "verify": "verification_required",
            "platform_error": "authenticated",
            "network_error": "authenticated",
        }.get(self.state, "not_configured")
        return {
            "authenticated": authenticated or self.state in {"platform_error", "network_error"},
            "status": status,
            "requires_verification": status == "verification_required",
            "checked_at": "2026-01-02T03:04:05+00:00",
            "message": "需要验证后继续" if status == "verification_required" else f"fixture {status}",
        }

    def _raise_collection_error(self):
        if self.state == "network_error":
            raise RuntimeError("fixture network error")
        if self.state == "platform_error":
            raise RuntimeError("fixture platform error ret=200002")

    async def search_accounts(self, query: str):
        self._raise_collection_error()
        payload = copy.deepcopy(self.search_payload)
        payload["query"] = query
        return payload

    async def collect_account(self, account_id: str, limit: int, *, begin: int = 0, keyword: str = ""):
        self._raise_collection_error()
        payload = copy.deepcopy(self.article_payload)
        payload["account"]["fakeid"] = account_id
        return {
            "account": payload["account"],
            "articles": [payload["article"]][:limit],
            "total": 1,
            "begin": begin,
            "count": 1,
            "keyword": keyword,
            "run_state": {"last_run_at": "2026-01-02T03:04:05+00:00"},
        }

    async def fetch_content(self, source_url: str, *, access_scope: str = "public", account_id: str = ""):
        self._raise_collection_error()
        payload = copy.deepcopy(self.article_payload)
        payload["article"]["url"] = source_url
        payload["access_scope"] = access_scope
        payload["fetch_mode"] = access_scope
        payload["availability"] = "available"
        payload["retryable"] = False
        return payload

    async def refresh_metrics(self, account_id: str):
        self._raise_collection_error()
        payload = copy.deepcopy(self.article_payload)
        article = payload["article"]
        article["metrics"] = {"views": 42, "likes": 7, "shares": 3}
        return {
            "account": {**payload["account"], "fakeid": account_id},
            "articles": [article],
            "metrics": {article["article_id"]: article["metrics"]},
            "run_state": {"metrics_last_run_at": "2026-01-02T03:04:05+00:00"},
        }

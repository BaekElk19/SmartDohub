"""Compatibility dispatch while public APIs migrate to collector facades."""
from __future__ import annotations

import hashlib
import os
from typing import Any

from .contracts import SourceItem
from .douyin import DouyinCollector
from .registry import collector_mode, get_collector
from .wechat import WechatCollector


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


def wechat_mode() -> str:
    return collector_mode(channel="wechat")


def _wechat():
    return get_collector("wechat")


def wechat_engine_status(message: str | None = None) -> dict[str, Any]:
    collector = _wechat()
    if not isinstance(collector, WechatCollector):
        raise RuntimeError("Inline WeChat engine status requested in legacy mode.")
    health = collector.health()
    return {
        "installed": True,
        "running": health.ok,
        "managed": False,
        "status": "running" if health.ok else "error",
        "message": message or "公众号内联采集器随 SmartDohub 主进程运行。",
        "mode": "inline",
        "pid": os.getpid(),
        "port": None,
        "base_url": None,
        "log_path": "",
        "log_tail": "",
        "health_ok": health.ok,
        "health_error": "" if health.ok else health.message,
    }


def start_wechat_engine() -> dict[str, Any]:
    return wechat_engine_status("公众号内联采集器已可用；未创建新进程或端口。")


def stop_wechat_engine() -> dict[str, Any]:
    return wechat_engine_status("公众号内联采集器属于主进程，停止操作无需创建或终止子进程。")


def wechat_engine_logs() -> dict[str, Any]:
    return {"log_path": "", "tail": "内联采集器不维护独立 sidecar 日志。", "mode": "inline"}


async def wechat_status() -> dict[str, Any]:
    collector = _wechat()
    if not isinstance(collector, WechatCollector):
        raise RuntimeError("Inline WeChat status requested in legacy mode.")
    health = collector.health()
    auth = collector.auth_status()
    engine = wechat_engine_status()
    return {
        "ok": health.ok and auth.authenticated,
        "managed": False,
        "mode": "inline",
        "checked_at": health.checked_at,
        "checks": [
            {"name": "engine", "ok": health.ok, "status": health.status},
            {"name": "login", "ok": auth.authenticated, "status": auth.status, "requires_verification": auth.requires_verification},
        ],
        "engine": engine,
        "admin_status": {
            "authenticated": auth.authenticated,
            "loggedIn": auth.authenticated,
            "isExpired": auth.status == "expired",
            "status": auth.status,
        },
        "message": "公众号内联采集器可用，登录状态正常。" if auth.authenticated else "公众号内联采集器可用，请扫码登录微信公众平台。",
    }


async def wechat_api_call(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> Any:
    collector = _wechat()
    if not isinstance(collector, WechatCollector):
        raise RuntimeError("Inline WeChat API dispatch requested in legacy mode.")
    params = params or {}
    json_body = json_body or {}
    if path == "/api/health":
        health = collector.health()
        return {"ok": health.ok, "status": health.status, "message": health.message, "mode": "inline"}
    if path == "/api/admin/status":
        auth = collector.auth_status()
        return {
            "data": {
                "authenticated": auth.authenticated,
                "loggedIn": auth.authenticated,
                "isExpired": auth.status == "expired",
                "status": auth.status,
            }
        }
    if path == "/api/public/searchbiz":
        accounts = await collector.search_accounts(str(params.get("query") or ""))
        return {
            "accounts": [
                {
                    "fakeid": item.external_id,
                    "nickname": item.name,
                    "alias": item.alias,
                    "signature": item.description,
                    "round_head_img": item.avatar_url,
                }
                for item in accounts
            ]
        }
    if path == "/api/public/articles":
        account_id = str(params.get("fakeid") or "")
        result = await collector.collect_account(account_id, int(params.get("count") or 20))
        return {
            "account": {"fakeid": result.account.external_id, "nickname": result.account.name, "alias": result.account.alias},
            "articles": [
                {
                    "article_id": item.external_id,
                    "aid": item.external_id,
                    "title": item.title,
                    "link": item.source_url,
                    "url": item.source_url,
                    "author": item.author,
                    "update_time": item.published_at,
                    "publish_time": item.published_at,
                    "metrics": item.metrics,
                }
                for item in result.items
            ],
            "raw_snapshot_path": result.raw_snapshot_path,
        }
    if path == "/api/article":
        source_url = str(json_body.get("url") or "")
        external_id = hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]
        item = SourceItem(channel="wechat", external_id=external_id, account_id="fixture-account-8c919904d20c", source_url=source_url)
        fetched = await collector.fetch_content(item)
        return {
            "data": {
                "title": fetched.title,
                "author": fetched.author,
                "publish_time": fetched.published_at,
                "content": fetched.content_html,
                "content_html": fetched.content_html,
                "plain_content": fetched.content_text,
                "plain_text": fetched.content_text,
            },
            "raw_snapshot_path": fetched.raw_snapshot_path,
        }
    raise ValueError(f"Unsupported inline WeChat compatibility path: {method.upper()} {path}")


async def wechat_login_request(
    method: str,
    path: str,
    *,
    cookie_header: str = "",
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
):
    collector = _wechat()
    if not isinstance(collector, WechatCollector):
        raise RuntimeError("Inline WeChat login requested in legacy mode.")
    return await collector.login_request(method, path, cookie_header=cookie_header, params=params, json_body=json_body)

"""Compatibility dispatch while public APIs migrate to collector facades."""
from __future__ import annotations

import hashlib
import os
from typing import Any

from .contracts import Capability, SourceItem
from .douyin import DouyinCollector
from .registry import get_collector
from .wechat import WechatCollector
from .wechat.upstream.core.client import WechatVerificationRequired


def _douyin():
    return get_collector("douyin")


async def collect_douyin(raw_input: str, limit: int = 30) -> dict[str, Any]:
    collector = _douyin()
    return await collector.collect_legacy_payload(raw_input, limit)


async def download_douyin(account_id: str, external_id: str) -> dict[str, Any]:
    collector = _douyin()
    return await collector.download_video(account_id, external_id)


def update_douyin_cookie(cookie: str, source: str) -> dict[str, Any]:
    collector = _douyin()
    return collector.update_cookie(cookie, source)


def douyin_cookie_status() -> dict[str, Any]:
    collector = _douyin()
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
    return await collector.provider_detail(external_id)


async def douyin_provider_comments(external_id: str, count: int = 20) -> dict[str, Any] | None:
    collector = _douyin()
    return await collector.provider_comments(external_id, count)


def _wechat():
    return get_collector("wechat")


def wechat_engine_status(message: str | None = None) -> dict[str, Any]:
    collector = _wechat()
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
        "details": health.details,
    }


def start_wechat_engine() -> dict[str, Any]:
    return wechat_engine_status("公众号内联采集器已可用；未创建新进程或端口。")


def stop_wechat_engine() -> dict[str, Any]:
    return wechat_engine_status("公众号内联采集器属于主进程，停止操作无需创建或终止子进程。")


def wechat_engine_logs() -> dict[str, Any]:
    from .wechat.runtime_state import wechat_runtime_state

    entries = wechat_runtime_state.logs()
    return {"log_path": "", "tail": entries[-50:], "count": len(entries), "mode": "inline", "redacted": True}


async def wechat_status() -> dict[str, Any]:
    collector = _wechat()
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
        begin = max(0, int(params.get("begin") or 0))
        keyword = str(params.get("keyword") or "")
        result = await collector.collect_account(account_id, int(params.get("count") or 20), begin=begin, keyword=keyword)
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
                    "availability": item.availability,
                }
                for item in result.items
            ],
            "total": int(result.metadata.get("total") or len(result.items)),
            "begin": int(result.metadata.get("begin") or begin),
            "count": len(result.items),
            "keyword": str(result.metadata.get("keyword") or keyword),
            "next_begin": int(result.metadata.get("next_begin") or (begin + len(result.items))),
            "raw_snapshot_path": result.raw_snapshot_path,
        }
    if path == "/api/article":
        source_url = str(json_body.get("url") or "")
        account_id = str(json_body.get("account_id") or "fixture-account-8c919904d20c")
        requested_scope = str(json_body.get("access_scope") or "")
        if requested_scope:
            access_scope = requested_scope
        else:
            scope_resolver = getattr(collector.client, "access_scope_for_account", None)
            access_scope = scope_resolver(account_id) if callable(scope_resolver) else "public"
        external_id = hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]
        item = SourceItem(
            channel="wechat",
            external_id=external_id,
            account_id=account_id,
            source_url=source_url,
            access_scope=access_scope,
        )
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
                "access_scope": fetched.access_scope,
                "fetch_mode": fetched.fetch_mode,
                "availability": fetched.availability,
                "retryable": fetched.retryable,
                "content_type": fetched.content_type,
                "images": fetched.images,
                "audios": fetched.audios,
                "media": fetched.media,
                "biz": fetched.biz,
                "mid": fetched.mid,
                "idx": fetched.idx,
                "sn": fetched.sn,
                "identity": fetched.identity,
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
    return await collector.login_request(method, path, cookie_header=cookie_header, params=params, json_body=json_body)


def wechat_credentials() -> dict[str, Any]:
    collector = _wechat()
    auth = collector.auth_status()
    if auth.requires_verification:
        raise WechatVerificationRequired(
            "WeChat requests are paused until account verification is completed.",
            capability=Capability.AUTH_STATUS,
        )
    credentials = collector.client.credentials.load()
    if not credentials.configured or credentials.expired:
        raise ValueError("公众号后台未登录，请先扫码登录。")
    return {
        "token": credentials.token,
        "cookie": credentials.cookie,
        "fakeid": credentials.fakeid,
        "nickname": credentials.nickname,
    }

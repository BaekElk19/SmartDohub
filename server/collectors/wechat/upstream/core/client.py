#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (C) 2026 tmwgsicp
# Licensed under the GNU Affero General Public License v3.0
# See LICENSE file in the project root for full license text.
# SPDX-License-Identifier: AGPL-3.0-only
"""Framework-neutral extraction of upstream search, article-list and fetch algorithms."""
from __future__ import annotations

import json
import time
from typing import Any, Callable

import httpx

from ..utils.article_fetcher import fetch_article_content
from ..utils.auth_manager import CredentialRecord
from ..utils.helpers import extract_article_info, is_need_verification


MP_BASE_URL = "https://mp.weixin.qq.com"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"


class WechatCoreError(RuntimeError):
    code = "WECHAT_CORE_ERROR"


class WechatAuthExpired(WechatCoreError):
    code = "WECHAT_AUTH_EXPIRED"


class WechatVerificationRequired(WechatCoreError):
    code = "WECHAT_VERIFICATION_REQUIRED"


class WechatPlatformError(WechatCoreError):
    code = "WECHAT_PLATFORM_ERROR"


def _is_login_expired(ret: Any, message: str) -> bool:
    normalized = str(message or "").lower()
    return ret in (200003, 200040) or "invalid session" in normalized or "csrf" in normalized or "login" in normalized


def _validate_base_response(payload: dict[str, Any]) -> None:
    base = payload.get("base_resp") or {}
    ret = base.get("ret", 0)
    message = str(base.get("err_msg") or "")
    if ret in (0, None):
        return
    if _is_login_expired(ret, message):
        raise WechatAuthExpired("WeChat login expired; scan again before retrying.")
    if "verify" in message.lower() or "验证" in message:
        raise WechatVerificationRequired("WeChat requires account verification.")
    raise WechatPlatformError(f"WeChat platform error ret={ret}: {message or 'unknown error'}")


def parse_publish_page(payload: dict[str, Any]) -> list[dict[str, Any]]:
    _validate_base_response(payload)
    publish_page = payload.get("publish_page") or {}
    if isinstance(publish_page, str):
        try:
            publish_page = json.loads(publish_page)
        except (TypeError, ValueError) as exc:
            raise WechatPlatformError("WeChat publish_page is not valid JSON.") from exc
    if not isinstance(publish_page, dict):
        raise WechatPlatformError("WeChat publish_page has an invalid shape.")
    articles: list[dict[str, Any]] = []
    for item in publish_page.get("publish_list") or []:
        publish_info = item.get("publish_info") or {}
        if isinstance(publish_info, str):
            try:
                publish_info = json.loads(publish_info)
            except (TypeError, ValueError):
                continue
        if not isinstance(publish_info, dict):
            continue
        for article in publish_info.get("appmsgex") or []:
            articles.append(
                {
                    "aid": str(article.get("aid") or ""),
                    "title": str(article.get("title") or ""),
                    "link": str(article.get("link") or ""),
                    "update_time": article.get("update_time") or 0,
                    "create_time": article.get("create_time") or 0,
                    "digest": str(article.get("digest") or ""),
                    "cover": str(article.get("cover") or ""),
                    "author": str(article.get("author") or ""),
                }
            )
    return articles


class WechatCoreClient:
    """Direct async client for the upstream endpoints; no FastAPI or sidecar dependency."""

    def __init__(
        self,
        credentials: CredentialRecord,
        client_factory: Callable[..., Any] = httpx.AsyncClient,
    ):
        self.credentials = credentials
        self.client_factory = client_factory

    def _require_credentials(self) -> None:
        if not self.credentials.configured or self.credentials.is_expired():
            raise WechatAuthExpired("WeChat credentials are missing or expired.")

    @property
    def headers(self) -> dict[str, str]:
        self._require_credentials()
        return {
            "Cookie": self.credentials.cookie,
            "Referer": f"{MP_BASE_URL}/",
            "User-Agent": USER_AGENT,
        }

    async def search_accounts(self, query: str) -> dict[str, Any]:
        self._require_credentials()
        async with self.client_factory(timeout=10.0) as client:
            response = await client.get(
                f"{MP_BASE_URL}/cgi-bin/searchbiz",
                params={
                    "action": "search_biz",
                    "token": self.credentials.token,
                    "lang": "zh_CN",
                    "f": "json",
                    "ajax": 1,
                    "random": time.time(),
                    "query": query,
                    "begin": 0,
                    "count": 5,
                },
                headers=self.headers,
            )
            response.raise_for_status()
            payload = response.json()
        _validate_base_response(payload)
        return {"query": query, "accounts": payload.get("list") or [], "raw": payload}

    async def list_articles(self, fakeid: str, limit: int) -> dict[str, Any]:
        self._require_credentials()
        async with self.client_factory(timeout=30.0) as client:
            response = await client.get(
                f"{MP_BASE_URL}/cgi-bin/appmsgpublish",
                params={
                    "sub": "list",
                    "search_field": "null",
                    "begin": 0,
                    "count": max(1, min(int(limit), 100)),
                    "query": "",
                    "fakeid": fakeid,
                    "type": "101_1",
                    "free_publish_type": 1,
                    "sub_action": "list_ex",
                    "token": self.credentials.token,
                    "lang": "zh_CN",
                    "f": "json",
                    "ajax": 1,
                },
                headers=self.headers,
            )
            response.raise_for_status()
            payload = response.json()
        return {"account": {"fakeid": fakeid}, "articles": parse_publish_page(payload), "raw": payload}

    async def fetch_article(self, article_url: str) -> dict[str, Any]:
        self._require_credentials()
        html = await fetch_article_content(
            article_url,
            wechat_token=self.credentials.token,
            wechat_cookie=self.credentials.cookie,
        )
        if not html:
            raise WechatCoreError("WeChat article request returned no content.")
        if is_need_verification(html):
            raise WechatVerificationRequired("WeChat requires verification before fetching this article.")
        detail = extract_article_info(html)
        return {"detail": detail, "plain_text": detail.get("plain_content") or "", "raw_html": html}

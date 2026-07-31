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
from urllib.parse import parse_qs, urlparse

import httpx

from ..utils.article_fetcher import fetch_article_content
from ..utils.auth_manager import CredentialRecord
from ....contracts import Capability, CollectorError
from ..utils.helpers import extract_article_info, get_unavailable_reason, has_article_content, is_need_verification
from ...runtime_state import credential_key, wechat_request_policy, wechat_runtime_state


MP_BASE_URL = "https://mp.weixin.qq.com"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"


class WechatCoreError(CollectorError):
    code = "WECHAT_CORE_ERROR"
    status = 502
    availability = "parse_failed"
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        capability: Capability | str = Capability.FETCH_CONTENT,
        retry_after: int | None = None,
    ):
        detail: dict[str, Any] = {
            "availability": self.availability,
            "retryable": self.retryable,
        }
        if retry_after is not None:
            detail["retry_after"] = retry_after
        super().__init__(message, channel="wechat", capability=capability, detail=detail)
        self.retry_after = retry_after


class WechatAuthExpired(WechatCoreError):
    code = "WECHAT_AUTH_REQUIRED"
    status = 401
    availability = "auth_required"


class WechatVerificationRequired(WechatCoreError):
    code = "WECHAT_VERIFICATION_REQUIRED"
    status = 409
    availability = "verification_required"


class WechatPlatformError(WechatCoreError):
    code = "WECHAT_UPSTREAM_ERROR"


class WechatPrivacyRestricted(WechatCoreError):
    code = "WECHAT_PRIVACY_RESTRICTED"
    status = 422
    availability = "privacy_restricted"


class WechatPermanentUnavailable(WechatCoreError):
    code = "WECHAT_PERMANENT_UNAVAILABLE"
    status = 410
    availability = "deleted"


class WechatInvalidAccount(WechatCoreError):
    code = "WECHAT_INVALID_ACCOUNT"
    status = 422
    availability = "invalid_account"


class WechatRateLimited(WechatCoreError):
    code = "WECHAT_RATE_LIMITED"
    status = 429
    availability = "network_failed"
    retryable = True


class WechatUpstreamTimeout(WechatCoreError):
    code = "WECHAT_UPSTREAM_TIMEOUT"
    status = 504
    availability = "network_failed"
    retryable = True


class WechatNetworkUnavailable(WechatCoreError):
    code = "WECHAT_NETWORK_UNAVAILABLE"
    status = 503
    availability = "network_failed"
    retryable = True


class WechatParseFailed(WechatCoreError):
    code = "WECHAT_PARSE_FAILED"
    status = 422
    availability = "parse_failed"


def _is_login_expired(ret: Any, message: str) -> bool:
    normalized = str(message or "").lower()
    return ret in (200003, 200040) or "invalid session" in normalized or "csrf" in normalized or "login" in normalized


def _validate_base_response(payload: dict[str, Any], capability: Capability | str = Capability.COLLECT_ACCOUNT) -> None:
    base = payload.get("base_resp") or {}
    ret = base.get("ret", 0)
    message = str(base.get("err_msg") or "")
    if ret in (0, None):
        return
    if _is_login_expired(ret, message):
        raise WechatAuthExpired("WeChat login expired; scan again before retrying.", capability=capability)
    if "verify" in message.lower() or "验证" in message:
        raise WechatVerificationRequired("WeChat requires account verification.", capability=capability)
    if ret in (200013, 200014, 200015):
        raise WechatInvalidAccount("The selected WeChat account is no longer available.", capability=capability)
    raise WechatPlatformError(f"WeChat platform returned error ret={ret}.", capability=capability)


def _raise_http_status(response: httpx.Response, capability: Capability | str) -> None:
    if response.status_code == 429:
        retry_text = response.headers.get("retry-after") or ""
        retry_after = int(retry_text) if retry_text.isdigit() else None
        raise WechatRateLimited("WeChat rate limited this request.", capability=capability, retry_after=retry_after)
    if response.status_code >= 400:
        raise WechatPlatformError(
            f"WeChat upstream returned HTTP {response.status_code}.",
            capability=capability,
        )


def _raise_transport_error(exc: Exception, capability: Capability | str) -> None:
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        raise WechatUpstreamTimeout("WeChat upstream request timed out.", capability=capability) from None
    if isinstance(exc, httpx.TransportError):
        raise WechatNetworkUnavailable("WeChat upstream is not reachable.", capability=capability) from None
    raise exc


def parse_publish_page_data(payload: dict[str, Any]) -> dict[str, Any]:
    _validate_base_response(payload)
    publish_page = payload.get("publish_page") or {}
    if isinstance(publish_page, str):
        try:
            publish_page = json.loads(publish_page)
        except (TypeError, ValueError) as exc:
            raise WechatPlatformError("WeChat publish_page is not valid JSON.") from exc
    if not isinstance(publish_page, dict):
        raise WechatPlatformError("WeChat publish_page has an invalid shape.")
    return publish_page


def parse_publish_page(payload: dict[str, Any]) -> list[dict[str, Any]]:
    publish_page = parse_publish_page_data(payload)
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
        publish_state = publish_info.get("publish_info") or {}
        if not isinstance(publish_state, dict):
            publish_state = {}
        for article in publish_info.get("appmsgex") or []:
            is_deleted = article.get("is_deleted") is True or str(article.get("is_deleted") or "").lower() in {"1", "true"}
            try:
                ban_flag = int(article.get("ban_flag") or 0)
            except (TypeError, ValueError):
                ban_flag = 0
            availability = "violated" if ban_flag else "deleted" if is_deleted else "available"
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
                    "availability": availability,
                    "is_deleted": is_deleted,
                    "ban_flag": ban_flag,
                    "publish_status": publish_state.get("publish_status"),
                    "checking": article.get("checking"),
                    "mediaapi_publish_status": article.get("mediaapi_publish_status"),
                }
            )
    return articles


class WechatCoreClient:
    """Direct async client for the upstream endpoints; no FastAPI or sidecar dependency."""

    def __init__(
        self,
        credentials: CredentialRecord,
        client_factory: Callable[..., Any] = httpx.AsyncClient,
        timeout: float = 30.0,
    ):
        self.credentials = credentials
        self.client_factory = client_factory
        self.timeout = max(5.0, min(180.0, float(timeout)))

    def _require_credentials(self) -> None:
        if not self.credentials.configured or self.credentials.is_expired():
            error = WechatAuthExpired("WeChat credentials are missing or expired.")
            self._record_error(error)
            raise error
        state = wechat_runtime_state.snapshot(self.runtime_key)
        if state.get("verification_required_at"):
            raise WechatVerificationRequired("WeChat requests are paused until account verification is completed.")

    @property
    def runtime_key(self) -> str:
        return credential_key(self.credentials.fakeid, self.credentials.token)

    def _record_error(self, exc: WechatCoreError) -> None:
        wechat_runtime_state.record_error(self.runtime_key, exc.code)
        wechat_runtime_state.log("warning", exc.code, str(exc))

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
        try:
            async with self.client_factory(timeout=self.timeout) as client:
                response = await wechat_request_policy.request(
                    client,
                    "GET",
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
                    retries=2 if self.client_factory is httpx.AsyncClient else 0,
                )
                _raise_http_status(response, Capability.SEARCH_ACCOUNTS)
                payload = response.json()
        except WechatCoreError as exc:
            self._record_error(exc)
            raise
        except Exception as exc:
            _raise_transport_error(exc, Capability.SEARCH_ACCOUNTS)
            raise WechatPlatformError("WeChat search returned an invalid response.", capability=Capability.SEARCH_ACCOUNTS) from None
        _validate_base_response(payload, Capability.SEARCH_ACCOUNTS)
        wechat_runtime_state.record_success(self.runtime_key)
        return {"query": query, "accounts": payload.get("list") or [], "raw": payload}

    async def list_articles(self, fakeid: str, limit: int, *, begin: int = 0, keyword: str = "") -> dict[str, Any]:
        self._require_credentials()
        requested_count = max(1, min(int(limit), 100))
        offset = max(0, int(begin))
        query = str(keyword or "").strip()
        articles: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        raw_pages: list[dict[str, Any]] = []
        total_count = 0
        fetched_publish_count = 0

        async with self.client_factory(timeout=self.timeout) as client:
            while len(articles) < requested_count:
                page_size = min(20, requested_count - len(articles))
                response = await wechat_request_policy.request(
                    client,
                    "GET",
                    f"{MP_BASE_URL}/cgi-bin/appmsgpublish",
                    params={
                        "sub": "search" if query else "list",
                        "search_field": "7" if query else "null",
                        "begin": offset,
                        "count": page_size,
                        "query": query,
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
                    retries=2 if self.client_factory is httpx.AsyncClient else 0,
                )
                try:
                    _raise_http_status(response, Capability.COLLECT_ACCOUNT)
                    payload = response.json()
                except WechatCoreError:
                    raise
                except Exception as exc:
                    _raise_transport_error(exc, Capability.COLLECT_ACCOUNT)
                    raise WechatPlatformError("WeChat article list returned an invalid response.", capability=Capability.COLLECT_ACCOUNT) from None
                try:
                    publish_page = parse_publish_page_data(payload)
                except WechatCoreError as exc:
                    self._record_error(exc)
                    raise
                raw_pages.append(payload)

                publish_list = publish_page.get("publish_list") or []
                page_articles = parse_publish_page(payload)
                for article in page_articles:
                    article_id = str(article.get("aid") or article.get("link") or "")
                    if article_id and article_id in seen_ids:
                        continue
                    if article_id:
                        seen_ids.add(article_id)
                    articles.append(article)
                    if len(articles) >= requested_count:
                        break

                try:
                    total_count = max(total_count, int(publish_page.get("total_count") or 0))
                except (TypeError, ValueError):
                    pass
                page_publish_count = len(publish_list)
                fetched_publish_count += page_publish_count
                if (
                    len(articles) >= requested_count
                    or page_publish_count == 0
                    or (total_count and offset + page_publish_count >= total_count)
                    or page_publish_count < page_size
                ):
                    break
                offset += page_publish_count

        wechat_runtime_state.record_success(self.runtime_key)
        return {
            "account": {"fakeid": fakeid},
            "articles": articles[:requested_count],
            "total": total_count,
            "begin": max(0, int(begin)),
            "count": len(articles[:requested_count]),
            "keyword": query,
            "fetched_publish_count": fetched_publish_count,
            "next_begin": max(0, int(begin)) + fetched_publish_count,
            "raw": raw_pages[0] if len(raw_pages) == 1 else {"pages": raw_pages},
        }

    async def fetch_article(
        self,
        article_url: str,
        *,
        access_scope: str = "public",
        account_id: str = "",
    ) -> dict[str, Any]:
        scope = str(access_scope or "public")
        if scope not in {"public", "owned_authenticated"}:
            raise ValueError(f"Unsupported WeChat article access scope: {scope}")
        if scope == "owned_authenticated":
            self._require_credentials()
            if not account_id or account_id != self.credentials.fakeid:
                raise WechatInvalidAccount("Authenticated article access requires the credential-owned account.")
            await wechat_request_policy.wait()
            html = await fetch_article_content(
                article_url,
                timeout=int(self.timeout),
                wechat_token=self.credentials.token,
                wechat_cookie=self.credentials.cookie,
            )
        else:
            await wechat_request_policy.wait()
            html = await fetch_article_content(article_url, timeout=int(self.timeout))
        if not html:
            raise WechatNetworkUnavailable("WeChat article request returned no content.")
        if not has_article_content(html):
            if is_need_verification(html):
                error = WechatVerificationRequired("WeChat requires verification before fetching this article.")
                if scope == "owned_authenticated":
                    self._record_error(error)
                raise error
            unavailable_reason = get_unavailable_reason(html)
            if unavailable_reason:
                if "隐私" in unavailable_reason or "不可见" in unavailable_reason:
                    raise WechatPrivacyRestricted("This article is restricted by the author's privacy settings.")
                raise WechatPermanentUnavailable("This article is permanently unavailable.")
            raise WechatParseFailed("WeChat article response did not contain article content.")
        query = parse_qs(urlparse(article_url).query)
        detail = extract_article_info(html, {key: values[0] for key, values in query.items() if values})
        if scope == "owned_authenticated":
            wechat_runtime_state.record_success(self.runtime_key)
        return {
            "detail": detail,
            "plain_text": detail.get("plain_content") or "",
            "raw_html": html,
            "access_scope": scope,
            "fetch_mode": scope,
            "availability": "available",
            "retryable": False,
        }

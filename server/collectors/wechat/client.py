"""SmartDohub-owned client boundary around the curated upstream WeChat core."""
from __future__ import annotations

import json
import importlib.util
import os
import re
import threading
import time
from typing import Any, Awaitable, Callable

import httpx

from ..contracts import Capability
from .auth import CookieJar, LoginSession, WechatCredentialStore, WechatCredentials
from .upstream.core.client import WechatCoreClient, WechatPlatformError
from .upstream.utils.auth_manager import extract_login_token, merge_cookie_headers
from .upstream.utils.http_client import ENGINE_NAME, HAS_CURL_CFFI
from .upstream.utils.proxy_pool import proxy_pool
from .runtime_state import credential_key, wechat_runtime_state


MP_BASE_URL = "https://mp.weixin.qq.com"
QR_ENDPOINT = f"{MP_BASE_URL}/cgi-bin/scanloginqrcode"
BIZ_LOGIN_ENDPOINT = f"{MP_BASE_URL}/cgi-bin/bizlogin"
LOGIN_SESSIONS: dict[str, LoginSession] = {}
LOGIN_SESSIONS_LOCK = threading.RLock()
LOGIN_SESSION_TTL_SECONDS = 300
LOGIN_SESSION_CAPACITY = 8


def _cleanup_login_sessions() -> None:
    with LOGIN_SESSIONS_LOCK:
        expired = [key for key, session in LOGIN_SESSIONS.items() if session.expired(LOGIN_SESSION_TTL_SECONDS)]
        for key in expired:
            LOGIN_SESSIONS.pop(key, None)
        while len(LOGIN_SESSIONS) >= LOGIN_SESSION_CAPACITY:
            oldest = min(LOGIN_SESSIONS, key=lambda key: LOGIN_SESSIONS[key].created_monotonic)
            LOGIN_SESSIONS.pop(oldest, None)


def _login_session(session_id: str) -> LoginSession:
    _cleanup_login_sessions()
    with LOGIN_SESSIONS_LOCK:
        session = LOGIN_SESSIONS.get(session_id)
        if session is None:
            raise ValueError("登录会话已过期，请重新获取二维码。")
        return session


class WechatClient:
    def __init__(
        self,
        credentials: WechatCredentialStore | None = None,
        core_factory: Callable[..., WechatCoreClient] = WechatCoreClient,
        metrics_provider: Callable[[str], Awaitable[dict[str, Any]]] | None = None,
        login_client_factory: Callable[..., Any] = httpx.AsyncClient,
    ):
        self.credentials = credentials or WechatCredentialStore()
        self.core_factory = core_factory
        self.metrics_provider = metrics_provider
        self.login_client_factory = login_client_factory

    def health(self) -> dict[str, Any]:
        proxy = proxy_pool.get_status()
        return {
            "ok": HAS_CURL_CFFI,
            "status": "available" if HAS_CURL_CFFI else "degraded",
            "message": (
                "inline WeChat core is using the release HTTP engine"
                if HAS_CURL_CFFI
                else "curl_cffi is missing; install the release requirements before real-platform use"
            ),
            "details": {
                "http_engine": ENGINE_NAME,
                "release_engine_ready": HAS_CURL_CFFI,
                "tls_verify": True,
                "ca_bundle_configured": bool(os.environ.get("SMARTDOHUB_WECHAT_CA_BUNDLE")),
                "beautifulsoup4_ready": importlib.util.find_spec("bs4") is not None,
                "proxy": {key: proxy[key] for key in ("enabled", "total", "healthy", "failed")},
            },
        }

    def auth_status(self) -> dict[str, Any]:
        credentials = self.credentials.load()
        public = credentials.public_state()
        runtime = wechat_runtime_state.snapshot(credential_key(credentials.fakeid, credentials.token))
        if runtime.get("verification_required_at"):
            public.update({"authenticated": False, "status": "verification_required", "requires_verification": True})
        elif runtime.get("relogin_required"):
            public.update({"authenticated": False, "status": "expired"})
        public["runtime"] = runtime
        return public

    def _core(self) -> WechatCoreClient:
        timeout = float(os.environ.get("SMARTDOHUB_WECHAT_API_TIMEOUT") or "45")
        return self.core_factory(self.credentials.load().to_record(), timeout=timeout)

    def access_scope_for_account(self, account_id: str) -> str:
        credentials = self.credentials.load()
        return "owned_authenticated" if account_id and account_id == credentials.fakeid else "public"

    def secret_values(self) -> tuple[str, ...]:
        credentials = self.credentials.load()
        return tuple(value for value in (credentials.token, credentials.cookie) if value)

    async def search_accounts(self, query: str) -> dict[str, Any]:
        return await self._core().search_accounts(query)

    async def collect_account(self, account_id: str, limit: int, *, begin: int = 0, keyword: str = "") -> dict[str, Any]:
        return await self._core().list_articles(account_id, limit, begin=begin, keyword=keyword)

    async def fetch_content(self, source_url: str, *, access_scope: str = "public", account_id: str = "") -> dict[str, Any]:
        if not source_url:
            raise ValueError("WeChat article source URL is required.")
        return await self._core().fetch_article(source_url, access_scope=access_scope, account_id=account_id)

    async def refresh_metrics(self, account_id: str) -> dict[str, Any]:
        provider = self.metrics_provider
        if provider is None:
            from server import service

            provider = service.refresh_wechat_account_metrics
        return await provider(account_id)

    @staticmethod
    def _login_headers(cookie_header: str) -> dict[str, str]:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
            "Referer": f"{MP_BASE_URL}/",
            "Origin": MP_BASE_URL,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        if cookie_header:
            headers["Cookie"] = cookie_header
        return headers

    async def _login_http(
        self,
        method: str,
        url: str,
        *,
        cookie_header: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> httpx.Response:
        async with self.login_client_factory(timeout=30.0, follow_redirects=True) as client:
            return await client.request(method, url, params=params, data=data, headers=self._login_headers(cookie_header))

    @staticmethod
    def _json_response(payload: dict[str, Any], status: int = 200, set_cookies: list[str] | None = None) -> httpx.Response:
        headers: list[tuple[str, str]] = [("content-type", "application/json; charset=utf-8")]
        headers.extend(("set-cookie", value) for value in (set_cookies or []))
        return httpx.Response(status, content=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers)

    async def _complete_login(self, cookie_header: str, session_id: str = "") -> httpx.Response:
        response = await self._login_http(
            "POST",
            BIZ_LOGIN_ENDPOINT,
            cookie_header=cookie_header,
            params={"action": "login"},
            data={
                "userlang": "zh_CN",
                "redirect_url": "",
                "cookie_forbidden": 0,
                "cookie_cleaned": 0,
                "plugin_used": 0,
                "login_type": 3,
                "token": "",
                "lang": "zh_CN",
                "f": "json",
                "ajax": 1,
            },
        )
        response.raise_for_status()
        result = response.json()
        base = result.get("base_resp") or {}
        if int(base.get("ret") or 0) != 0:
            return self._json_response({"success": False, "error": str(base.get("err_msg") or "登录失败")}, 400, response.headers.get_list("set-cookie"))
        token = extract_login_token(str(result.get("redirect_url") or ""))
        if not token:
            return self._json_response({"success": False, "error": "未获取到登录 Token"}, 400, response.headers.get_list("set-cookie"))
        merged_cookie = merge_cookie_headers(cookie_header, response.headers.get_list("set-cookie"))
        nickname = "公众号"
        fakeid = ""
        headers = self._login_headers(merged_cookie)
        async with self.login_client_factory(timeout=30.0, follow_redirects=True) as client:
            home = await client.get(
                f"{MP_BASE_URL}/cgi-bin/home",
                params={"t": "home/index", "token": token, "lang": "zh_CN"},
                headers=headers,
            )
            import re

            match = re.search(r'nick_name\s*[:=]\s*["\']([^"\']+)["\']', home.text)
            if match:
                nickname = match.group(1)
            search = await client.get(
                f"{MP_BASE_URL}/cgi-bin/searchbiz",
                params={"action": "search_biz", "token": token, "lang": "zh_CN", "f": "json", "ajax": 1, "query": nickname, "begin": 0, "count": 5},
                headers=headers,
            )
            try:
                accounts = (search.json().get("list") or []) if search.status_code < 400 else []
            except ValueError:
                accounts = []
            exact = next((item for item in accounts if str(item.get("nickname") or "") == nickname), None)
            fakeid = str((exact or {}).get("fakeid") or "")
        if not fakeid:
            return self._json_response(
                {"success": False, "code": "WECHAT_IDENTITY_UNVERIFIED", "error": "登录成功，但未能验证当前公众号身份，请重试。"},
                422,
            )
        expire_time = int((time.time() + 4 * 24 * 3600) * 1000)
        self.credentials.save(WechatCredentials(token, merged_cookie, fakeid, nickname, expire_time), source="inline-login")
        wechat_runtime_state.clear()
        if session_id:
            with LOGIN_SESSIONS_LOCK:
                LOGIN_SESSIONS.pop(session_id, None)
        return self._json_response(
            {"success": True, "message": "登录成功", "data": {"nickname": nickname, "fakeid": fakeid, "expire_time": expire_time}},
            set_cookies=response.headers.get_list("set-cookie"),
        )

    async def login_request(
        self,
        method: str,
        path: str,
        *,
        cookie_header: str = "",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        json_body = json_body or {}
        if path.startswith("/api/login/session/"):
            session_id = path.rsplit("/", 1)[-1]
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", session_id):
                raise ValueError("登录会话标识无效。")
            _cleanup_login_sessions()
            session = LoginSession(session_id=session_id, cookies=CookieJar.from_header(cookie_header))
            response = await self._login_http(
                "POST",
                BIZ_LOGIN_ENDPOINT,
                cookie_header=cookie_header,
                params={"action": "startlogin"},
                data={"userlang": "zh_CN", "redirect_url": "", "login_type": 3, "sessionid": session_id, "token": "", "lang": "zh_CN", "f": "json", "ajax": 1},
            )
            session.transition("created", response.headers.get_list("set-cookie"))
            with LOGIN_SESSIONS_LOCK:
                LOGIN_SESSIONS[session_id] = session
            return self._json_response({"success": True, "session": session.public_state()})
        if path == "/api/login/getqrcode":
            session_id = str((params or {}).get("session_id") or "")
            session = _login_session(session_id)
            response = await self._login_http("GET", QR_ENDPOINT, cookie_header=session.cookies.header, params={"action": "getqrcode", "random": int(time.time() * 1000)})
            if response.status_code >= 400 or not response.content or not (response.headers.get("content-type") or "").lower().startswith("image/"):
                raise WechatPlatformError("WeChat returned an invalid QR code response.", capability=Capability.AUTH_STATUS)
            session.transition("qr_ready", response.headers.get_list("set-cookie"))
            return response
        if path == "/api/login/scan":
            session_id = str((params or {}).get("session_id") or "")
            session = _login_session(session_id)
            response = await self._login_http("GET", QR_ENDPOINT, cookie_header=session.cookies.header, params={"action": "ask", "token": "", "lang": "zh_CN", "f": "json", "ajax": 1})
            session.transition("scanning", response.headers.get_list("set-cookie"))
            return response
        if path == "/api/login/bizlogin":
            session_id = str(json_body.get("session_id") or "")
            session = _login_session(session_id)
            return await self._complete_login(session.cookies.header, session_id)
        if path == "/api/login/logout":
            self.credentials.clear()
            with LOGIN_SESSIONS_LOCK:
                LOGIN_SESSIONS.clear()
            wechat_runtime_state.clear()
            return self._json_response({"success": True, "message": "已退出公众号后台登录。"})
        raise ValueError(f"Unsupported inline WeChat login path: {method.upper()} {path}")

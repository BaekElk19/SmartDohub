"""SmartDohub-owned client boundary around the curated upstream WeChat core."""
from __future__ import annotations

import json
import time
from typing import Any, Awaitable, Callable

import httpx

from .auth import CookieJar, LoginSession, WechatCredentialStore, WechatCredentials
from .upstream.core.client import WechatCoreClient
from .upstream.utils.auth_manager import extract_login_token, merge_cookie_headers


MP_BASE_URL = "https://mp.weixin.qq.com"
QR_ENDPOINT = f"{MP_BASE_URL}/cgi-bin/scanloginqrcode"
BIZ_LOGIN_ENDPOINT = f"{MP_BASE_URL}/cgi-bin/bizlogin"
LOGIN_SESSIONS: dict[str, LoginSession] = {}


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
        return {"ok": True, "status": "available", "message": "inline WeChat core is importable"}

    def auth_status(self) -> dict[str, Any]:
        return self.credentials.public_state()

    def _core(self) -> WechatCoreClient:
        return self.core_factory(self.credentials.load().to_record())

    async def search_accounts(self, query: str) -> dict[str, Any]:
        return await self._core().search_accounts(query)

    async def collect_account(self, account_id: str, limit: int) -> dict[str, Any]:
        return await self._core().list_articles(account_id, limit)

    async def fetch_content(self, source_url: str) -> dict[str, Any]:
        if not source_url:
            raise ValueError("WeChat article source URL is required.")
        return await self._core().fetch_article(source_url)

    async def refresh_metrics(self, account_id: str) -> dict[str, Any]:
        provider = self.metrics_provider
        if provider is None:
            from server import service

            provider = service.refresh_wechat_account_metrics_direct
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

    async def _complete_login(self, cookie_header: str) -> httpx.Response:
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
            selected = exact or (accounts[0] if accounts else {})
            fakeid = str(selected.get("fakeid") or "")
        expire_time = int((time.time() + 4 * 24 * 3600) * 1000)
        self.credentials.save(WechatCredentials(token, merged_cookie, fakeid, nickname, expire_time), source="inline-login")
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
        del json_body
        if path.startswith("/api/login/session/"):
            session_id = path.rsplit("/", 1)[-1]
            session = LoginSession(session_id=session_id, cookies=CookieJar.from_header(cookie_header))
            response = await self._login_http(
                "POST",
                BIZ_LOGIN_ENDPOINT,
                cookie_header=cookie_header,
                params={"action": "startlogin"},
                data={"userlang": "zh_CN", "redirect_url": "", "login_type": 3, "sessionid": session_id, "token": "", "lang": "zh_CN", "f": "json", "ajax": 1},
            )
            session.transition("created", response.headers.get_list("set-cookie"))
            LOGIN_SESSIONS[session_id] = session
            return response
        if path == "/api/login/getqrcode":
            return await self._login_http("GET", QR_ENDPOINT, cookie_header=cookie_header, params={"action": "getqrcode", "random": int(time.time() * 1000), **(params or {})})
        if path == "/api/login/scan":
            return await self._login_http("GET", QR_ENDPOINT, cookie_header=cookie_header, params={"action": "ask", "token": "", "lang": "zh_CN", "f": "json", "ajax": 1})
        if path == "/api/login/bizlogin":
            return await self._complete_login(cookie_header)
        raise ValueError(f"Unsupported inline WeChat login path: {method.upper()} {path}")

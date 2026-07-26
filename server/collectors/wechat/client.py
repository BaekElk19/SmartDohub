"""SmartDohub-owned client boundary around the curated upstream WeChat core."""
from __future__ import annotations

from typing import Any, Callable

from .auth import WechatCredentialStore
from .upstream.core.client import WechatCoreClient


class WechatClient:
    def __init__(
        self,
        credentials: WechatCredentialStore | None = None,
        core_factory: Callable[..., WechatCoreClient] = WechatCoreClient,
    ):
        self.credentials = credentials or WechatCredentialStore()
        self.core_factory = core_factory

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

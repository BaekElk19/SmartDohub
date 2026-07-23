from __future__ import annotations

import inspect
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable


ProviderCall = Callable[[dict[str, Any]], Awaitable[dict[str, Any]] | dict[str, Any]]
AdapterCall = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]


class ProviderRouterError(RuntimeError):
    def __init__(self, pool_name: str, errors: list[str]):
        self.pool_name = pool_name
        self.errors = errors
        detail = " -> ".join(errors) if errors else "all providers skipped"
        super().__init__(f"{pool_name} all providers failed: {detail}")


@dataclass(frozen=True)
class Provider:
    group: str
    call: ProviderCall
    adapter: AdapterCall
    category: str | None = None


class ProviderRouter:
    """Small local-provider fallback router for SmartDohub.

    It mirrors the TikHub pool/router/adapter pattern without introducing
    TikHub HTTP paths or token handling.
    """

    def __init__(self, pools: dict[str, list[Provider]]):
        self.pools = pools
        self.dead_providers: set[str] = set()
        self.dead_category_groups: set[str] = set()
        self.soft_fail_counts: dict[str, int] = {}
        self.events: list[dict[str, Any]] = []

    def reset_dead_cache(self) -> None:
        self.dead_providers.clear()
        self.dead_category_groups.clear()
        self.soft_fail_counts.clear()

    def _provider_key(self, pool_name: str, provider: Provider) -> str:
        return f"{pool_name}:{provider.group}"

    def _category_key(self, pool_name: str, provider: Provider) -> str:
        return f"{provider.category or pool_name}:{provider.group}"

    def _is_dead(self, pool_name: str, provider: Provider) -> bool:
        return (
            self._provider_key(pool_name, provider) in self.dead_providers
            or self._category_key(pool_name, provider) in self.dead_category_groups
        )

    def _mark_dead(self, pool_name: str, provider: Provider, reason: str) -> None:
        self.dead_providers.add(self._provider_key(pool_name, provider))
        self.dead_category_groups.add(self._category_key(pool_name, provider))
        self.events.append({
            "event": "provider_dead",
            "pool": pool_name,
            "provider": provider.group,
            "reason": reason,
            "at": time.time(),
        })

    def _mark_soft_fail(self, pool_name: str, provider: Provider, reason: str) -> bool:
        key = self._provider_key(pool_name, provider)
        count = self.soft_fail_counts.get(key, 0) + 1
        self.soft_fail_counts[key] = count
        threshold = 5 if (provider.category or pool_name) == "comments" else 2
        if count >= threshold:
            self._mark_dead(pool_name, provider, f"{reason} x{count}")
            return True
        return False

    def _is_empty(self, pool_name: str, data: dict[str, Any]) -> bool:
        if pool_name == "author_posts":
            return not data.get("posts") and not data.get("has_login_prompt")
        if pool_name == "video_detail":
            post = data.get("post") or {}
            return not post.get("aweme_id") and not post.get("desc")
        if pool_name == "download_parse":
            return not data.get("playback_url")
        if pool_name == "comments":
            return False
        return not bool(data)

    def _should_mark_dead(self, exc: Exception) -> bool:
        name = exc.__class__.__name__
        return name in {
            "APINotFoundError",
            "APIUnavailableError",
            "APIConnectionError",
            "APITimeoutError",
        }

    def _should_stop(self, exc: Exception) -> bool:
        name = exc.__class__.__name__
        return name in {"APIUnauthorizedError"}

    async def call(self, pool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        providers = self.pools.get(pool_name)
        if not providers:
            raise ProviderRouterError(pool_name, [f"unknown pool {pool_name}"])

        errors: list[str] = []
        for provider in providers:
            if self._is_dead(pool_name, provider):
                continue

            started = time.time()
            try:
                raw = provider.call(args)
                if inspect.isawaitable(raw):
                    raw = await raw
                if not isinstance(raw, dict):
                    raise TypeError(f"provider returned {type(raw).__name__}, expected dict")
                data = provider.adapter(raw, args)
                if self._is_empty(pool_name, data):
                    self._mark_soft_fail(pool_name, provider, "empty result")
                    errors.append(f"{provider.group}: empty result")
                    continue

                latency_ms = int((time.time() - started) * 1000)
                data["_provider"] = provider.group
                data["_pool"] = pool_name
                data["_latency_ms"] = latency_ms
                self.events.append({
                    "event": "provider_success",
                    "pool": pool_name,
                    "provider": provider.group,
                    "latency_ms": latency_ms,
                    "at": time.time(),
                })
                return data
            except Exception as exc:
                message = f"{provider.group}: {exc}"
                errors.append(message)
                if self._should_stop(exc):
                    raise
                if self._should_mark_dead(exc):
                    self._mark_dead(pool_name, provider, exc.__class__.__name__)
                self.events.append({
                    "event": "provider_error",
                    "pool": pool_name,
                    "provider": provider.group,
                    "error": str(exc),
                    "error_type": exc.__class__.__name__,
                    "at": time.time(),
                })
                continue

        raise ProviderRouterError(pool_name, errors)

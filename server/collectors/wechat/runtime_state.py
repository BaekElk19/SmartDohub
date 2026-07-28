"""Process-local WeChat request policy, auth state, and redacted diagnostics."""
from __future__ import annotations

import asyncio
import hashlib
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from .security import redact_text


def credential_key(fakeid: str = "", token: str = "") -> str:
    source = f"{fakeid}\0fixture-query-19f05f7c0222".encode("utf-8")
    return hashlib.sha256(source).hexdigest()[:16]


class WechatRuntimeState:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state: dict[str, dict[str, Any]] = {}
        self._logs: deque[dict[str, Any]] = deque(maxlen=200)

    def snapshot(self, key: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._state.get(key) or {})

    def record_success(self, key: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            state = self._state.setdefault(key, {})
            state.update({"last_success_at": now, "last_error_code": None, "relogin_required": False})

    def record_error(self, key: str, code: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            state = self._state.setdefault(key, {})
            state["last_error_code"] = str(code)
            if code == "WECHAT_VERIFICATION_REQUIRED":
                state["verification_required_at"] = now
                state["relogin_required"] = False
            elif code == "WECHAT_AUTH_REQUIRED":
                state["relogin_required"] = True

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._state.clear()
            else:
                self._state.pop(key, None)

    def log(self, level: str, event: str, message: str) -> None:
        with self._lock:
            self._logs.append({
                "at": datetime.now(timezone.utc).isoformat(),
                "level": str(level),
                "event": str(event),
                "message": redact_text(message),
            })

    def logs(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._logs)


class WechatRequestPolicy:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_at = 0.0

    async def wait(self) -> None:
        interval = max(0.0, float(os.environ.get("SMARTDOHUB_WECHAT_MIN_INTERVAL") or "0.35"))
        with self._lock:
            now = time.monotonic()
            ready_at = max(now, self._next_at)
            self._next_at = ready_at + interval
        delay = ready_at - now
        if delay > 0:
            await asyncio.sleep(delay)

    async def request(self, client: Any, method: str, url: str, *, retries: int = 2, **kwargs: Any) -> Any:
        last_error: Exception | None = None
        for attempt in range(max(0, retries) + 1):
            await self.wait()
            try:
                response = await client.request(method, url, **kwargs)
                if response.status_code != 429 and response.status_code < 500:
                    return response
                if attempt >= retries:
                    return response
                retry_text = response.headers.get("retry-after") or ""
                delay = float(retry_text) if retry_text.replace(".", "", 1).isdigit() else min(2 ** attempt, 8)
            except Exception as exc:
                last_error = exc
                if attempt >= retries:
                    raise
                delay = min(2 ** attempt, 8)
            wechat_runtime_state.log("warning", "WECHAT_RETRY", f"retry attempt={attempt + 1} delay={delay}")
            await asyncio.sleep(delay)
        if last_error is not None:
            raise last_error
        raise RuntimeError("WeChat request policy exhausted without a response.")


wechat_runtime_state = WechatRuntimeState()
wechat_request_policy = WechatRequestPolicy()

"""Credential and login state owned by SmartDohub, outside the upstream subtree."""
from __future__ import annotations

import time
import uuid
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from server.paths import DATA_ROOT

from ..storage import CollectorStorage, utc_now
from .upstream.utils.auth_manager import CredentialRecord, merge_cookie_headers, parse_cookie_header


@dataclass(slots=True)
class CookieJar:
    values: dict[str, str] = field(default_factory=dict, repr=False)

    @classmethod
    def from_header(cls, value: str) -> "CookieJar":
        return cls(parse_cookie_header(value))

    def merge(self, set_cookie_values: Iterable[str]) -> None:
        merged = merge_cookie_headers(self.header, set_cookie_values)
        self.values = parse_cookie_header(merged)

    @property
    def header(self) -> str:
        return "; ".join(f"{key}={value}" for key, value in self.values.items())

    def public_state(self) -> dict[str, Any]:
        return {"cookie_count": len(self.values), "configured": bool(self.values)}


@dataclass(slots=True)
class LoginSession:
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    cookies: CookieJar = field(default_factory=CookieJar, repr=False)
    status: str = "created"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    created_monotonic: float = field(default_factory=time.monotonic, repr=False)

    def transition(self, status: str, set_cookie_values: Iterable[str] = ()) -> None:
        self.cookies.merge(set_cookie_values)
        self.status = str(status)
        self.updated_at = utc_now()

    def public_state(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            **self.cookies.public_state(),
        }

    def expired(self, ttl_seconds: int) -> bool:
        return time.monotonic() - self.created_monotonic >= ttl_seconds


@dataclass(slots=True)
class WechatCredentials:
    token: str = field(default="", repr=False)
    cookie: str = field(default="", repr=False)
    fakeid: str = ""
    nickname: str = ""
    expire_time: int = 0
    source: str = "empty"
    updated_at: str = ""

    @classmethod
    def from_mapping(cls, payload: dict[str, Any] | None) -> "WechatCredentials":
        payload = payload or {}
        record = CredentialRecord.from_mapping(payload)
        return cls(
            token=record.token,
            cookie=record.cookie,
            fakeid=record.fakeid,
            nickname=record.nickname,
            expire_time=record.expire_time,
            source=str(payload.get("source") or "unknown"),
            updated_at=str(payload.get("updated_at") or ""),
        )

    @property
    def configured(self) -> bool:
        return bool(self.token and self.cookie)

    @property
    def expired(self) -> bool:
        return bool(self.expire_time and int(time.time() * 1000) > self.expire_time)

    def to_record(self) -> CredentialRecord:
        return CredentialRecord(self.token, self.cookie, self.fakeid, self.nickname, self.expire_time)

    def to_storage(self) -> dict[str, Any]:
        return {
            "token": self.token,
            "cookie": self.cookie,
            "fakeid": self.fakeid,
            "nickname": self.nickname,
            "expire_time": self.expire_time,
            "source": self.source,
            "updated_at": self.updated_at or utc_now(),
            "migration_checked": True,
        }

    def public_state(self) -> dict[str, Any]:
        status = "authenticated" if self.configured and not self.expired else ("expired" if self.configured else "not_configured")
        return {
            "configured": self.configured,
            "authenticated": status == "authenticated",
            "status": status,
            "fakeid": self.fakeid,
            "nickname": self.nickname,
            "expire_time": self.expire_time or None,
            "source": self.source,
            "updated_at": self.updated_at or None,
        }


class WechatCredentialStore:
    def __init__(
        self,
        root: Path | str | None = None,
        storage: CollectorStorage | None = None,
    ):
        self.root = Path(root) if root is not None else DATA_ROOT / "collectors"
        self.storage = storage or CollectorStorage(self.root)
        self.path = self.root / "wechat" / "credentials.json"

    @property
    def legacy_env_path(self) -> Path:
        return self.root.parent / "wechat_sidecar" / "wechat-download-api" / ".env"

    @property
    def legacy_json_path(self) -> Path:
        return self.root.parent / "wechat_sidecar" / "wechat-download-api" / "data" / ".credentials.json"

    @staticmethod
    def _read_env_file(path: Path) -> dict[str, str]:
        values: dict[str, str] = {}
        for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"\'')
        return values

    def _migrate_legacy_once(self) -> None:
        source = self.legacy_json_path if self.legacy_json_path.is_file() else self.legacy_env_path
        if self.path.exists() or not source.is_file():
            return
        before_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        if source == self.legacy_json_path:
            try:
                legacy_payload = json.loads(source.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                legacy_payload = {}
        else:
            values = self._read_env_file(source)
            legacy_payload = {
                "token": values.get("WECHAT_TOKEN", ""),
                "cookie": values.get("WECHAT_COOKIE", ""),
                "fakeid": values.get("WECHAT_FAKEID", ""),
                "nickname": values.get("WECHAT_NICKNAME", ""),
                "expire_time": values.get("WECHAT_EXPIRE_TIME", "0"),
            }
        credentials = WechatCredentials.from_mapping({**legacy_payload, "source": "legacy-sidecar"})
        if not credentials.configured:
            return
        payload = credentials.to_storage()
        payload.update({
            "source": "legacy-sidecar",
            "migration_source_sha256": before_hash,
            "migration_source_path": str(source),
        })
        self.storage.write_json(self.path, payload)
        if hashlib.sha256(source.read_bytes()).hexdigest() != before_hash:
            raise RuntimeError("Legacy WeChat credential source changed during migration.")

    def load(self) -> WechatCredentials:
        self._migrate_legacy_once()
        payload = self.storage.read_json(self.path, {})
        return WechatCredentials.from_mapping(payload if isinstance(payload, dict) else {})

    def save(self, credentials: WechatCredentials, source: str = "login") -> WechatCredentials:
        credentials.source = source
        credentials.updated_at = utc_now()
        self.storage.write_json(self.path, credentials.to_storage())
        return credentials

    def public_state(self) -> dict[str, Any]:
        return {**self.load().public_state(), "config_path": str(self.path)}

    def clear(self) -> None:
        self.storage.write_json(self.path, WechatCredentials().to_storage())

"""Framework-neutral contracts shared by every collection channel."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


COLLECTOR_CONTRACT_VERSION = "1"


class Capability(str, Enum):
    HEALTH = "health"
    AUTH_STATUS = "auth_status"
    SEARCH_ACCOUNTS = "search_accounts"
    COLLECT_ACCOUNT = "collect_account"
    FETCH_CONTENT = "fetch_content"
    REFRESH_METRICS = "refresh_metrics"


class CollectorError(RuntimeError):
    code = "COLLECTOR_ERROR"

    def __init__(self, message: str, *, channel: str, capability: Capability | str, detail: dict[str, Any] | None = None):
        super().__init__(message)
        self.channel = channel
        self.capability = capability.value if isinstance(capability, Capability) else str(capability)
        self.detail = detail or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": False,
            "code": self.code,
            "message": str(self),
            "channel": self.channel,
            "capability": self.capability,
            "detail": self.detail,
        }


class UnsupportedCapabilityError(CollectorError):
    code = "UNSUPPORTED_CAPABILITY"

    def __init__(self, *, channel: str, capability: Capability | str):
        name = capability.value if isinstance(capability, Capability) else str(capability)
        super().__init__(
            f"Collector '{channel}' does not support '{name}'.",
            channel=channel,
            capability=name,
        )


@dataclass(slots=True)
class CollectorHealth:
    channel: str
    ok: bool
    status: str
    checked_at: str
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AuthStatus:
    channel: str
    authenticated: bool
    status: str
    checked_at: str
    message: str = ""
    requires_verification: bool = False
    expires_at: str | None = None


@dataclass(slots=True)
class Account:
    channel: str
    external_id: str
    name: str
    alias: str = ""
    description: str = ""
    avatar_url: str = ""
    raw_snapshot_path: str = ""


@dataclass(slots=True)
class SourceItem:
    channel: str
    external_id: str
    account_id: str
    author: str = ""
    title: str = ""
    source_url: str = ""
    published_at: str | int | float | None = None
    content_text: str = ""
    content_html: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    collected_at: str = ""
    raw_snapshot_path: str = ""
    collector_version: str = ""
    access_scope: str = "public"
    fetch_mode: str = ""
    availability: str = "available"
    retryable: bool = False
    content_type: str = "article"
    images: list[str] = field(default_factory=list)
    audios: list[dict[str, Any]] = field(default_factory=list)
    media: list[dict[str, Any]] = field(default_factory=list)
    biz: str = ""
    mid: str = ""
    idx: str = ""
    sn: str = ""
    identity: str = ""


@dataclass(slots=True)
class CollectionResult:
    channel: str
    account: Account
    items: list[SourceItem]
    collected_at: str
    raw_snapshot_path: str
    collector_version: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MetricsResult:
    channel: str
    account_id: str
    items: list[SourceItem]
    refreshed_at: str
    raw_snapshot_path: str
    collector_version: str
    metadata: dict[str, Any] = field(default_factory=dict)


def public_dict(value: Any) -> Any:
    """Convert contract values to JSON-safe public structures."""
    if is_dataclass(value):
        return {key: public_dict(item) for key, item in asdict(value).items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): public_dict(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [public_dict(item) for item in value]
    return value


@runtime_checkable
class Collector(Protocol):
    channel: str
    collector_version: str

    @property
    def capabilities(self) -> frozenset[Capability]: ...

    def health(self) -> CollectorHealth: ...

    def auth_status(self) -> AuthStatus: ...

    async def search_accounts(self, query: str) -> list[Account]: ...

    async def collect_account(self, account_id: str, limit: int) -> CollectionResult: ...

    async def fetch_content(self, item: SourceItem) -> SourceItem: ...

    async def refresh_metrics(self, account_id: str) -> MetricsResult: ...

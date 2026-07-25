"""Shared collector contracts and runtime selection."""

from .contracts import (
    Account,
    AuthStatus,
    CollectionResult,
    Collector,
    CollectorError,
    CollectorHealth,
    MetricsResult,
    SourceItem,
    UnsupportedCapabilityError,
)

__all__ = [
    "Account",
    "AuthStatus",
    "CollectionResult",
    "Collector",
    "CollectorError",
    "CollectorHealth",
    "MetricsResult",
    "SourceItem",
    "UnsupportedCapabilityError",
]

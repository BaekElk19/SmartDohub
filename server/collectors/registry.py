"""Collector selection during the temporary legacy/inline migration window."""
from __future__ import annotations

import os
from collections.abc import Callable

from .contracts import Collector
from .douyin import DouyinCollector
from .legacy import LegacyDouyinCollector, LegacyWechatCollector
from .wechat import WechatCollector


_VALID_MODES = {"legacy", "inline"}
_FACTORIES: dict[tuple[str, str], Callable[[], Collector]] = {
    ("legacy", "douyin"): LegacyDouyinCollector,
    ("legacy", "wechat"): LegacyWechatCollector,
    ("inline", "douyin"): DouyinCollector,
    ("inline", "wechat"): WechatCollector,
}
_DEFAULT_MODES = {"douyin": "inline", "wechat": "inline"}


def collector_mode(mode: str | None = None, *, channel: str | None = None) -> str:
    default = _DEFAULT_MODES.get(str(channel or "").strip().lower(), "legacy")
    selected = (mode or os.environ.get("SMARTDOHUB_COLLECTOR_MODE") or default).strip().lower()
    if selected not in _VALID_MODES:
        raise ValueError("SMARTDOHUB_COLLECTOR_MODE must be 'legacy' or 'inline'.")
    return selected


def register_collector(mode: str, channel: str, factory: Callable[[], Collector]) -> None:
    normalized_mode = collector_mode(mode)
    normalized_channel = channel.strip().lower()
    _FACTORIES[(normalized_mode, normalized_channel)] = factory


def get_collector(channel: str, mode: str | None = None) -> Collector:
    normalized_channel = channel.strip().lower()
    selected_mode = collector_mode(mode, channel=normalized_channel)
    factory = _FACTORIES.get((selected_mode, normalized_channel))
    if factory is None:
        if selected_mode == "inline":
            raise RuntimeError(f"Inline collector '{normalized_channel}' is not available before its migration phase.")
        raise KeyError(f"Unknown collector channel: {normalized_channel}")
    return factory()

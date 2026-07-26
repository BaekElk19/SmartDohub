"""Single-path inline collector registry."""
from __future__ import annotations

from collections.abc import Callable

from .contracts import Collector
from .douyin import DouyinCollector
from .wechat import WechatCollector


_FACTORIES: dict[str, Callable[[], Collector]] = {
    "douyin": DouyinCollector,
    "wechat": WechatCollector,
}


def get_collector(channel: str) -> Collector:
    normalized = channel.strip().lower()
    factory = _FACTORIES.get(normalized)
    if factory is None:
        raise KeyError(f"Unknown collector channel: {normalized}")
    return factory()

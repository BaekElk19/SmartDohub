"""Framework-neutral WeChat collection primitives."""

from .client import (
    WechatAuthExpired,
    WechatCoreClient,
    WechatCoreError,
    WechatPlatformError,
    WechatVerificationRequired,
)

__all__ = [
    "WechatAuthExpired",
    "WechatCoreClient",
    "WechatCoreError",
    "WechatPlatformError",
    "WechatVerificationRequired",
]

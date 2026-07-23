"""API error types."""
from __future__ import annotations

from typing import Any

class CheatApiError(ValueError):
    status = 400

    def __init__(self, code: str, message: str, detail: dict[str, Any] | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.detail = detail or {}
        if status is not None:
            self.status = status


class DimensionMismatchError(CheatApiError):
    def __init__(self, message: str = "评分维度与当前 profile 不匹配。", detail: dict[str, Any] | None = None) -> None:
        super().__init__("DIMENSION_MISMATCH", message, detail, 400)


def api_error(code: str, message: str, detail: dict[str, Any] | None = None, status: int = 400) -> CheatApiError:
    return CheatApiError(code, message, detail, status)



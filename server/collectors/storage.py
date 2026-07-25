"""Atomic, lock-protected collector JSON and raw snapshot storage."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_SAFE_SEGMENT = re.compile(r"[^A-Za-z0-9._-]+")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_segment(value: str, fallback: str) -> str:
    cleaned = _SAFE_SEGMENT.sub("-", str(value)).strip(".-")
    return cleaned[:80] or fallback


def _path_lock(path: Path) -> threading.RLock:
    key = str(path.resolve()).casefold()
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


class CollectorStorage:
    def __init__(self, root: Path | str):
        self.root = Path(root)

    def write_json(self, path: Path, payload: Any) -> Path:
        path = path.resolve()
        root = self.root.resolve()
        if path != root and root not in path.parents:
            raise ValueError("collector storage path escapes its root")
        path.parent.mkdir(parents=True, exist_ok=True)
        with _path_lock(path):
            temp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
            try:
                temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
                for attempt in range(6):
                    try:
                        temp.replace(path)
                        break
                    except PermissionError:
                        if attempt == 5:
                            raise
                        time.sleep(0.01 * (attempt + 1))
            finally:
                if temp.exists():
                    temp.unlink()
        return path

    def read_json(self, path: Path, default: Any = None) -> Any:
        with _path_lock(path):
            if not path.exists():
                return default
            return json.loads(path.read_text(encoding="utf-8"))

    def save_raw_snapshot(self, channel: str, operation: str, payload: Any) -> Path:
        channel_dir = _safe_segment(channel, "unknown")
        operation_name = _safe_segment(operation, "operation")
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        path = self.root / channel_dir / "raw" / operation_name / f"{timestamp}-{uuid.uuid4().hex}.json"
        return self.write_json(path, payload)


def default_storage() -> CollectorStorage:
    configured = os.environ.get("SMARTDOHUB_COLLECTOR_DATA_ROOT")
    if configured:
        return CollectorStorage(configured)
    return CollectorStorage(Path(__file__).resolve().parents[2] / "data" / "collectors")

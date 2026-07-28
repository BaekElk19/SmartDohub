"""Persistent, resumable WeChat history and content jobs."""
from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from server.collectors import CollectorError
from server.collectors.storage import CollectorStorage, utc_now
from server.collectors.wechat.security import redact_text


HistoryPage = Callable[[str, int, int], Awaitable[dict[str, Any]]]
ContentFetch = Callable[[str, str], Awaitable[dict[str, Any]]]


class WechatJobManager:
    def __init__(self, root: Path | str, history_page: HistoryPage, content_fetch: ContentFetch):
        self.root = Path(root)
        self.storage = CollectorStorage(self.root)
        self.history_page = history_page
        self.content_fetch = content_fetch
        self._lock = threading.RLock()
        self._active: dict[tuple[str, str], str] = {}
        self._threads: dict[str, threading.Thread] = {}

    def _path(self, job_id: str) -> Path:
        if not job_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in job_id):
            raise ValueError("Invalid WeChat job id.")
        return self.root / f"{job_id}.json"

    def _save(self, job: dict[str, Any]) -> dict[str, Any]:
        job["updated_at"] = utc_now()
        self.storage.write_json(self._path(str(job["job_id"])), job)
        return job

    def get(self, job_id: str) -> dict[str, Any]:
        job = self.storage.read_json(self._path(job_id), None)
        if not isinstance(job, dict):
            raise FileNotFoundError("WeChat job not found")
        return job

    def list(self, account_id: str = "") -> list[dict[str, Any]]:
        if not self.root.exists():
            return []
        jobs = []
        for path in self.root.glob("*.json"):
            try:
                job = self.storage.read_json(path, None)
            except (OSError, ValueError):
                continue
            if isinstance(job, dict) and (not account_id or job.get("account_id") == account_id):
                jobs.append(job)
        return sorted(jobs, key=lambda item: str(item.get("created_at") or ""), reverse=True)

    def _claim(self, job: dict[str, Any]) -> None:
        key = (str(job["kind"]), str(job["account_id"]))
        with self._lock:
            active_job = self._active.get(key)
            if active_job and active_job != job["job_id"]:
                raise ValueError("This WeChat account already has an active job of the same type.")
            self._active[key] = str(job["job_id"])

    def _release(self, job: dict[str, Any]) -> None:
        key = (str(job["kind"]), str(job["account_id"]))
        with self._lock:
            if self._active.get(key) == job["job_id"]:
                self._active.pop(key, None)
            self._threads.pop(str(job["job_id"]), None)

    def _spawn(self, job_id: str) -> None:
        thread = threading.Thread(target=self.run, args=(job_id,), name=f"wechat-job-{job_id[:8]}", daemon=True)
        with self._lock:
            self._threads[job_id] = thread
        thread.start()

    def start_history(self, account_id: str, *, page_size: int = 100, background: bool = True) -> dict[str, Any]:
        now = utc_now()
        job = {
            "job_id": uuid.uuid4().hex,
            "kind": "history_sync",
            "account_id": account_id,
            "status": "queued",
            "cursor": 0,
            "page_size": max(1, min(int(page_size), 100)),
            "pages": 0,
            "processed": 0,
            "total": None,
            "seen_ids": [],
            "cancel_requested": False,
            "created_at": now,
            "updated_at": now,
        }
        self._claim(job)
        self._save(job)
        if background:
            self._spawn(str(job["job_id"]))
        return job

    def start_content(self, account_id: str, article_ids: list[str], *, background: bool = True) -> dict[str, Any]:
        now = utc_now()
        unique_ids = list(dict.fromkeys(str(value) for value in article_ids if value))
        job = {
            "job_id": uuid.uuid4().hex,
            "kind": "content_batch",
            "account_id": account_id,
            "status": "queued",
            "processed": 0,
            "total": len(unique_ids),
            "cancel_requested": False,
            "items": [
                {"article_id": article_id, "status": "pending", "attempts": 0, "last_error": None, "next_retry_at": None}
                for article_id in unique_ids
            ],
            "created_at": now,
            "updated_at": now,
        }
        self._claim(job)
        self._save(job)
        if background:
            self._spawn(str(job["job_id"]))
        return job

    def cancel(self, job_id: str) -> dict[str, Any]:
        job = self.get(job_id)
        if job.get("status") in {"completed", "completed_with_errors", "failed", "cancelled"}:
            return job
        job["cancel_requested"] = True
        job["status"] = "cancelling" if job.get("status") == "running" else "cancelled"
        self._save(job)
        if job["status"] == "cancelled":
            self._release(job)
        return job

    def resume(self, job_id: str, *, background: bool = True) -> dict[str, Any]:
        job = self.get(job_id)
        if job.get("status") == "completed":
            return job
        job["cancel_requested"] = False
        job["status"] = "queued"
        self._claim(job)
        self._save(job)
        if background:
            self._spawn(job_id)
        return job

    def run(self, job_id: str) -> dict[str, Any]:
        job = self.get(job_id)
        self._claim(job)
        job["status"] = "running"
        job["started_at"] = job.get("started_at") or utc_now()
        self._save(job)
        try:
            if job["kind"] == "history_sync":
                self._run_history(job)
            elif job["kind"] == "content_batch":
                self._run_content(job)
            else:
                raise ValueError("Unsupported WeChat job kind.")
        except Exception as exc:
            job = self.get(job_id)
            job.update({"status": "failed", "last_error": {"code": "WECHAT_JOB_FAILED", "message": redact_text(exc)}, "finished_at": utc_now()})
            self._save(job)
        finally:
            job = self.get(job_id)
            self._release(job)
        return job

    def _cancelled(self, job: dict[str, Any]) -> bool:
        fresh = self.get(str(job["job_id"]))
        if fresh.get("cancel_requested"):
            job.update(fresh)
            job.update({"status": "cancelled", "finished_at": utc_now()})
            self._save(job)
            return True
        return False

    def _run_history(self, job: dict[str, Any]) -> None:
        seen = set(str(value) for value in (job.get("seen_ids") or []))
        seen_pages: set[tuple[str, ...]] = set()
        while not self._cancelled(job):
            cursor = int(job.get("cursor") or 0)
            payload = asyncio.run(self.history_page(str(job["account_id"]), cursor, int(job["page_size"])))
            if self.get(str(job["job_id"])).get("cancel_requested"):
                job["cancel_requested"] = True
                continue
            articles = [item for item in (payload.get("articles") or []) if isinstance(item, dict)]
            page_ids = tuple(str(item.get("article_id") or item.get("aid") or item.get("url") or "") for item in articles)
            if not articles or page_ids in seen_pages:
                job.update({"status": "completed", "finished_at": utc_now()})
                self._save(job)
                return
            seen_pages.add(page_ids)
            new_ids = [value for value in page_ids if value and value not in seen]
            seen.update(new_ids)
            next_cursor = int(payload.get("next_begin") or (cursor + len(articles)))
            try:
                total = max(int(job.get("total") or 0), int(payload.get("total") or 0), len(seen))
            except (TypeError, ValueError):
                total = len(seen)
            job.update({
                "cursor": next_cursor,
                "pages": int(job.get("pages") or 0) + 1,
                "processed": len(seen),
                "total": total,
                "seen_ids": sorted(seen),
            })
            self._save(job)
            if next_cursor <= cursor or (total and next_cursor >= total):
                job.update({"status": "completed", "finished_at": utc_now()})
                self._save(job)
                return

    @staticmethod
    def _error_payload(exc: Exception) -> dict[str, Any]:
        if isinstance(exc, CollectorError):
            payload = exc.to_dict()
            return {"code": payload["code"], "message": payload["message"], **payload.get("detail", {})}
        return {"code": "WECHAT_CONTENT_FAILED", "message": redact_text(exc), "retryable": False}

    def _run_content(self, job: dict[str, Any]) -> None:
        for item in job.get("items") or []:
            if item.get("status") == "success" or (item.get("status") == "failed" and not item.get("retryable")):
                continue
            if self._cancelled(job):
                return
            item.update({"status": "running", "attempts": int(item.get("attempts") or 0) + 1, "last_error": None})
            self._save(job)
            try:
                asyncio.run(self.content_fetch(str(job["account_id"]), str(item["article_id"])))
                item.update({"status": "success", "next_retry_at": None})
            except Exception as exc:
                error = self._error_payload(exc)
                retryable = bool(error.get("retryable"))
                item.update({
                    "status": "failed",
                    "last_error": error,
                    "retryable": retryable,
                    "next_retry_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat() if retryable else None,
                })
                if error.get("code") == "WECHAT_VERIFICATION_REQUIRED":
                    item.update({"status": "paused", "retryable": True, "next_retry_at": None})
                    job.update({"status": "paused", "last_error": error})
                    self._save(job)
                    return
            if self.get(str(job["job_id"])).get("cancel_requested"):
                job["cancel_requested"] = True
            job["processed"] = sum(1 for value in job["items"] if value.get("status") in {"success", "failed"})
            self._save(job)
        failures = [item for item in job.get("items") or [] if item.get("status") == "failed"]
        job.update({"status": "completed_with_errors" if failures else "completed", "finished_at": utc_now()})
        self._save(job)

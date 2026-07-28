from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.collectors.wechat.upstream.core.client import WechatNetworkUnavailable, WechatVerificationRequired
from server.wechat_jobs import WechatJobManager


class WechatJobManagerTests(unittest.TestCase):
    def test_history_job_resumes_after_failure_beyond_two_hundred_without_duplicates(self):
        fail_once = {"value": True}
        cursors: list[int] = []

        async def history_page(_account_id: str, cursor: int, page_size: int):
            cursors.append(cursor)
            if cursor == 100 and fail_once["value"]:
                fail_once["value"] = False
                raise RuntimeError("fixture process interruption")
            count = min(page_size, 250 - cursor)
            return {
                "articles": [{"article_id": f"article-{index}"} for index in range(cursor, cursor + count)],
                "total": 250,
                "next_begin": cursor + count,
            }

        async def content_fetch(_account_id: str, _article_id: str):
            return {}

        with tempfile.TemporaryDirectory() as temp:
            manager = WechatJobManager(Path(temp), history_page, content_fetch)
            job = manager.start_history("fixture-account-999db177c23e", background=False)
            failed = manager.run(job["job_id"])
            self.assertEqual("failed", failed["status"])
            self.assertEqual(100, failed["cursor"])
            manager.resume(job["job_id"], background=False)
            completed = manager.run(job["job_id"])
            self.assertEqual("completed", completed["status"])
            self.assertEqual(250, completed["processed"])
            self.assertEqual(250, len(completed["seen_ids"]))
            self.assertEqual([0, 100, 100, 200], cursors)

    def test_content_job_pauses_on_verification_then_resumes_retryable_failure(self):
        modes = {"verify": "verify", "network": "network"}

        async def history_page(_account_id: str, _cursor: int, _page_size: int):
            return {"articles": [], "total": 0, "next_begin": 0}

        async def content_fetch(_account_id: str, article_id: str):
            mode = modes.get(article_id, "success")
            if mode == "verify":
                raise WechatVerificationRequired("fixture verification")
            if mode == "network":
                raise WechatNetworkUnavailable("fixture network")
            return {"article_id": article_id}

        with tempfile.TemporaryDirectory() as temp:
            manager = WechatJobManager(Path(temp), history_page, content_fetch)
            job = manager.start_content("fixture-account-999db177c23e", ["success", "verify", "network"], background=False)
            paused = manager.run(job["job_id"])
            self.assertEqual("paused", paused["status"])
            self.assertEqual("WECHAT_VERIFICATION_REQUIRED", paused["last_error"]["code"])

            modes["verify"] = "success"
            manager.resume(job["job_id"], background=False)
            mixed = manager.run(job["job_id"])
            self.assertEqual("completed_with_errors", mixed["status"])
            network = next(item for item in mixed["items"] if item["article_id"] == "network")
            self.assertTrue(network["retryable"])
            self.assertTrue(network["next_retry_at"])

            modes["network"] = "success"
            manager.resume(job["job_id"], background=False)
            completed = manager.run(job["job_id"])
            self.assertEqual("completed", completed["status"])
            self.assertTrue(all(item["status"] == "success" for item in completed["items"]))
            self.assertEqual(2, next(item for item in completed["items"] if item["article_id"] == "network")["attempts"])

    def test_cancel_is_persisted_and_same_account_job_is_single_instance(self):
        holder: dict[str, str] = {}

        async def history_page(_account_id: str, _cursor: int, _page_size: int):
            return {"articles": [], "total": 0, "next_begin": 0}

        async def content_fetch(_account_id: str, article_id: str):
            if article_id == "first":
                manager.cancel(holder["job_id"])
            return {}

        with tempfile.TemporaryDirectory() as temp:
            manager = WechatJobManager(Path(temp), history_page, content_fetch)
            job = manager.start_content("fixture-account-999db177c23e", ["first", "second"], background=False)
            holder["job_id"] = job["job_id"]
            with self.assertRaisesRegex(ValueError, "already has an active job"):
                manager.start_content("fixture-account-999db177c23e", ["other"], background=False)
            cancelled = manager.run(job["job_id"])
            self.assertEqual("cancelled", cancelled["status"])
            second = next(item for item in cancelled["items"] if item["article_id"] == "second")
            self.assertEqual("pending", second["status"])


if __name__ == "__main__":
    unittest.main()

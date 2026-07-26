from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from server.collectors.legacy import LegacyWechatCollector
from server.collectors.storage import CollectorStorage
from tests.fixture_backends import WechatFixtureBackend, run_offline


class WechatCollectorTests(unittest.TestCase):
    def make_collector(self, state: str = "success"):
        return LegacyWechatCollector(WechatFixtureBackend(state), CollectorStorage(Path(self.temp.name) / state))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.temp.cleanup()

    def test_normalizes_search_article_content_and_metrics(self):
        collector = self.make_collector()
        accounts = run_offline(collector.search_accounts("Fixture Account"))
        self.assertEqual("fixture-account-5fab5f1d3efa", accounts[0].external_id)
        result = run_offline(collector.collect_account(accounts[0].external_id, 30))
        self.assertEqual("fixture-article-001", result.items[0].external_id)
        fetched = run_offline(collector.fetch_content(result.items[0]))
        self.assertEqual("Fixture article body. No user or platform data is present.", fetched.content_text)
        self.assertEqual("<p>Fixture article body.</p>", fetched.content_html)
        metrics = run_offline(collector.refresh_metrics(accounts[0].external_id))
        self.assertEqual(42, metrics.items[0].metrics["views"])
        self.assertTrue(Path(metrics.raw_snapshot_path).is_file())

    def test_login_status_success_expired_and_verification(self):
        success = self.make_collector("success").auth_status()
        expired = self.make_collector("expired").auth_status()
        verify = self.make_collector("verify").auth_status()
        self.assertTrue(success.authenticated)
        self.assertEqual("expired", expired.status)
        self.assertFalse(expired.authenticated)
        self.assertEqual("verification_required", verify.status)
        self.assertTrue(verify.requires_verification)

    def test_login_transport_error_is_not_reported_as_success(self):
        with self.assertRaisesRegex(RuntimeError, "fixture transport error"):
            self.make_collector("error").auth_status()


if __name__ == "__main__":
    unittest.main()

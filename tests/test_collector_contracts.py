from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.collectors.contracts import Capability, Collector, UnsupportedCapabilityError, public_dict
from server.collectors.douyin import DouyinCollector
from server.collectors.registry import get_collector
from server.collectors.storage import CollectorStorage
from server.collectors.wechat import WechatCollector
from tests.fixture_backends import DouyinFixtureCrawler, WechatFixtureClient, run_offline


class CollectorContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        douyin = DouyinCollector(DouyinFixtureCrawler, CollectorStorage(root / "douyin"), root / "douyin")
        douyin.update_cookie("fixture_session=offline_only; fixture_csrf=not-a-secret", "fixture")
        self.collectors = [douyin, WechatCollector(WechatFixtureClient(), CollectorStorage(root / "wechat"))]

    def tearDown(self):
        self.temp.cleanup()

    def test_both_collectors_implement_protocol_and_health_contract(self):
        for collector in self.collectors:
            with self.subTest(channel=collector.channel):
                self.assertIsInstance(collector, Collector)
                health = collector.health()
                self.assertEqual(collector.channel, health.channel)
                self.assertTrue(health.ok)
                self.assertTrue(health.checked_at)

    def test_both_collectors_return_meaningful_collections_and_raw_snapshots(self):
        for collector in self.collectors:
            with self.subTest(channel=collector.channel):
                result = run_offline(collector.collect_account(f"fixture-{collector.channel}-account", 10))
                self.assertEqual(collector.channel, result.channel)
                self.assertTrue(result.account.external_id)
                self.assertEqual(1, len(result.items))
                self.assertTrue(result.items[0].external_id)
                self.assertTrue(result.items[0].title)
                self.assertTrue(Path(result.raw_snapshot_path).is_file())

    def test_capability_discovery_matches_structured_unsupported_error(self):
        douyin = self.collectors[0]
        self.assertNotIn(Capability.SEARCH_ACCOUNTS, douyin.capabilities)
        with self.assertRaises(UnsupportedCapabilityError) as context:
            run_offline(douyin.search_accounts("fixture"))
        self.assertEqual("UNSUPPORTED_CAPABILITY", context.exception.to_dict()["code"])

    def test_public_contract_serialization_does_not_embed_raw_credentials(self):
        public = public_dict(run_offline(self.collectors[1].collect_account("fixture-account-5fab5f1d3efa", 10)))
        serialized = str(public).lower()
        self.assertNotIn("cookie", serialized)
        self.assertNotIn("token", serialized)
        self.assertNotIn("password", serialized)

    def test_registry_has_one_inline_implementation_per_channel(self):
        self.assertIsInstance(get_collector("douyin"), DouyinCollector)
        self.assertIsInstance(get_collector("wechat"), WechatCollector)
        with self.assertRaises(KeyError):
            get_collector("unknown")


if __name__ == "__main__":
    unittest.main()

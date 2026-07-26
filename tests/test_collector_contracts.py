from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.collectors.contracts import (
    Capability,
    Collector,
    UnsupportedCapabilityError,
    public_dict,
)
from server.collectors.legacy import LegacyDouyinCollector, LegacyWechatCollector
from server.collectors.douyin import DouyinCollector
from server.collectors.registry import collector_mode, get_collector
from server.collectors.storage import CollectorStorage
from server.collectors.wechat import WechatCollector
from tests.fixture_backends import DouyinFixtureBackend, WechatFixtureBackend, WechatFixtureClient, run_offline


class CollectorContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.collectors = [
            LegacyDouyinCollector(DouyinFixtureBackend(), CollectorStorage(root / "douyin")),
            WechatCollector(WechatFixtureClient(), CollectorStorage(root / "wechat")),
        ]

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
        error = context.exception.to_dict()
        self.assertEqual("UNSUPPORTED_CAPABILITY", error["code"])
        self.assertEqual("douyin", error["channel"])
        self.assertEqual("search_accounts", error["capability"])

    def test_public_contract_serialization_does_not_embed_raw_credentials(self):
        public = public_dict(run_offline(self.collectors[1].collect_account("fixture-account-5fab5f1d3efa", 10)))
        serialized = str(public).lower()
        self.assertNotIn("cookie", serialized)
        self.assertNotIn("token", serialized)
        self.assertNotIn("password", serialized)

    def test_registry_uses_channel_phase_defaults_and_allows_legacy_fallback(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual("legacy", collector_mode())
            self.assertEqual("inline", collector_mode(channel="douyin"))
            self.assertIsInstance(get_collector("douyin"), DouyinCollector)
            self.assertIsInstance(get_collector("wechat"), WechatCollector)
            self.assertIsInstance(get_collector("douyin", "legacy"), LegacyDouyinCollector)
            self.assertIsInstance(get_collector("wechat", "inline"), WechatCollector)
            self.assertIsInstance(get_collector("wechat", "legacy"), LegacyWechatCollector)
        with self.assertRaisesRegex(ValueError, "legacy.*inline"):
            collector_mode("unknown")


if __name__ == "__main__":
    unittest.main()

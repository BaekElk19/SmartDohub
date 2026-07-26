from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

from server.collectors.douyin import DouyinCollector
from server.collectors.legacy import LegacyDouyinCollector
from server.collectors.storage import CollectorStorage
from tests.fixture_backends import DouyinFixtureBackend, DouyinFixtureCrawler, run_offline


class DouyinCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.collector = LegacyDouyinCollector(DouyinFixtureBackend(), CollectorStorage(self.temp.name))

    def tearDown(self):
        self.temp.cleanup()

    def test_normalizes_author_post_statistics_and_download_url(self):
        result = run_offline(self.collector.collect_account("https://www.douyin.com/user/fixture", 30))
        item = result.items[0]
        self.assertEqual("fixture-douyin-account", result.account.external_id)
        self.assertEqual("fixture-video-001", item.external_id)
        self.assertEqual(12, item.metrics["likes"])
        self.assertEqual(4, item.metrics["collects"])
        self.assertEqual("https://media.invalid/fixture-video-001.mp4", item.metrics["playback_url"])

    def test_fetch_content_replays_local_detail(self):
        item = run_offline(self.collector.collect_account("fixture", 1)).items[0]
        fetched = run_offline(self.collector.fetch_content(item))
        self.assertEqual("Offline collector fixture", fetched.content_text)
        self.assertTrue(Path(fetched.raw_snapshot_path).is_file())


class InlineDouyinCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.collector = DouyinCollector(
            crawler_factory=DouyinFixtureCrawler,
            storage=CollectorStorage(self.root),
            data_root=self.root,
            legacy_config=self.root / "missing.yaml",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_inline_and_legacy_normalization_parity(self):
        legacy = LegacyDouyinCollector(DouyinFixtureBackend(), CollectorStorage(self.root / "legacy"))
        legacy_result = run_offline(legacy.collect_account("fixture", 30))
        inline_result = run_offline(self.collector.collect_account("fixture", 30))
        self.assertEqual(legacy_result.account.external_id, inline_result.account.external_id)
        self.assertEqual(legacy_result.account.name, inline_result.account.name)
        self.assertEqual(legacy_result.items[0].external_id, inline_result.items[0].external_id)
        self.assertEqual(legacy_result.items[0].title, inline_result.items[0].title)
        for metric in ("likes", "comments", "collects", "shares"):
            self.assertEqual(legacy_result.items[0].metrics[metric], inline_result.items[0].metrics[metric])
        self.assertTrue(Path(inline_result.raw_snapshot_path).is_file())

    def test_legacy_cookie_is_copied_once_without_changing_yaml(self):
        legacy_cookie = "fixture_" * 4 + "=offline"
        legacy_path = self.root / "legacy.yaml"
        legacy_path.write_text(
            "TokenManager:\n  douyin:\n    headers:\n      Cookie: \"" + legacy_cookie + "\"\n",
            encoding="utf-8",
        )
        original = legacy_path.read_bytes()
        collector = DouyinCollector(
            crawler_factory=DouyinFixtureCrawler,
            storage=CollectorStorage(self.root),
            data_root=self.root,
            legacy_config=legacy_path,
            legacy_cookie_reader=lambda _path: legacy_cookie,
        )
        self.assertEqual(legacy_cookie, collector.cookie())
        self.assertEqual(original, legacy_path.read_bytes())
        self.assertEqual(legacy_cookie, collector._read_config()["cookie"])
        self.assertNotIn(legacy_cookie, str(collector.public_cookie_state()))

    def test_inline_package_does_not_import_root_vendor_namespace(self):
        run_offline(self.collector.collect_account("fixture", 1))
        self.assertNotIn("crawlers.douyin.web.web_crawler", sys.modules)
        self.assertTrue(all(not name.startswith("crawlers.") for name in sys.modules))


if __name__ == "__main__":
    unittest.main()

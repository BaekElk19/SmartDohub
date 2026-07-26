from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from server.collectors.douyin import DouyinCollector
from server.collectors.storage import CollectorStorage
from tests.fixture_backends import DouyinFixtureCrawler, run_offline


class DouyinCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.collector = DouyinCollector(
            crawler_factory=DouyinFixtureCrawler,
            storage=CollectorStorage(self.root),
            data_root=self.root,
        )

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
        self.assertTrue(Path(result.raw_snapshot_path).is_file())

    def test_fetch_content_replays_local_detail(self):
        item = run_offline(self.collector.collect_account("fixture", 1)).items[0]
        fetched = run_offline(self.collector.fetch_content(item))
        self.assertEqual("Offline collector fixture", fetched.content_text)
        self.assertTrue(Path(fetched.raw_snapshot_path).is_file())

    def test_cookie_state_is_owned_by_collector_storage(self):
        cookie = "fixture_session=offline_only; fixture_csrf=not-a-secret"
        self.collector.update_cookie(cookie, "fixture")
        self.assertEqual(cookie, self.collector.cookie())
        self.assertNotIn(cookie, str(self.collector.public_cookie_state()))

    def test_package_does_not_import_root_vendor_namespace(self):
        run_offline(self.collector.collect_account("fixture", 1))
        self.assertNotIn("crawlers.douyin.web.web_crawler", sys.modules)
        self.assertTrue(all(not name.startswith("crawlers.") for name in sys.modules))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

from server import service
from server.collectors import runtime
from tests.fixture_backends import run_offline


class WechatInlineRuntimeTests(unittest.TestCase):
    def test_engine_operations_are_in_process(self):
        started = runtime.start_wechat_engine()
        stopped = runtime.stop_wechat_engine()
        self.assertTrue(started["running"])
        self.assertEqual("inline", started["mode"])
        self.assertFalse(started["managed"])
        self.assertIsNone(started["port"])
        self.assertTrue(stopped["running"])

    def test_health_compatibility_path_is_in_process(self):
        health = run_offline(runtime.wechat_api_call("GET", "/api/health"))
        self.assertTrue(health["ok"])
        self.assertEqual("inline", health["mode"])

    def test_backend_metrics_uses_inline_credentials(self):
        with patch.object(
            service.collector_runtime,
            "wechat_credentials",
            side_effect=ValueError("inline credential sentinel"),
        ) as credentials:
            with self.assertRaisesRegex(ValueError, "inline credential sentinel"):
                asyncio.run(service.fetch_wechat_backend_metrics())
        credentials.assert_called_once_with()

    def test_wechat_retro_uses_inline_credentials(self):
        with patch.object(
            service.collector_runtime,
            "wechat_credentials",
            side_effect=ValueError("inline credential sentinel"),
        ) as credentials:
            with self.assertRaisesRegex(ValueError, "inline credential sentinel"):
                service.create_wechat_article_retro_sample("fixture-account-999db177c23e", "fixture-article")
        credentials.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()

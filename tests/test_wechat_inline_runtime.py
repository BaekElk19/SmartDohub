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

    def test_url_less_metric_article_resolves_source_by_msgid(self):
        metric_article = {
            "article_id": "metric-placeholder",
            "url": "",
            "raw": {"aid": "2247483842_1", "source": "mp_backend"},
        }
        payload = {
            "articles": [
                {
                    "aid": "2247483842_1",
                    "title": "Fixture resolved article",
                    "link": "https://mp.weixin.qq.com/s/fixture-resolved-article",
                }
            ]
        }
        with patch.object(service.collector_runtime, "wechat_api_call", return_value=payload) as api_call:
            resolved = asyncio.run(service.resolve_wechat_article_source("fixture-account-999db177c23e", metric_article))
        self.assertIsNotNone(resolved)
        self.assertEqual("https://mp.weixin.qq.com/s/fixture-resolved-article", resolved["url"])
        api_call.assert_called_once_with(
            "GET",
            "/api/public/articles",
            params={"fakeid": "fixture-account-999db177c23e", "begin": 0, "count": 100},
        )

    def test_article_merge_reuses_metric_placeholder_by_msgid(self):
        existing = [
            {
                "article_id": "metric-placeholder",
                "title": "Fixture article",
                "url": "",
                "metrics": {"msgid": "2247483842_1", "read_count": 13},
                "raw": {"aid": "2247483842_1", "source": "mp_backend"},
            }
        ]
        incoming = [
            {
                "article_id": "url-derived-id",
                "title": "Fixture article",
                "url": "https://mp.weixin.qq.com/s/fixture-resolved-article",
                "raw": {"aid": "2247483842_1", "link": "https://mp.weixin.qq.com/s/fixture-resolved-article"},
            }
        ]
        merged = service.merge_wechat_articles(existing, incoming)
        self.assertEqual(1, len(merged))
        self.assertEqual("metric-placeholder", merged[0]["article_id"])
        self.assertEqual("https://mp.weixin.qq.com/s/fixture-resolved-article", merged[0]["url"])
        self.assertEqual(13, merged[0]["metrics"]["read_count"])


if __name__ == "__main__":
    unittest.main()

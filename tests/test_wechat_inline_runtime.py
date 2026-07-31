from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, patch

from server import service
from server.collectors import runtime
from server.collectors.contracts import Account, CollectionResult, SourceItem
from server.collectors.wechat.upstream.core.client import WechatInvalidAccount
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

    def test_article_compatibility_path_preserves_pagination_and_keyword(self):
        calls: list[tuple[str, int, int, str]] = []

        class FixtureCollector:
            async def collect_account(self, account_id: str, limit: int, *, begin: int = 0, keyword: str = ""):
                calls.append((account_id, limit, begin, keyword))
                return CollectionResult(
                    "wechat",
                    Account("wechat", account_id, "Fixture Account"),
                    [SourceItem("wechat", "fixture-article", account_id, title="Fixture", source_url="https://mp.weixin.qq.com/s/fixture", availability="deleted")],
                    "2026-01-02T03:04:05+00:00",
                    "fixture-raw.json",
                    "fixture",
                    {"total": 62, "begin": begin, "count": 1, "keyword": keyword},
                )

        with patch.object(runtime, "_wechat", return_value=FixtureCollector()):
            payload = asyncio.run(
                runtime.wechat_api_call(
                    "GET",
                    "/api/public/articles",
                    params={"fakeid": "fixture-account-999db177c23e", "begin": 20, "count": 40, "keyword": "AI"},
                )
            )

        self.assertEqual([("fixture-account-999db177c23e", 40, 20, "AI")], calls)
        self.assertEqual(62, payload["total"])
        self.assertEqual(20, payload["begin"])
        self.assertEqual("AI", payload["keyword"])
        self.assertEqual("deleted", payload["articles"][0]["availability"])

    def test_backend_metrics_uses_inline_credentials(self):
        with patch.object(
            service.collector_runtime,
            "wechat_credentials",
            side_effect=ValueError("inline credential sentinel"),
        ) as credentials:
            with self.assertRaisesRegex(ValueError, "inline credential sentinel"):
                asyncio.run(service.fetch_wechat_backend_metrics())
        credentials.assert_called_once_with()

    def test_collection_rejects_unverified_fakeid_before_article_request(self):
        search = AsyncMock(
            return_value={"accounts": [{"fakeid": "different-account", "nickname": "Fixture External"}]}
        )
        with tempfile.TemporaryDirectory() as temp, patch.dict(
            service.safe_wechat_account_dir.__globals__,
            {"DATA_ROOT": Path(temp)},
        ), patch.dict(
            service.validate_wechat_collection_account.__globals__,
            {"search_wechat_accounts": search},
        ), patch.object(
            service.collector_runtime,
            "wechat_credentials",
            return_value={"fakeid": "fixture-account-090f1fa678fc", "nickname": "Owned Account"},
        ), patch.object(
            service.collector_runtime,
            "wechat_api_call",
        ) as api_call:
            with self.assertRaises(WechatInvalidAccount):
                asyncio.run(
                    service.collect_wechat_articles(
                        {"fakeid": "invalid-account", "nickname": "Fixture External", "count": 20}
                    )
                )

        search.assert_awaited_once_with("Fixture External")
        api_call.assert_not_awaited()

    def test_collection_accepts_search_verified_external_account(self):
        payload = {
            "articles": [],
            "total": 0,
            "next_begin": 0,
        }
        search = AsyncMock(
            return_value={"accounts": [{"fakeid": "fixture-account-999db177c23e-072c450d7ae5", "nickname": "Fixture External"}]}
        )
        with tempfile.TemporaryDirectory() as temp, patch.dict(
            service.safe_wechat_account_dir.__globals__,
            {"DATA_ROOT": Path(temp)},
        ), patch.dict(
            service.validate_wechat_collection_account.__globals__,
            {"search_wechat_accounts": search},
        ), patch.object(
            service.collector_runtime,
            "wechat_credentials",
            return_value={"fakeid": "fixture-account-090f1fa678fc", "nickname": "Owned Account"},
        ), patch.object(
            service.collector_runtime,
            "wechat_api_call",
            return_value=payload,
        ) as api_call:
            result = asyncio.run(
                service.collect_wechat_articles(
                    {"fakeid": "fixture-account-999db177c23e-072c450d7ae5", "nickname": "Fixture External", "count": 20}
                )
            )

        self.assertEqual("searchbiz", result["account"]["identity_source"])
        self.assertEqual("fixture-account-999db177c23e-072c450d7ae5", result["account"]["identity_validated_fakeid"])
        api_call.assert_awaited_once()

    def test_collection_persists_article_viewability(self):
        fakeid = "fixture-account-090f1fa678fc"
        payload = {
            "articles": [
                {
                    "aid": "2247483945_1",
                    "title": "Unavailable article",
                    "link": "https://mp.weixin.qq.com/s/unavailable",
                    "availability": "deleted",
                }
            ],
            "total": 1,
            "next_begin": 1,
        }
        with tempfile.TemporaryDirectory() as temp, patch.dict(
            service.safe_wechat_account_dir.__globals__,
            {"DATA_ROOT": Path(temp)},
        ), patch.object(
            service.collector_runtime,
            "wechat_credentials",
            return_value={"fakeid": fakeid, "nickname": "Owned Account"},
        ), patch.object(
            service.collector_runtime,
            "wechat_api_call",
            return_value=payload,
        ):
            result = asyncio.run(service.collect_wechat_articles({"fakeid": fakeid, "count": 20}))
            account_dir = service.safe_wechat_account_dir(fakeid)
            stored = json.loads((account_dir / "articles_index.json").read_text(encoding="utf-8"))

        self.assertEqual("deleted", result["articles"][0]["availability"])
        self.assertEqual("deleted", stored[0]["availability"])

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
            "total": 62,
            "articles": [
                {
                    "aid": "2247483842_1",
                    "title": "Fixture resolved article",
                    "link": "https://mp.weixin.qq.com/s/fixture-resolved-article",
                }
            ]
        }
        with patch.object(service.collector_runtime, "wechat_api_call", return_value=payload) as api_call:
            resolved, scanned_count, total_count = asyncio.run(service.resolve_wechat_article_source("fixture-account-999db177c23e", metric_article))
        self.assertIsNotNone(resolved)
        self.assertEqual("https://mp.weixin.qq.com/s/fixture-resolved-article", resolved["url"])
        self.assertEqual(1, scanned_count)
        self.assertEqual(62, total_count)
        api_call.assert_called_once_with(
            "GET",
            "/api/public/articles",
            params={"fakeid": "fixture-account-999db177c23e", "begin": 0, "count": 100},
        )

    def test_resolved_source_is_persisted_when_content_fetch_requires_verification(self):
        fakeid = "fixture-account-999db177c23e"
        article_id = "metric-placeholder"
        metric_article = {
            "article_id": article_id,
            "title": "Fixture article",
            "url": "",
            "content_fetched": False,
            "metrics": {"msgid": "2247483842_1", "read_count": 13},
            "raw": {"aid": "2247483842_1", "source": "mp_backend"},
        }
        published = {
            "total": 62,
            "articles": [
                {
                    "aid": "2247483842_1",
                    "title": "Fixture article",
                    "link": "https://mp.weixin.qq.com/s/fixture-resolved-article",
                }
            ],
        }

        with tempfile.TemporaryDirectory() as temp, patch.dict(
            service.safe_wechat_account_dir.__globals__,
            {"DATA_ROOT": Path(temp)},
        ):
            account_dir = service.safe_wechat_account_dir(fakeid)
            service.write_wechat_account_files(
                account_dir,
                {"fakeid": fakeid, "nickname": "Fixture Account"},
                [metric_article],
                {},
            )
            with patch.object(
                service.collector_runtime,
                "wechat_api_call",
                side_effect=[published, ValueError("WeChat requires verification before fetching this article.")],
            ):
                with self.assertRaisesRegex(ValueError, "requires verification"):
                    asyncio.run(service.fetch_wechat_article_content(fakeid, article_id))

            stored = json.loads((account_dir / "articles_index.json").read_text(encoding="utf-8"))
            self.assertEqual("https://mp.weixin.qq.com/s/fixture-resolved-article", stored[0]["url"])
            self.assertFalse(stored[0]["content_fetched"])
            self.assertEqual(13, stored[0]["metrics"]["read_count"])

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

    def test_resolver_finds_article_after_two_hundred_without_looping(self):
        target = "2247483999_1"
        calls: list[int] = []

        async def api_call(_method, _path, *, params):
            begin = int(params["begin"])
            calls.append(begin)
            articles = [
                {"aid": f"2247483{begin + index:03d}_1", "title": f"Fixture {begin + index}", "link": f"https://mp.weixin.qq.com/s/{begin + index}"}
                for index in range(100)
            ]
            if begin == 200:
                articles[1] = {"aid": target, "title": "Target", "link": "https://mp.weixin.qq.com/s/target"}
            return {"total": 250, "articles": articles, "next_begin": begin + 100}

        article = {"raw": {"aid": target}}
        with patch.object(service.collector_runtime, "wechat_api_call", side_effect=api_call):
            resolved, scanned, total = asyncio.run(service.resolve_wechat_article_source("fixture-account-999db177c23e", article))
        self.assertEqual([0, 100, 200], calls)
        self.assertEqual("https://mp.weixin.qq.com/s/target", resolved["url"])
        self.assertEqual(300, scanned)
        self.assertEqual(300, total)

    def test_resolver_matches_exact_aid_across_multiple_appmsgex_entries(self):
        target = "2247484999_2"
        publish_page = {
            "total_count": 1,
            "publish_list": [
                {
                    "publish_info": json.dumps(
                        {
                            "appmsgex": [
                                {
                                    "aid": "2247484999_1",
                                    "title": "First article",
                                    "link": "https://mp.weixin.qq.com/s/first",
                                },
                                {
                                    "aid": target,
                                    "title": "Target article",
                                    "link": "https://mp.weixin.qq.com/s/target-second",
                                },
                            ]
                        }
                    )
                }
            ],
        }
        payload = {
            "base_resp": {"ret": 0},
            "publish_page": json.dumps(publish_page),
        }
        article = {"raw": {"aid": target}}
        with patch.object(
            service.collector_runtime,
            "wechat_api_call",
            return_value={
                "total": 1,
                "articles": [
                    {
                        "aid": "2247484999_1",
                        "title": "First article",
                        "link": "https://mp.weixin.qq.com/s/first",
                    },
                    {
                        "aid": target,
                        "title": "Target article",
                        "link": "https://mp.weixin.qq.com/s/target-second",
                    },
                ],
                "raw": payload,
            },
        ):
            resolved, scanned, total = asyncio.run(
                service.resolve_wechat_article_source("fixture-account-999db177c23e", article)
            )

        self.assertEqual("https://mp.weixin.qq.com/s/target-second", resolved["url"])
        self.assertEqual(target, service.wechat_metric_msgid(resolved))
        self.assertEqual(2, scanned)
        self.assertEqual(2, total)

    def test_account_snapshot_concurrent_writes_preserve_all_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            account_dir = Path(temp) / "fixture-account-999db177c23e"

            def write(index: int) -> None:
                service.write_wechat_account_files(
                    account_dir,
                    {"fakeid": "fixture-account-999db177c23e", f"meta_{index}": index},
                    [{"article_id": f"article-{index}", "title": f"Article {index}"}],
                    {f"run_{index}": index},
                )

            with ThreadPoolExecutor(max_workers=16) as pool:
                list(pool.map(write, range(100)))

            snapshot = json.loads((account_dir / "account_snapshot.json").read_text(encoding="utf-8"))
            self.assertEqual(100, len(snapshot["articles"]))
            self.assertTrue(all(f"meta_{index}" in snapshot["account"] for index in range(100)))
            self.assertTrue(all(f"run_{index}" in snapshot["run_state"] for index in range(100)))
            self.assertEqual([], list(account_dir.rglob("*.tmp")))

    def test_metrics_and_rich_content_concurrent_writes_preserve_both_semantics(self):
        with tempfile.TemporaryDirectory() as temp:
            account_dir = Path(temp) / "fixture-account-999db177c23e"
            base = {
                "article_id": "fixture-article",
                "title": "Fixture article",
                "url": "https://mp.weixin.qq.com/s/fixture",
                "raw": {"aid": "2247485000_1"},
            }
            metrics_article = {
                **base,
                "content_fetched": False,
                "metrics": {"msgid": "2247485000_1", "views": 42},
            }
            content_article = {
                **base,
                "content_fetched": True,
                "content_path": "articles/fixture/article.md",
                "plain_content_path": "articles/fixture/article.txt",
                "content_fetched_at": "2026-07-28T00:00:00+00:00",
                "content_html": "<p>Fixture body</p>",
                "images": ["https://mmbiz.qpic.cn/fixture.jpg"],
                "audios": [{"url": "https://res.wx.qq.com/voice/fixture"}],
                "media": [
                    {"type": "image", "url": "https://mmbiz.qpic.cn/fixture.jpg"},
                    {"type": "audio", "url": "https://res.wx.qq.com/voice/fixture"},
                ],
            }

            def write(index: int) -> None:
                if index % 2:
                    service.write_wechat_account_files(
                        account_dir,
                        {"fakeid": "fixture-account-999db177c23e"},
                        [metrics_article],
                        {"metrics_generation": index},
                    )
                else:
                    service.write_wechat_account_files(
                        account_dir,
                        {"fakeid": "fixture-account-999db177c23e"},
                        [content_article],
                        {"content_generation": index},
                    )

            with ThreadPoolExecutor(max_workers=16) as pool:
                list(pool.map(write, range(100)))

            snapshot = json.loads((account_dir / "account_snapshot.json").read_text(encoding="utf-8"))
            self.assertEqual(1, len(snapshot["articles"]))
            stored = snapshot["articles"][0]
            self.assertTrue(stored["content_fetched"])
            self.assertEqual(42, stored["metrics"]["views"])
            self.assertEqual(["image", "audio"], [item["type"] for item in stored["media"]])
            self.assertIn("metrics_generation", snapshot["run_state"])
            self.assertIn("content_generation", snapshot["run_state"])
            self.assertEqual([], list(account_dir.rglob("*.tmp")))

    def test_account_snapshot_commit_survives_interrupted_compatibility_write(self):
        with tempfile.TemporaryDirectory() as temp:
            account_dir = Path(temp) / "fixture-account-999db177c23e"
            service.write_wechat_account_files(
                account_dir,
                {"fakeid": "fixture-account-999db177c23e", "generation": 1},
                [{"article_id": "article-1", "title": "Initial"}],
                {"generation": 1},
            )
            committed = (account_dir / "account_snapshot.json").read_text(encoding="utf-8")
            original_write = service.CollectorStorage.write_json

            def interrupted_write(storage, path, payload):
                if Path(path).name == "account_snapshot.json":
                    raise OSError("fixture interruption before commit marker")
                return original_write(storage, path, payload)

            with patch.object(service.CollectorStorage, "write_json", new=interrupted_write):
                with self.assertRaisesRegex(OSError, "before commit marker"):
                    service.write_wechat_account_files(
                        account_dir,
                        {"fakeid": "fixture-account-999db177c23e", "generation": 2},
                        [{"article_id": "article-2", "title": "Interrupted"}],
                        {"generation": 2},
                    )
            self.assertEqual(committed, (account_dir / "account_snapshot.json").read_text(encoding="utf-8"))
            self.assertEqual([], list(account_dir.rglob("*.tmp")))

    def test_rich_media_persists_to_contract_json_markdown_and_account_index(self):
        fakeid = "fixture-account-999db177c23e"
        article_id = "fixture-rich"
        source = {
            "article_id": article_id,
            "title": "Fixture rich article",
            "url": "https://mp.weixin.qq.com/s?__biz=biz&mid=1&idx=1&sn=sn",
            "content_fetched": False,
        }
        detail = {
            "title": "Fixture rich article",
            "content": '<p>Text</p><img src="https://mmbiz.qpic.cn/one.jpg"><p>After</p>',
            "plain_content": "Text\nAfter",
            "content_type": "audio",
            "images": ["https://mmbiz.qpic.cn/one.jpg"],
            "audios": [{"name": "Voice", "url": "https://res.wx.qq.com/voice/getvoice?mediaid=one", "duration": 12}],
            "media": [
                {"type": "image", "url": "https://mmbiz.qpic.cn/one.jpg"},
                {"type": "audio", "name": "Voice", "url": "https://res.wx.qq.com/voice/getvoice?mediaid=one", "duration": 12},
            ],
            "biz": "biz",
            "mid": "1",
            "idx": "1",
            "sn": "sn",
            "identity": "biz:1:1:sn",
        }
        with tempfile.TemporaryDirectory() as temp, patch.dict(
            service.safe_wechat_account_dir.__globals__,
            {"DATA_ROOT": Path(temp)},
        ):
            account_dir = service.safe_wechat_account_dir(fakeid)
            service.write_wechat_account_files(account_dir, {"fakeid": fakeid}, [source], {})
            with patch.object(service.collector_runtime, "wechat_api_call", return_value={"data": detail}):
                result = asyncio.run(service.fetch_wechat_article_content(fakeid, article_id))

            self.assertEqual("audio", result["article"]["content_type"])
            self.assertEqual(["image", "audio"], [item["type"] for item in result["article"]["media"]])
            stored = json.loads((account_dir / "articles_index.json").read_text(encoding="utf-8"))
            self.assertEqual("biz:1:1:sn", stored[0]["identity"])
            article_dir = account_dir / "articles" / article_id
            payload = json.loads((article_dir / "article.json").read_text(encoding="utf-8"))
            self.assertEqual("Voice", payload["detail"]["audios"][0]["name"])
            markdown = (article_dir / "article.md").read_text(encoding="utf-8")
            self.assertIn("## 富媒体正文", markdown)
            self.assertLess(markdown.index("图片 1"), markdown.index("Voice"))


if __name__ == "__main__":
    unittest.main()

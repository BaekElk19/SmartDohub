from __future__ import annotations

import asyncio
import io
import json
import logging
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from server.collectors.contracts import Capability, SourceItem
from server.collectors.storage import CollectorStorage
from server.collectors.wechat import WechatCollector
from server.collectors.wechat.auth import CookieJar, LoginSession, WechatCredentialStore
from server.collectors.wechat.client import WechatClient
from server.collectors.wechat.client import LOGIN_SESSIONS
from server.collectors.wechat.runtime_state import credential_key, wechat_runtime_state
from server.collectors.wechat.runtime_state import WechatRequestPolicy
from server.collectors.wechat.security import REDACTED, redact_structure, redact_text, redact_url
from server.collectors.wechat.upstream.core.client import (
    WechatCoreClient,
    WechatInvalidAccount,
    WechatAuthExpired,
    WechatNetworkUnavailable,
    WechatParseFailed,
    WechatPermanentUnavailable,
    WechatPlatformError,
    WechatPrivacyRestricted,
    WechatRateLimited,
    WechatUpstreamTimeout,
    WechatVerificationRequired,
    parse_publish_page,
)
from server.collectors.wechat.upstream.utils.auth_manager import CredentialRecord
from server.collectors.wechat.upstream.utils.content_processor import extract_content
from server.collectors.wechat.upstream.utils.helpers import extract_article_info
from tests.fixture_backends import WechatFixtureClient, run_offline


class WechatCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        wechat_runtime_state.clear()
        LOGIN_SESSIONS.clear()
        self.temp.cleanup()

    def make_collector(self, state: str = "success"):
        return WechatCollector(WechatFixtureClient(state), CollectorStorage(self.root / state))

    @staticmethod
    def article_fixture(name: str) -> str:
        return (Path(__file__).resolve().parent / "fixtures" / "collectors" / name).read_text(encoding="utf-8")

    def test_normalizes_search_article_and_content(self):
        collector = self.make_collector()
        accounts = run_offline(collector.search_accounts("Fixture Account"))
        self.assertEqual("fixture-account-5fab5f1d3efa", accounts[0].external_id)
        result = run_offline(collector.collect_account(accounts[0].external_id, 30))
        self.assertEqual("fixture-article-001", result.items[0].external_id)
        fetched = run_offline(collector.fetch_content(result.items[0]))
        self.assertEqual("Fixture article body. No user or platform data is present.", fetched.content_text)
        self.assertEqual("<p>Fixture article body.</p>", fetched.content_html)
        self.assertTrue(Path(fetched.raw_snapshot_path).is_file())

    def test_login_status_success_expired_and_verification(self):
        success = self.make_collector("success").auth_status()
        expired = self.make_collector("expired").auth_status()
        verify = self.make_collector("verify").auth_status()
        self.assertTrue(success.authenticated)
        self.assertEqual("expired", expired.status)
        self.assertFalse(expired.authenticated)
        self.assertEqual("verification_required", verify.status)
        self.assertTrue(verify.requires_verification)

    def test_transport_platform_and_network_errors_are_not_success(self):
        with self.assertRaisesRegex(RuntimeError, "fixture transport error"):
            self.make_collector("transport_error").auth_status()
        with self.assertRaisesRegex(RuntimeError, "fixture network error"):
            run_offline(self.make_collector("network_error").search_accounts("Fixture"))
        with self.assertRaisesRegex(RuntimeError, "ret=200002"):
            run_offline(self.make_collector("platform_error").search_accounts("Fixture"))

    def test_inline_metrics_are_normalized(self):
        collector = self.make_collector()
        self.assertIn(Capability.REFRESH_METRICS, collector.capabilities)
        metrics = run_offline(collector.refresh_metrics("fixture-account-5fab5f1d3efa"))
        self.assertEqual(42, metrics.items[0].metrics["views"])

    def test_credentials_round_trip_in_collector_storage(self):
        root = self.root / "collectors"
        store = WechatCredentialStore(root=root, storage=CollectorStorage(root))
        from server.collectors.wechat.auth import WechatCredentials

        store.save(WechatCredentials("fixture-query-76f1310fe76c-not-a-secret", "fixture_session=offline_only", "fixture-account-5fab5f1d3efa", "Fixture Account", 4102444800000), "fixture")
        credentials = store.load()
        self.assertTrue(credentials.configured)
        self.assertTrue(store.path.is_file())
        public = str(store.public_state()).lower()
        self.assertNotIn("fixture-query-76f1310fe76c", public)
        self.assertNotIn("offline_only", public)

    def test_cookie_jar_and_login_session_never_expose_values(self):
        jar = CookieJar.from_header("session=fixture; csrf=offline")
        session = LoginSession(cookies=jar)
        session.transition("scanned", ["ticket=value; Path=/; HttpOnly"])
        public = str(session.public_state()).lower()
        self.assertEqual(3, session.public_state()["cookie_count"])
        self.assertNotIn("fixture", public)
        self.assertNotIn("offline", public)
        self.assertNotIn("ticket", public)

    def test_direct_login_flow_persists_credentials_without_public_secrets(self):
        def handler(request: httpx.Request) -> httpx.Response:
            action = request.url.params.get("action")
            if request.url.path.endswith("/bizlogin") and action == "startlogin":
                return httpx.Response(200, json={"base_resp": {"ret": 0}}, headers={"set-cookie": "session=fixture; Path=/; HttpOnly"})
            if request.url.path.endswith("/scanloginqrcode") and action == "getqrcode":
                return httpx.Response(200, content=b"\x89PNG\r\n\x1a\nfixture", headers={"content-type": "image/png"})
            if request.url.path.endswith("/scanloginqrcode") and action == "ask":
                return httpx.Response(200, json={"base_resp": {"ret": 0}, "status": 1})
            if request.url.path.endswith("/bizlogin") and action == "login":
                return httpx.Response(200, json={"base_resp": {"ret": 0}, "redirect_url": "/cgi-bin/home?t=home/index&token=fixture-query-76f1310fe76c"}, headers={"set-cookie": "auth=offline; Path=/; HttpOnly"})
            if request.url.path.endswith("/cgi-bin/home"):
                return httpx.Response(200, text='nick_name: "Fixture Account"')
            if request.url.path.endswith("/cgi-bin/searchbiz"):
                return httpx.Response(200, json={"base_resp": {"ret": 0}, "list": [{"fakeid": "fixture-account-5fab5f1d3efa", "nickname": "Fixture Account"}]})
            return httpx.Response(404)

        root = self.root / "login-collectors"
        store = WechatCredentialStore(root=root, storage=CollectorStorage(root))
        transport = httpx.MockTransport(handler)
        client = WechatClient(credentials=store, login_client_factory=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs))
        session = asyncio.run(client.login_request("POST", "/api/login/session/session-1"))
        self.assertEqual(200, session.status_code)
        qr = asyncio.run(client.login_request("GET", "/api/login/getqrcode", params={"session_id": "session-1"}))
        self.assertEqual("image/png", qr.headers["content-type"])
        scan = asyncio.run(client.login_request("GET", "/api/login/scan", params={"session_id": "session-1"}))
        self.assertEqual(1, scan.json()["status"])
        login = asyncio.run(client.login_request("POST", "/api/login/bizlogin", json_body={"session_id": "session-1"}))
        self.assertTrue(login.json()["success"])
        self.assertNotIn("token", login.text.lower())
        saved = store.load()
        self.assertTrue(saved.configured)
        self.assertEqual("Fixture Account", saved.nickname)

    def test_article_list_paginates_past_wechat_twenty_item_page_cap(self):
        requests: list[tuple[int, int, str]] = []
        total_count = 62

        def handler(request: httpx.Request) -> httpx.Response:
            begin = int(request.url.params.get("begin") or 0)
            count = int(request.url.params.get("count") or 0)
            query = str(request.url.params.get("query") or "")
            requests.append((begin, count, query))
            publish_list = []
            for index in range(begin, min(begin + min(count, 20), total_count)):
                aid = f"224748{3800 + index}_1"
                publish_list.append(
                    {
                        "publish_info": json.dumps(
                            {
                                "appmsgex": [
                                    {
                                        "aid": aid,
                                        "title": f"Fixture article {index}",
                                        "link": f"https://mp.weixin.qq.com/s/fixture-{index}",
                                        "update_time": 4102444800 - index,
                                    }
                                ]
                            }
                        )
                    }
                )
            return httpx.Response(
                200,
                json={
                    "base_resp": {"ret": 0},
                    "publish_page": json.dumps({"total_count": total_count, "publish_list": publish_list}),
                },
            )

        transport = httpx.MockTransport(handler)
        credentials = CredentialRecord("fixture-query-76f1310fe76c", "session=fixture", expire_time=4102444800000)
        client = WechatCoreClient(
            credentials,
            client_factory=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs),
        )
        result = asyncio.run(client.list_articles("fixture-account-999db177c23e", 100))

        self.assertEqual(62, len(result["articles"]))
        self.assertEqual(62, result["total"])
        self.assertEqual([0, 20, 40, 60], [begin for begin, _count, _query in requests])
        self.assertEqual("2247483842_1", result["articles"][42]["aid"])

    def test_publish_page_keeps_all_appmsgex_entries_for_exact_aid_matching(self):
        payload = {
            "base_resp": {"ret": 0},
            "publish_page": json.dumps(
                {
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
                                            "aid": "2247484999_2",
                                            "title": "Second article",
                                            "link": "https://mp.weixin.qq.com/s/second",
                                        },
                                    ]
                                }
                            )
                        }
                    ],
                }
            ),
        }

        articles = parse_publish_page(payload)

        self.assertEqual(["2247484999_1", "2247484999_2"], [item["aid"] for item in articles])
        self.assertEqual("https://mp.weixin.qq.com/s/second", articles[1]["link"])

    def test_publish_page_preserves_article_viewability(self):
        payload = {
            "base_resp": {"ret": 0},
            "publish_page": json.dumps(
                {
                    "publish_list": [
                        {
                            "publish_info": json.dumps(
                                {
                                    "publish_info": {"publish_status": 200},
                                    "appmsgex": [
                                        {
                                            "aid": "2247483947_1",
                                            "title": "Visible article",
                                            "link": "https://mp.weixin.qq.com/s/visible",
                                            "is_deleted": False,
                                            "ban_flag": 0,
                                        },
                                        {
                                            "aid": "2247483945_1",
                                            "title": "Unavailable article",
                                            "link": "https://mp.weixin.qq.com/s/unavailable",
                                            "is_deleted": True,
                                            "ban_flag": 0,
                                        },
                                        {
                                            "aid": "2247483943_1",
                                            "title": "Restricted article",
                                            "link": "https://mp.weixin.qq.com/s/restricted",
                                            "is_deleted": True,
                                            "ban_flag": 1,
                                        },
                                    ],
                                }
                            )
                        }
                    ]
                }
            ),
        }

        articles = parse_publish_page(payload)

        self.assertEqual(["available", "deleted", "violated"], [item["availability"] for item in articles])
        self.assertFalse(articles[0]["is_deleted"])
        self.assertTrue(articles[1]["is_deleted"])
        self.assertEqual(1, articles[2]["ban_flag"])
        self.assertEqual(200, articles[0]["publish_status"])

    def test_public_article_fetch_does_not_send_admin_credentials_or_false_positive_verification(self):
        html = """
            <html>
              <head><meta property="og:title" content="Fixture article"></head>
              <body>
                <div id="js_content"><p>Fixture article body.</p></div>
                <script>const verify = "normal page script marker";</script>
              </body>
            </html>
        """
        credentials = CredentialRecord("fixture-query-76f1310fe76c", "session=fixture", expire_time=4102444800000)
        client = WechatCoreClient(credentials)

        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(return_value=html),
        ) as fetch:
            result = asyncio.run(client.fetch_article("https://mp.weixin.qq.com/s/fixture"))

        fetch.assert_awaited_once_with("https://mp.weixin.qq.com/s/fixture", timeout=30)
        self.assertIn("Fixture article body.", result["plain_text"])
        self.assertEqual("public", result["fetch_mode"])

    def test_public_article_fetch_does_not_require_login(self):
        client = WechatCoreClient(CredentialRecord())
        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(return_value=self.article_fixture("wechat_article_public.html")),
        ) as fetch:
            result = asyncio.run(client.fetch_article("https://mp.weixin.qq.com/s/public"))
        fetch.assert_awaited_once_with("https://mp.weixin.qq.com/s/public", timeout=30)
        self.assertEqual("public", result["access_scope"])

    def test_owned_article_fetch_requires_exact_fakeid_and_sends_credentials(self):
        credentials = CredentialRecord(
            "SENTINEL_TOKEN_STAGE1",
            "session=SENTINEL_COOKIE_STAGE1",
            fakeid="fixture-account-090f1fa678fc",
            expire_time=4102444800000,
        )
        client = WechatCoreClient(credentials)
        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(return_value=self.article_fixture("wechat_article_owned.html")),
        ) as fetch:
            result = asyncio.run(client.fetch_article(
                "https://mp.weixin.qq.com/s/owned",
                access_scope="owned_authenticated",
                account_id="fixture-account-090f1fa678fc",
            ))
        fetch.assert_awaited_once_with(
            "https://mp.weixin.qq.com/s/owned",
            timeout=30,
            wechat_token="SENTINEL_TOKEN_STAGE1",
            wechat_cookie="session=SENTINEL_COOKIE_STAGE1",
        )
        self.assertEqual("owned_authenticated", result["fetch_mode"])

        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(),
        ) as rejected_fetch:
            with self.assertRaises(WechatInvalidAccount):
                asyncio.run(client.fetch_article(
                    "https://mp.weixin.qq.com/s/external",
                    access_scope="owned_authenticated",
                    account_id="fixture-account-999db177c23e-072c450d7ae5",
                ))
        rejected_fetch.assert_not_awaited()

    def test_article_unavailable_fixtures_have_stable_structured_states(self):
        fixtures = [
            ("wechat_article_privacy.html", WechatPrivacyRestricted, "privacy_restricted"),
            ("wechat_article_verification.html", WechatVerificationRequired, "verification_required"),
            ("wechat_article_deleted.html", WechatPermanentUnavailable, "deleted"),
        ]
        client = WechatCoreClient(CredentialRecord())
        for fixture, error_type, availability in fixtures:
            with self.subTest(fixture=fixture), patch(
                "server.collectors.wechat.upstream.core.client.fetch_article_content",
                new=AsyncMock(return_value=self.article_fixture(fixture)),
            ):
                with self.assertRaises(error_type) as caught:
                    asyncio.run(client.fetch_article("https://mp.weixin.qq.com/s/fixture"))
                self.assertEqual(availability, caught.exception.detail["availability"])
                self.assertIn("retryable", caught.exception.detail)

    def test_rate_limit_error_is_structured_and_does_not_echo_request_secret(self):
        sentinel = "SENTINEL_QUERY_TOKEN_STAGE1"

        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, headers={"retry-after": "7"})

        client = WechatCoreClient(
            CredentialRecord(sentinel, "session=SENTINEL_COOKIE_STAGE1", expire_time=4102444800000),
            client_factory=lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs),
        )
        with self.assertRaises(WechatRateLimited) as caught:
            asyncio.run(client.search_accounts("fixture"))
        payload = json.dumps(caught.exception.to_dict(), ensure_ascii=False)
        self.assertEqual(429, caught.exception.status)
        self.assertEqual(7, caught.exception.detail["retry_after"])
        self.assertNotIn(sentinel, payload)

    def test_secret_redaction_covers_urls_logs_and_raw_snapshots(self):
        token = "SENTINEL_TOKEN_STAGE1"
        cookie = "session=SENTINEL_COOKIE_STAGE1"
        url = f"https://mp.weixin.qq.com/cgi-bin/test?token=fixture-query-19f05f7c0222&query=ok"
        self.assertNotIn(token, redact_url(url))
        self.assertIn(REDACTED, redact_text(f"request={url} Cookie: {cookie}", [token, cookie]))
        self.assertNotIn(token, json.dumps(redact_structure({"url": url, "cookie": cookie}), ensure_ascii=False))

        class SentinelClient:
            async def fetch_content(self, source_url: str, **_kwargs):
                return {
                    "detail": {"title": "Fixture", "content": "<p>Fixture</p>", "plain_content": "Fixture"},
                    "raw_html": f"<p>fixture-query-19f05f7c0222 {cookie}</p>",
                    "debug_url": url,
                    "access_scope": "owned_authenticated",
                    "fetch_mode": "owned_authenticated",
                }

            def secret_values(self):
                return token, cookie

        collector = WechatCollector(SentinelClient(), CollectorStorage(self.root / "sentinel"))
        item = SourceItem(
            channel="wechat",
            external_id="fixture",
            account_id="fixture-account-090f1fa678fc",
            source_url="https://mp.weixin.qq.com/s/fixture",
            access_scope="owned_authenticated",
        )
        fetched = asyncio.run(collector.fetch_content(item))
        snapshot = Path(fetched.raw_snapshot_path).read_text(encoding="utf-8")
        self.assertNotIn(token, snapshot)
        self.assertNotIn(cookie, snapshot)

        stderr = io.StringIO()
        logger = logging.getLogger("wechat-secret-fixture")
        handler = logging.StreamHandler(stderr)
        logger.addHandler(handler)
        try:
            with redirect_stderr(stderr):
                logger.error("%s", redact_text(f"failed {url} Cookie: {cookie}", [token, cookie]))
        finally:
            logger.removeHandler(handler)
        output = stderr.getvalue()
        self.assertNotIn(token, output)
        self.assertNotIn(cookie, output)

    def test_verification_pauses_owned_requests_until_runtime_is_cleared(self):
        credentials = CredentialRecord("fixture-query-76f1310fe76c", "session=fixture", fakeid="fixture-account-090f1fa678fc", expire_time=4102444800000)
        client = WechatCoreClient(credentials)
        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(return_value=self.article_fixture("wechat_article_verification.html")),
        ):
            with self.assertRaises(WechatVerificationRequired):
                asyncio.run(client.fetch_article(
                    "https://mp.weixin.qq.com/s/owned",
                    access_scope="owned_authenticated",
                    account_id="fixture-account-090f1fa678fc",
                ))
        state = wechat_runtime_state.snapshot(credential_key("fixture-account-090f1fa678fc", "fixture-query-76f1310fe76c"))
        self.assertTrue(state["verification_required_at"])

        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(return_value=self.article_fixture("wechat_article_owned.html")),
        ) as fetch:
            with self.assertRaises(WechatVerificationRequired):
                asyncio.run(client.fetch_article(
                    "https://mp.weixin.qq.com/s/owned",
                    access_scope="owned_authenticated",
                    account_id="fixture-account-090f1fa678fc",
                ))
        fetch.assert_not_awaited()

    def test_logout_clears_credentials_login_sessions_and_runtime_state(self):
        root = self.root / "logout-collectors"
        store = WechatCredentialStore(root=root, storage=CollectorStorage(root))
        from server.collectors.wechat.auth import WechatCredentials

        store.save(WechatCredentials("fixture-query-76f1310fe76c", "session=fixture", "fixture-account-090f1fa678fc", "Fixture", 4102444800000))
        key = credential_key("fixture-account-090f1fa678fc", "fixture-query-76f1310fe76c")
        wechat_runtime_state.record_error(key, "WECHAT_VERIFICATION_REQUIRED")
        client = WechatClient(credentials=store)
        asyncio.run(client.login_request("POST", "/api/login/logout"))
        self.assertFalse(store.load().configured)
        self.assertEqual({}, wechat_runtime_state.snapshot(key))
        self.assertEqual({}, LOGIN_SESSIONS)

    def test_legacy_credentials_migrate_once_without_mutating_source(self):
        data_root = self.root / "data"
        collector_root = data_root / "collectors"
        legacy = data_root / "wechat_sidecar" / "wechat-download-api" / "data" / ".credentials.json"
        legacy.parent.mkdir(parents=True)
        legacy.write_text(json.dumps({
            "token": "fixture-legacy-token",
            "cookie": "session=fixture-legacy-cookie",
            "fakeid": "fixture-owned",
            "nickname": "Fixture",
            "expire_time": 4102444800000,
        }), encoding="utf-8")
        before = legacy.read_bytes()
        store = WechatCredentialStore(root=collector_root, storage=CollectorStorage(collector_root))
        migrated = store.load()
        self.assertEqual("fixture-owned", migrated.fakeid)
        self.assertEqual(before, legacy.read_bytes())
        stored_payload = json.loads(store.path.read_text(encoding="utf-8"))
        self.assertEqual("legacy-sidecar", stored_payload["source"])
        self.assertTrue(stored_payload["migration_source_sha256"])

        legacy.write_text("{}", encoding="utf-8")
        self.assertEqual("fixture-owned", store.load().fakeid)

    def test_qr_response_is_validated_and_expired_server_session_is_rejected(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/bizlogin"):
                return httpx.Response(200, json={"base_resp": {"ret": 0}})
            return httpx.Response(200, text="not-an-image", headers={"content-type": "text/html"})

        client = WechatClient(login_client_factory=lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs))
        asyncio.run(client.login_request("POST", "/api/login/session/session-qr"))
        with self.assertRaises(WechatPlatformError):
            asyncio.run(client.login_request("GET", "/api/login/getqrcode", params={"session_id": "session-qr"}))
        LOGIN_SESSIONS["session-qr"].created_monotonic -= 301
        with self.assertRaisesRegex(ValueError, "已过期"):
            asyncio.run(client.login_request("GET", "/api/login/getqrcode", params={"session_id": "session-qr"}))

    def test_structured_error_matrix_has_stable_status_and_recovery_fields(self):
        cases = [
            (WechatAuthExpired("expired"), "WECHAT_AUTH_REQUIRED", 401, "auth_required", False),
            (WechatInvalidAccount("invalid"), "WECHAT_INVALID_ACCOUNT", 422, "invalid_account", False),
            (WechatUpstreamTimeout("timeout"), "WECHAT_UPSTREAM_TIMEOUT", 504, "network_failed", True),
            (WechatNetworkUnavailable("network"), "WECHAT_NETWORK_UNAVAILABLE", 503, "network_failed", True),
            (WechatParseFailed("parse"), "WECHAT_PARSE_FAILED", 422, "parse_failed", False),
        ]
        for error, code, status, availability, retryable in cases:
            with self.subTest(code=code):
                payload = error.to_dict()
                self.assertEqual(code, payload["code"])
                self.assertEqual(status, error.status)
                self.assertEqual(availability, payload["detail"]["availability"])
                self.assertEqual(retryable, payload["detail"]["retryable"])

    def test_request_policy_retries_429_and_5xx_with_bounded_request_count(self):
        class FixtureClient:
            def __init__(self):
                self.responses = [httpx.Response(500), httpx.Response(429), httpx.Response(200)]
                self.calls = 0

            async def request(self, _method, _url, **_kwargs):
                response = self.responses[self.calls]
                self.calls += 1
                return response

        client = FixtureClient()
        policy = WechatRequestPolicy()
        with patch.dict("os.environ", {"SMARTDOHUB_WECHAT_MIN_INTERVAL": "0"}), patch(
            "server.collectors.wechat.runtime_state.asyncio.sleep",
            new=AsyncMock(),
        ) as sleep:
            response = asyncio.run(policy.request(client, "GET", "https://fixture.invalid", retries=2))
        self.assertEqual(200, response.status_code)
        self.assertEqual(3, client.calls)
        self.assertEqual(2, sleep.await_count)

    def test_transport_timeout_maps_to_retryable_structured_error_without_secret(self):
        sentinel = "SENTINEL_TIMEOUT_TOKEN_STAGE4"

        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("fixture timeout", request=request)

        client = WechatCoreClient(
            CredentialRecord(
                sentinel,
                "session=SENTINEL_TIMEOUT_COOKIE_STAGE4",
                fakeid="fixture-account-999db177c23e",
                expire_time=4102444800000,
            ),
            client_factory=lambda **kwargs: httpx.AsyncClient(
                transport=httpx.MockTransport(handler),
                **kwargs,
            ),
        )
        with self.assertRaises(WechatUpstreamTimeout) as caught:
            asyncio.run(client.search_accounts("fixture"))

        payload = json.dumps(caught.exception.to_dict(), ensure_ascii=False)
        self.assertEqual(504, caught.exception.status)
        self.assertTrue(caught.exception.detail["retryable"])
        self.assertNotIn(sentinel, payload)

    def test_rich_media_fixtures_cover_standard_type7_type8_type10_and_mpvoice(self):
        cases = [
            ("wechat_article_pure_images.html", "article", 2, 0),
            ("wechat_article_type7.html", "audio_share", 1, 0),
            ("wechat_article_type8.html", "image_text", 2, 0),
            ("wechat_article_type10.html", "short", 1, 0),
            ("wechat_article_mpvoice.html", "audio", 2, 1),
        ]
        for fixture, content_type, image_count, audio_count in cases:
            with self.subTest(fixture=fixture):
                html = self.article_fixture(fixture)
                detail = extract_article_info(html)
                self.assertEqual(content_type, detail["content_type"])
                self.assertEqual(image_count, len(detail["images"]))
                self.assertEqual(audio_count, len(detail["audios"]))
                self.assertTrue(extract_content(html))
        mpvoice = extract_article_info(self.article_fixture("wechat_article_mpvoice.html"))
        self.assertEqual(["image", "audio", "image"], [item["type"] for item in mpvoice["media"]])

    def test_article_identity_fields_are_parsed_from_long_url(self):
        client = WechatCoreClient(CredentialRecord())
        url = "https://mp.weixin.qq.com/s?__biz=fixture-biz&mid=123&idx=2&sn=fixture-sn"
        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(return_value=self.article_fixture("wechat_article_public.html")),
        ):
            result = asyncio.run(client.fetch_article(url))
        self.assertEqual("fixture-biz", result["detail"]["biz"])
        self.assertEqual("123", result["detail"]["mid"])
        self.assertEqual("2", result["detail"]["idx"])
        self.assertEqual("fixture-sn", result["detail"]["sn"])

        with patch(
            "server.collectors.wechat.upstream.core.client.fetch_article_content",
            new=AsyncMock(return_value=self.article_fixture("wechat_article_short_identity.html")),
        ):
            short = asyncio.run(client.fetch_article("https://mp.weixin.qq.com/s/fixture-short"))
        self.assertEqual("fixture-short-biz:987:3:fixture-short-sn", short["detail"]["identity"])


if __name__ == "__main__":
    unittest.main()

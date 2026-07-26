from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import httpx

from server.collectors.contracts import Capability
from server.collectors.storage import CollectorStorage
from server.collectors.wechat import WechatCollector
from server.collectors.wechat.auth import CookieJar, LoginSession, WechatCredentialStore
from server.collectors.wechat.client import WechatClient
from tests.fixture_backends import WechatFixtureClient, run_offline


class WechatCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def make_collector(self, state: str = "success"):
        return WechatCollector(WechatFixtureClient(state), CollectorStorage(self.root / state))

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

    def test_legacy_credentials_copy_once_without_modifying_source(self):
        legacy = self.root / "legacy" / ".credentials.json"
        legacy.parent.mkdir(parents=True)
        original = json.dumps(
            {
                "token": "fixture-query-76f1310fe76c-not-a-secret",
                "cookie": "fixture_session=offline_only",
                "fakeid": "fixture-account-5fab5f1d3efa",
                "nickname": "Fixture Account",
                "expire_time": 4102444800000,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        legacy.write_bytes(original)
        root = self.root / "collectors"
        store = WechatCredentialStore(root=root, storage=CollectorStorage(root), legacy_json=legacy, legacy_env=self.root / "missing.env")
        credentials = store.load()
        self.assertTrue(credentials.configured)
        self.assertEqual(original, legacy.read_bytes())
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
        store = WechatCredentialStore(root=root, storage=CollectorStorage(root), legacy_json=self.root / "missing.json", legacy_env=self.root / "missing.env")
        transport = httpx.MockTransport(handler)
        client = WechatClient(credentials=store, login_client_factory=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs))
        session = asyncio.run(client.login_request("POST", "/api/login/session/session-1"))
        self.assertEqual(200, session.status_code)
        qr = asyncio.run(client.login_request("GET", "/api/login/getqrcode", cookie_header="session=fixture"))
        self.assertEqual("image/png", qr.headers["content-type"])
        scan = asyncio.run(client.login_request("GET", "/api/login/scan", cookie_header="session=fixture"))
        self.assertEqual(1, scan.json()["status"])
        login = asyncio.run(client.login_request("POST", "/api/login/bizlogin", cookie_header="session=fixture"))
        self.assertTrue(login.json()["success"])
        self.assertNotIn("token", login.text.lower())
        saved = store.load()
        self.assertTrue(saved.configured)
        self.assertEqual("Fixture Account", saved.nickname)


if __name__ == "__main__":
    unittest.main()

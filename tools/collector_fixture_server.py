#!/usr/bin/env python
"""Fixture-only HTTP surface used by collector contract smoke tests."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.collectors.contracts import public_dict
from server.collectors.legacy import LegacyDouyinCollector, LegacyWechatCollector
from server.collectors.storage import CollectorStorage
from server.collectors.wechat import WechatCollector
from tests.fixture_backends import DouyinFixtureBackend, WechatFixtureBackend, WechatFixtureClient


class FixtureHandler(BaseHTTPRequestHandler):
    douyin: LegacyDouyinCollector
    wechat: object
    wechat_mode = "fixture"

    def log_message(self, format: str, *args) -> None:
        return

    def send_json(self, payload, status: int = 200) -> None:
        body = json.dumps(public_dict(payload), ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/wechat/engine/status":
            self.send_json({"running": True, "managed": False, "mode": self.wechat_mode, "pid": None, "port": None})
            return
        if parsed.path == "/api/wechat/search":
            query = (parse_qs(parsed.query).get("query") or [""])[0]
            accounts = asyncio.run(self.wechat.search_accounts(query))
            self.send_json({"query": query, "accounts": accounts, "fixture": True})
            return
        self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        body = self.read_json()
        if parsed.path == "/api/collect":
            result = asyncio.run(self.douyin.collect_account(str(body.get("input") or "fixture"), int(body.get("limit") or 30)))
            self.send_json(result)
            return
        if parsed.path == "/api/wechat/accounts/collect":
            result = asyncio.run(self.wechat.collect_account(str(body.get("fakeid") or "fixture-account-5fab5f1d3efa"), int(body.get("limit") or 30)))
            self.send_json(result, 201)
            return
        prefix = "/api/wechat/accounts/"
        if parsed.path.startswith(prefix) and parsed.path.endswith("/fetch"):
            parts = parsed.path[len(prefix):].split("/")
            account_id, article_id = unquote(parts[0]), unquote(parts[2])
            collected = asyncio.run(self.wechat.collect_account(account_id, 30))
            item = next(item for item in collected.items if item.external_id == article_id)
            self.send_json(asyncio.run(self.wechat.fetch_content(item)))
            return
        if parsed.path.startswith(prefix) and parsed.path.endswith("/metrics/refresh"):
            account_id = unquote(parsed.path[len(prefix):].split("/", 1)[0])
            self.send_json(asyncio.run(self.wechat.refresh_metrics(account_id)))
            return
        self.send_json({"error": "Not found"}, 404)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ready", type=Path, required=True)
    parser.add_argument("--storage", type=Path, required=True)
    parser.add_argument("--wechat-inline-core", action="store_true")
    args = parser.parse_args()
    storage = CollectorStorage(args.storage)
    FixtureHandler.douyin = LegacyDouyinCollector(DouyinFixtureBackend(), storage)
    if args.wechat_inline_core:
        FixtureHandler.wechat = WechatCollector(WechatFixtureClient(), storage)
        FixtureHandler.wechat_mode = "fixture-inline"
    else:
        FixtureHandler.wechat = LegacyWechatCollector(WechatFixtureBackend(), storage)
        FixtureHandler.wechat_mode = "fixture"
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    args.ready.write_text(str(server.server_port), encoding="utf-8")
    server.serve_forever()


if __name__ == "__main__":
    main()

from __future__ import annotations

import unittest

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


if __name__ == "__main__":
    unittest.main()

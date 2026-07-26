from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from server import service
from tests.fixture_backends import run_offline


class WechatInlineRuntimeTests(unittest.TestCase):
    def test_engine_compatibility_operations_never_start_or_stop_sidecar(self):
        with patch.dict(os.environ, {"SMARTDOHUB_COLLECTOR_MODE": "inline"}, clear=False):
            with (
                patch.object(service, "ensure_wechat_sidecar_env", side_effect=AssertionError("sidecar setup called")),
                patch.object(service.subprocess, "Popen", side_effect=AssertionError("sidecar process started")),
                patch.object(service.subprocess, "run", side_effect=AssertionError("sidecar process stopped")),
                patch.object(service, "write_wechat_sidecar_state", side_effect=AssertionError("legacy state changed")),
            ):
                started = service.start_wechat_sidecar()
                stopped = service.stop_wechat_sidecar()
            self.assertTrue(started["running"])
            self.assertEqual("inline", started["mode"])
            self.assertFalse(started["managed"])
            self.assertIsNone(started["port"])
            self.assertTrue(stopped["running"])

    def test_inline_health_compatibility_path_is_in_process(self):
        with patch.dict(os.environ, {"SMARTDOHUB_COLLECTOR_MODE": "inline"}, clear=False):
            health = run_offline(service.call_wechat_api("GET", "/api/health"))
        self.assertTrue(health["ok"])
        self.assertEqual("inline", health["mode"])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import concurrent.futures
import json
import tempfile
import unittest
from pathlib import Path

from server.collectors.storage import CollectorStorage


class CollectorStorageTests(unittest.TestCase):
    def test_atomic_locked_writes_always_leave_valid_json(self):
        with tempfile.TemporaryDirectory() as temp:
            storage = CollectorStorage(temp)
            target = Path(temp) / "state.json"
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda value: storage.write_json(target, {"value": value}), range(40)))
            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertIn(payload["value"], range(40))
            self.assertEqual([], list(Path(temp).glob("*.tmp")))

    def test_rejects_path_outside_storage_root(self):
        with tempfile.TemporaryDirectory() as temp:
            storage = CollectorStorage(Path(temp) / "root")
            with self.assertRaisesRegex(ValueError, "escapes"):
                storage.write_json(Path(temp) / "outside.json", {})


if __name__ == "__main__":
    unittest.main()

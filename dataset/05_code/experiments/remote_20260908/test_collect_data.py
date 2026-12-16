"""Offline checks for acquisition lineage and immutable read-attempt identities."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import collect_data as m


class AcquisitionTests(unittest.TestCase):
    def collector(self, root):
        obj = object.__new__(m.Collector)
        obj.root = root
        obj.token = "test-only-secret"
        obj.wait_slot = lambda: None
        return obj

    def test_cache_rechecks_raw_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            obj = self.collector(root)
            raw = b'{"code":0,"data":{"fields":["x"],"items":[[7]]}}'
            (root / "raw/demo").mkdir(parents=True)
            (root / "raw/demo/request.attempt1.json").write_bytes(raw)
            spec = ("example", "demo", {"day": "20240101"}, "x")
            obj.save_clean("example", {"api": "demo", "params": spec[2], "fields": "x", "status": "SUCCESS",
                "rows": [{"x": 7}], "parents": [{"request_id": "request", "raw_name": "request.attempt1.json", "sha256": m.sha(raw)}]})
            self.assertEqual(obj.fetch_table(spec)["status"], "SUCCESS")
            (root / "raw/demo/request.attempt1.json").write_bytes(b"changed")
            self.assertEqual(obj.fetch_table(spec)["error_type"], "ValueError")

    def test_network_errors_have_distinct_bounded_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = self.collector(Path(tmp))
            with patch.object(m.urllib.request, "urlopen", side_effect=TimeoutError):
                for attempt in range(3):
                    with self.assertRaises(TimeoutError):
                        obj.request("demo", {}, "x")
                with self.assertRaisesRegex(RuntimeError, "DATA_READ_ATTEMPT_BUDGET"):
                    obj.request("demo", {}, "x")
            files = sorted((Path(tmp) / "raw/demo").glob("*.error*.json"))
            self.assertEqual(len(files), 3)
            self.assertTrue(all("test-only-secret" not in p.read_text() for p in files))

    def test_page_budget_and_source_error(self):
        obj = self.collector(Path("/unused"))
        obj.request = lambda *a, **kw: ({"data": {"fields": ["x"], "items": [[1]] * 5000}}, {"status": "SUCCESS"})
        with self.assertRaisesRegex(ValueError, "SOURCE_PAGE_BUDGET"):
            obj.paged("demo", {}, "x", max_pages=2)
        obj.request = lambda *a, **kw: ({"code": -2001}, {"status": "PROVIDER_RESPONSE"})
        self.assertEqual(obj.paged("demo", {}, "x")["status"], "PROVIDER_RESPONSE")


if __name__ == "__main__":
    unittest.main()

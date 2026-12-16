"""Offline contracts for local cloud-noise audit transformations."""
import tempfile
import unittest
from pathlib import Path

from cloud_noise_audit import (AuditError, gate_age, reference_probabilities,
                               safe_path, terminal_ids, total_variation)


class CloudNoiseAuditTests(unittest.TestCase):
    def test_six_qubit_probability_axis_is_reordered(self):
        values = [0.0] * 64
        values[0], values[1] = 0.82, 0.18
        observed = reference_probabilities(values, [5, 4, 3, 2, 1, 0], list(range(6)))
        self.assertEqual(observed["100000"], 0.18)
        self.assertEqual(observed["000001"], 0)
        self.assertAlmostEqual(total_variation({"000000": 820, "100000": 180}, 1000, observed), 0)
        self.assertAlmostEqual(total_variation({"000000": 820, "000001": 180}, 1000, observed), 0.18)

    def test_permuted_axis_uses_qubit_identity(self):
        values = [0.0] * 8
        values[4] = 1.0
        self.assertEqual(reference_probabilities(values, [4, 2, 0], [0, 4, 2])["010"], 1)

    def test_reference_rejects_bad_axis_and_normalization(self):
        for values, old, new in [([1, 0], [0], [1]), ([1, 0, 0, 0], [0, 0], [0, 1]),
                                  ([0.9, 0], [0], [0]), ([float("nan"), 1], [0], [0])]:
            with self.subTest(values=values, old=old, new=new), self.assertRaises(AuditError):
                reference_probabilities(values, old, new)

    def test_failure_binds_exact_large_ids(self):
        qid = "2097155575503851522"
        terminal_ids({"code": 1, "msg": "Run failure:" + qid + " tasks have failed"}, [qid])
        for payload in [{"code": 0, "msg": "Run failure:" + qid},
                        {"code": 1, "msg": "Run failure:" + qid + "1"},
                        {"code": 1, "msg": "Run failure:" + qid + ",123"},
                        {"code": 1, "msg": "Pending:" + qid}]:
            with self.subTest(payload=payload), self.assertRaises(AuditError):
                terminal_ids(payload, [qid])

    def test_failure_requires_every_batch_id(self):
        with self.assertRaises(AuditError):
            terminal_ids({"code": 1, "msg": "Run failure:123 tasks have failed"}, ["123", "456"])

    def test_submit_gate_freshness_and_resource_boundaries(self):
        resource = {"observed_at": "2026-09-08T00:00:00+00:00", "passed": True,
                    "cpu_busy_percent": 84.9, "memory_available_bytes": 768 * 1024 * 1024}
        self.assertEqual(gate_age(resource, "2026-09-08T00:00:15+00:00"), 15)
        for update, at in [({}, "2026-09-08T00:00:15.000001+00:00"),
                           ({}, "2026-09-07T23:59:59+00:00"),
                           ({"cpu_busy_percent": 85}, "2026-09-08T00:00:01+00:00"),
                           ({"passed": False}, "2026-09-08T00:00:01+00:00"),
                           ({"memory_available_bytes": 0}, "2026-09-08T00:00:01+00:00")]:
            with self.subTest(update=update, at=at), self.assertRaises(AuditError):
                gate_age({**resource, **update}, at)

    def test_paths_reject_credentials_traversal_and_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "link").symlink_to(root / "safe")
            for relative in [".env", "nested/.env.backup", "../x", "/tmp/a", "link"]:
                with self.subTest(relative=relative), self.assertRaises(AuditError):
                    safe_path(root, relative)
            self.assertEqual(safe_path(root, "ledger/ledger.json"), root / "ledger/ledger.json")

    def test_tv_rejects_shot_loss_and_wrong_count_axis(self):
        for counts, shots in [({"0": 4, "1": 5}, 10), ({"00": 10}, 10)]:
            with self.subTest(counts=counts), self.assertRaises(AuditError):
                total_variation(counts, shots, {"0": 0.5, "1": 0.5})


if __name__ == "__main__":
    unittest.main()

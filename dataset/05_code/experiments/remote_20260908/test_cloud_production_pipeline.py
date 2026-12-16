"""Offline coverage of fresh pipeline submission, stop, and result boundaries."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import cloud_sdk as sdk
import cloud_production_pipeline as worker


class ProductionPipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.directory = self.root / "new"
        self.original = self.root / "old"
        self.ledger_root = self.root / "ledger"
        self.spec_path = self.directory / "run_identity.json"
        self.spec = {"run_id": "production-new", "campaign_path": str(self.root / "inputs/campaign.json"),
                     "authorization_sha256": "a" * 64}
        rows = []
        for index in range(12):
            bid = "b" + str(index)
            circuits = [{"circuit_id": bid + "_c" + str(j),
                         "qcis": "X Q0\n" + "\n".join("M Q" + str(q) for q in range(6)),
                         "measurement_order": list(range(6))} for j in range(5)]
            batch = {"batch_id": bid, "target": "tianyan_swn", "shots": 1024, "circuits": circuits}
            for directory in [self.directory, self.original]:
                sdk.write_once(directory / "batches" / (bid + ".json"), batch)
            rows.append({"batch_id": bid, "circuits": 5,
                         "sha256": sdk.digest((self.original / "batches" / (bid + ".json")).read_bytes())})
        sdk.write_once(self.original / "manifest.json",
                       {"run_id": "production-old", "batches": rows, "circuit_count": 60})
        self.manifest = {"run_id": self.spec["run_id"], "batches": rows, "circuit_count": 60,
                         "query_sweeps_max": 120, "query_cadence_seconds": 60,
                         "shared_stop_path": str(self.root / "STOP.json"),
                         "parent_reference": {"original_manifest_path": str(self.original / "manifest.json"),
                                              "original_manifest_sha256": sdk.digest((self.original / "manifest.json").read_bytes())}}
        self.package = {"max_submit_requests": 12, "max_read_requests": 4096,
                        "max_total_shots": 61440,
                        "target_budgets": {"tianyan_swn": {"max_circuits": 60,
                            "max_shots": 61440, "shots_per_circuit": 1024}}}
        sdk.write_once(self.directory / "manifest.json", self.manifest)
        sdk.write_once(self.directory / "package.json", self.package)
        sdk.write_once(self.directory / "execution_binding.json", {
            "manifest_sha256": sdk.digest((self.directory / "manifest.json").read_bytes()),
            "package_sha256": sdk.digest((self.directory / "package.json").read_bytes())})
        self.ledger = {"batches": {}, "query_ids": {}, "read_requests_reserved": 0}
        sdk.write_once(self.ledger_root / "ledger.json", self.ledger)
        self.freezes = {}
        self.events = []
        self.unknown = None
        self.partial = None
        self.pending = False
        self.omit_result = False
        owner = self

        class OfflinePackage:
            def __init__(self, *args, **kwargs):
                self.root = owner.ledger_root
                self.used = False

            def load_ledger(self):
                return owner.ledger

            def flush(self):
                sdk.replace_json(self.root / "ledger.json", owner.ledger)

            def prepare(self, batch):
                bid = batch["batch_id"]
                owner.events.append(("prepare", bid))
                owner.freezes[bid] = {"batch": batch}
                owner.ledger["batches"][bid] = {"state": "PREPARED", "query_ids": [],
                    "request_sha256": sdk.digest(sdk.canonical(batch)), "result_sha256": {}}
                self.flush()

            def network(self, action, bid):
                if self.used:
                    raise AssertionError("Session reused")
                self.used = True
                owner.events.append((action, bid))

            def submit(self, bid):
                self.network("submit", bid)
                entry = owner.ledger["batches"][bid]
                if entry["state"] != "PREPARED":
                    raise AssertionError("Submission replay")
                if bid == owner.unknown:
                    entry["state"] = "UNKNOWN_SUBMIT_OUTCOME"
                    self.flush()
                    raise sdk.ContractError("UNKNOWN_SUBMIT_OUTCOME")
                ids = [str(2000000000000000000 + int(bid[1:]) * 5 + j) for j in range(5)]
                if bid == owner.partial:
                    ids = ids[:3]
                entry.update(state="QUERY_ID_PERSISTED", query_ids=ids)
                owner.ledger["query_ids"].update({q: {"batch_id": bid, "ordinal": j} for j, q in enumerate(ids)})
                self.flush()
                return {"query_ids": ids, "state": "QUERY_ID_PERSISTED"}

            def query(self, bid):
                self.network("query", bid)
                entry = owner.ledger["batches"][bid]
                if not entry["query_ids"]:
                    raise AssertionError("Missing persisted IDs")
                entry["state"] = "PENDING" if owner.pending else "COMPLETED"
                if not owner.pending:
                    for ordinal, qid in enumerate(entry["query_ids"]):
                        circuit = owner.freezes[bid]["batch"]["circuits"][ordinal]
                        result = {"query_id": qid, "circuit_id": circuit["circuit_id"],
                            "request_sha256": entry["request_sha256"], "measurement_order": list(range(6)),
                            "bitstring_columns_left_to_right": list(range(6)), "counts": {"000000": 1024},
                            "shots": 1024}
                        path = self.root / "results" / (qid + ".json")
                        if not (owner.omit_result and bid == "b0" and ordinal == 0):
                            sdk.write_once(path, result)
                        entry["result_sha256"][qid] = sdk.digest(sdk.canonical(result))
                self.flush()
                return {"state": entry["state"], "query_ids": list(entry["query_ids"])}

            def batch(self, bid):
                return owner.freezes[bid]

        self.fake = OfflinePackage

    @contextlib.contextmanager
    def offline(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(worker, "verify_spec", return_value=self.spec))
            stack.enter_context(patch.object(worker.sdk, "CloudPackage", self.fake))
            stack.enter_context(patch.object(worker, "StopGatedTLS", return_value=object()))
            stack.enter_context(patch.object(worker, "terminal_failure", return_value=None))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            sleep = stack.enter_context(patch.object(worker.time, "sleep"))
            yield sleep

    def test_full_prepare_then_submit_then_query_and_saved_result_validation(self):
        with self.offline():
            result = worker.execute(self.spec_path)
        self.assertEqual([a for a, _ in self.events], ["prepare"] * 12 + ["submit"] * 12 + ["query"] * 12)
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(result["circuit_count"], 60)
        self.assertEqual(result["valid_shots"], 61440)

    def test_unknown_submission_stops_every_later_batch_and_reentry(self):
        self.unknown = "b2"
        with self.offline():
            with self.assertRaises(SystemExit):
                worker.execute(self.spec_path)
            count = len(self.events)
            with self.assertRaisesRegex(sdk.ContractError, "PRODUCTION_SHARED_STOP"):
                worker.execute(self.spec_path)
            self.assertEqual(len(self.events), count)
        self.assertEqual([b for a, b in self.events if a == "submit"], ["b0", "b1", "b2"])
        self.assertFalse(any(a == "query" for a, _ in self.events))
        self.assertEqual(sdk.read_json(self.directory / "failure.json")["code"], "UNKNOWN_SUBMIT_OUTCOME")
        self.assertTrue((self.root / "STOP.json").exists())

    def test_partial_identity_response_stops_without_submitting_rest(self):
        self.partial = "b2"
        with self.offline():
            with self.assertRaises(SystemExit):
                worker.execute(self.spec_path)
        self.assertEqual([b for a, b in self.events if a == "submit"], ["b0", "b1", "b2"])
        self.assertEqual(sdk.read_json(self.directory / "failure.json")["code"], "INCOMPLETE_QUERY_IDS")
        self.assertFalse((self.directory / "submission_result.json").exists())

    def test_exhausted_queries_never_repeat_submissions_or_claim_complete(self):
        self.pending = True
        with self.offline() as sleep:
            result = worker.execute(self.spec_path)
            event_count = len(self.events)
            with self.assertRaises(FileExistsError):
                worker.execute(self.spec_path)
            self.assertEqual(len(self.events), event_count)
        self.assertEqual(result["state"], "KNOWN_IDS_STILL_PENDING")
        self.assertEqual(sum(a == "submit" for a, _ in self.events), 12)
        self.assertEqual(sum(a == "query" for a, _ in self.events), 12 * 120)
        self.assertEqual(sleep.call_count, 119)
        self.assertEqual(len(set(result["query_ids"])), 60)
        self.assertFalse((self.directory / "result.json").exists())

    def test_rehashed_new_batch_cannot_replace_original_frozen_input(self):
        path = self.directory / "batches/b0.json"
        batch = sdk.read_json(path)
        batch["circuits"][0]["qcis"] = batch["circuits"][0]["qcis"].replace("X Q0", "Y Q0")
        sdk.replace_json(path, batch)
        self.manifest["batches"][0]["sha256"] = sdk.digest(path.read_bytes())
        sdk.replace_json(self.directory / "manifest.json", self.manifest)
        binding = sdk.read_json(self.directory / "execution_binding.json")
        binding["manifest_sha256"] = sdk.digest((self.directory / "manifest.json").read_bytes())
        sdk.replace_json(self.directory / "execution_binding.json", binding)
        with self.offline():
            with self.assertRaisesRegex(sdk.ContractError, "ORIGINAL_BATCH_MANIFEST_CHANGED"):
                worker.execute(self.spec_path)
        self.assertEqual(self.events, [])

    def test_missing_saved_result_prevents_completed_status(self):
        self.omit_result = True
        with self.offline():
            with self.assertRaises(SystemExit):
                worker.execute(self.spec_path)
        self.assertFalse((self.directory / "result.json").exists())
        self.assertTrue((self.root / "STOP.json").exists())

    def test_insufficient_full_poll_budget_fails_before_any_operation(self):
        self.package["max_read_requests"] = 100
        sdk.replace_json(self.directory / "package.json", self.package)
        binding = sdk.read_json(self.directory / "execution_binding.json")
        binding["package_sha256"] = sdk.digest((self.directory / "package.json").read_bytes())
        sdk.replace_json(self.directory / "execution_binding.json", binding)
        with self.offline():
            with self.assertRaisesRegex(sdk.ContractError, "PRODUCTION_POLL_BUDGET"):
                worker.execute(self.spec_path)
        self.assertEqual(self.events, [])

    def test_frozen_query_schedule_must_match_implementation(self):
        self.manifest["query_cadence_seconds"] = 30
        sdk.replace_json(self.directory / "manifest.json", self.manifest)
        binding = sdk.read_json(self.directory / "execution_binding.json")
        binding["manifest_sha256"] = sdk.digest((self.directory / "manifest.json").read_bytes())
        sdk.replace_json(self.directory / "execution_binding.json", binding)
        with self.offline():
            with self.assertRaisesRegex(sdk.ContractError, "FROZEN_QUERY_SCHEDULE_CHANGED"):
                worker.execute(self.spec_path)
        self.assertEqual(self.events, [])
        self.assertFalse((self.directory / "run.intent.json").exists())

    def test_stop_created_during_resource_sampling_prevents_provider_post(self):
        stop = self.root / "race_STOP.json"
        direct = Mock(side_effect=AssertionError("Provider must never be called"))
        class Gate:
            def __init__(self, directory):
                self.transport = direct
            def __call__(self, *args):
                stop.write_text("{}")
                return self.transport(*args)
        with patch.object(worker, "GatedTLS", Gate):
            gate = worker.StopGatedTLS(self.root / "gates", stop)
            with self.assertRaisesRegex(sdk.ContractError, "SHARED_STOP_BEFORE_PROVIDER_WRITE"):
                gate("POST", sdk.TianYanPlatform.SUBMIT_EXP_PATH, {}, b"{}")
        direct.assert_not_called()


if __name__ == "__main__":
    unittest.main()

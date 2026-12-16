"""Offline failure-path checks for the one-time recompiled control worker."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import cloud_sdk as sdk
import cloud_recompiled_worker as worker


class RecompiledWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.spec_path = self.root / "run_identity.json"
        self.spec = {"run_id": "fresh-controls", "campaign_path": str(self.root / "inputs/campaign.json"),
                     "authorization_sha256": "a" * 64}
        self.manifest = {"circuit_count": 7,
                         "batches": [{"batch_id": "b" + str(i), "circuits": 1} for i in range(7)],
                         "parent_reference": {"fresh_resubmission_authorized": True,
                                              "max_resubmissions_per_circuit": 1},
                         "shared_stop_path": str(self.root / "STOP.json")}
        for row in self.manifest["batches"]:
            sdk.write_once(self.root / "batches" / (row["batch_id"] + ".json"), row)
        self.events = []
        self.ledger = {"batches": {}, "query_ids": {}}
        self.fail_prepare = None
        self.unknown_submit = None
        self.pending = False
        self.sessions = []
        owner = self

        class OfflinePackage:
            def __init__(self, *args, **kwargs):
                self.root = owner.root
                self.network_used = False
                owner.sessions.append(self)

            def load_ledger(self):
                return owner.ledger

            def prepare(self, batch):
                bid = batch["batch_id"]
                owner.events.append(("prepare", bid))
                if bid == owner.fail_prepare:
                    raise sdk.ContractError("MANIFEST_BATCH_SHA")
                owner.ledger["batches"][bid] = {"state": "PREPARED", "query_ids": []}

            def one_network_operation(self, action, bid):
                if self.network_used:
                    raise AssertionError("Network session reused across operations")
                self.network_used = True
                owner.events.append((action, bid))

            def submit(self, bid):
                self.one_network_operation("submit", bid)
                entry = owner.ledger["batches"][bid]
                if entry["state"] != "PREPARED":
                    raise AssertionError("Submission replay")
                entry["state"] = "SUBMIT_INTENT_DURABLE"
                if bid == owner.unknown_submit:
                    entry["state"] = "UNKNOWN_SUBMIT_OUTCOME"
                    raise sdk.ContractError("UNKNOWN_SUBMIT_OUTCOME")
                qid = str(2000000000000000000 + int(bid[1:]))
                entry.update(state="QUERY_ID_PERSISTED", query_ids=[qid])
                owner.ledger["query_ids"][qid] = {"batch_id": bid, "ordinal": 0}

            def query(self, bid):
                self.one_network_operation("query", bid)
                entry = owner.ledger["batches"][bid]
                if not entry["query_ids"]:
                    raise AssertionError("Query without persisted ID")
                entry["state"] = "PENDING" if owner.pending else "COMPLETED"
                return {"state": entry["state"], "query_ids": list(entry["query_ids"])}

        self.fake = OfflinePackage

    @contextlib.contextmanager
    def offline(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(worker, "verify_spec", return_value=self.spec))
            stack.enter_context(patch.object(worker, "check_manifest", return_value=self.manifest))
            stack.enter_context(patch.object(worker.sdk, "CloudPackage", self.fake))
            stack.enter_context(patch.object(worker, "GatedTLS", return_value=object()))
            stack.enter_context(patch.object(worker, "controls_audit", return_value={"state": "PASS"}))
            sleep = stack.enter_context(patch.object(worker.time, "sleep"))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            yield sleep

    def test_prepares_all_before_seven_unique_submissions_then_queries(self):
        with self.offline():
            worker.execute(self.spec_path)
        self.assertEqual([a for a, _ in self.events], ["prepare"] * 7 + ["submit"] * 7 + ["query"] * 7)
        submitted = sdk.read_json(self.root / "submission_result.json")
        self.assertEqual(len(set(submitted["query_ids"])), 7)
        self.assertEqual(sdk.read_json(self.root / "result.json")["valid_shots"], 7168)
        self.assertEqual(sum(s.network_used for s in self.sessions), 14)

    def test_unknown_third_submission_stops_following_batches_and_cannot_replay(self):
        self.unknown_submit = "b2"
        with self.offline():
            with self.assertRaises(SystemExit) as error:
                worker.execute(self.spec_path)
            self.assertEqual(error.exception.code, 2)
            count = len(self.events)
            with self.assertRaises(FileExistsError):
                worker.execute(self.spec_path)
            self.assertEqual(len(self.events), count)
        self.assertEqual([bid for action, bid in self.events if action == "submit"], ["b0", "b1", "b2"])
        self.assertFalse(any(a == "query" for a, _ in self.events))
        self.assertEqual(self.ledger["batches"]["b2"]["state"], "UNKNOWN_SUBMIT_OUTCOME")
        self.assertEqual(self.ledger["batches"]["b3"]["state"], "PREPARED")
        failure = sdk.read_json(self.root / "failure.json")
        self.assertEqual(failure["code"], "UNKNOWN_SUBMIT_OUTCOME")
        self.assertEqual(failure["submitted_circuits"], 2)
        self.assertEqual(len(failure["query_ids"]), 2)
        self.assertTrue((self.root / "STOP.json").exists())

    def test_prepare_failure_prevents_every_submission(self):
        self.fail_prepare = "b3"
        with self.offline():
            with self.assertRaises(SystemExit):
                worker.execute(self.spec_path)
        self.assertEqual(self.events, [("prepare", "b" + str(i)) for i in range(4)])
        self.assertFalse((self.root / "submission_result.json").exists())

    def test_exhausted_polling_keeps_ids_pending_without_resubmitting(self):
        self.pending = True
        with self.offline() as sleep:
            worker.execute(self.spec_path)
            event_count = len(self.events)
            with self.assertRaises(FileExistsError):
                worker.execute(self.spec_path)
            self.assertEqual(len(self.events), event_count)
        self.assertEqual(sum(a == "submit" for a, _ in self.events), 7)
        self.assertEqual(sum(a == "query" for a, _ in self.events), 7 * 120)
        self.assertEqual(sleep.call_count, 119)
        pending = sdk.read_json(self.root / "query_limit.json")
        self.assertEqual(pending["state"], "KNOWN_IDS_STILL_PENDING")
        self.assertEqual(pending["completed_circuits"], 0)
        self.assertEqual(len(set(pending["query_ids"])), 7)
        self.assertFalse((self.root / "result.json").exists())

    def test_existing_ledger_is_not_used_as_a_fresh_submission_set(self):
        self.ledger["batches"]["old"] = {"state": "PENDING", "query_ids": ["999"]}
        with self.offline():
            with self.assertRaises(SystemExit):
                worker.execute(self.spec_path)
        self.assertEqual(self.events, [])
        self.assertEqual(sdk.read_json(self.root / "failure.json")["code"], "FRESH_LEDGER_REQUIRED")

    def test_identity_failure_prevents_intent_and_every_operation(self):
        with self.offline(), patch.object(worker, "verify_spec",
                side_effect=sdk.ContractError("IMPLEMENTATION_SHA")):
            with self.assertRaisesRegex(sdk.ContractError, "IMPLEMENTATION_SHA"):
                worker.execute(self.spec_path)
        self.assertFalse((self.root / "run.intent.json").exists())
        self.assertEqual(self.sessions, [])
        self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()

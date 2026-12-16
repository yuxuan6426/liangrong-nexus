"""Offline v4 replay-scope tests against the archived successful noisy request."""
from __future__ import annotations

import copy
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_sdk as sdk
import cloud_noise_reproduction_v4 as runner
import cloud_noise_native_reproduction_v4 as native_runner
import test_cloud_sdk as fixtures


HISTORY = (Path(__file__).resolve().parents[3] / "04_experiments" / "runs" /
           "swn_sdk_once_20260906T132623Z")


class NoiseReproductionV4Tests(unittest.TestCase):
    save_package = fixtures.CloudSdkTests.save_package
    batch = fixtures.CloudSdkTests.batch

    def setUp(self):
        # The test transport and credential loader are always injected. These
        # guards also fail closed if a later implementation bypasses injection.
        network = mock.patch.object(sdk.DirectTLS, "__call__",
                                    side_effect=AssertionError("real network forbidden"))
        credentials = mock.patch.object(sdk, "load_credential",
                                        side_effect=AssertionError("real credential read forbidden"))
        network.start()
        credentials.start()
        self.addCleanup(network.stop)
        self.addCleanup(credentials.stop)
        fixtures.CloudSdkTests.setUp(self)
        self.credential_names = []
        self.select_package(sdk.REPRODUCTION_PACKAGE_ID)

    def select_package(self, package_id):
        self.package["package_id"] = package_id
        self.package["ledger_root"] = str(self.root / "remote" / package_id / "ledger")
        self.package["allowed_actions"] = (["LOGIN", "DISCOVER"]
            if package_id == sdk.REPRODUCTION_OBSERVATION_ID
            else ["LOGIN", "DISCOVER", "SUBMIT", "QUERY"])
        self.save_package()

    def app(self, fake=None):
        def credential_loader(name):
            self.credential_names.append(name)
            self.assertEqual(name, "TIANYAN176_CONNECTION_KEY")
            return "test-credential-only"
        return sdk.CloudPackage(self.campaign_path, self.package_path,
            transport=fake or self.fake, credential_loader=credential_loader,
            gate=lambda: {"observed_at": sdk.utc().isoformat(), "passed": True,
                          "cpu_busy_percent": 1, "memory_available_bytes": 2 * 1024**3})

    def noisy_batch(self, bid="historical_x"):
        return self.batch(bid=bid, target="tianyan_swn")

    def submit_calls(self):
        return [call for call in self.fake.calls if call[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH]

    def test_actual_serialization_matches_historical_payload_except_new_name(self):
        historical = json.loads((HISTORY / "request.json").read_bytes())
        app = self.app()
        app.prepare(self.noisy_batch())
        current = app.batch("historical_x")["request"]
        expected = copy.deepcopy(historical)
        expected["name"] = sdk.REPRODUCTION_PACKAGE_ID + "_historical_x"
        self.assertNotEqual(current["name"], historical["name"])
        self.assertEqual(current, expected)
        self.assertEqual(current["circuit"], ["X Q0\nM Q0"])
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.credential_names, [])

    def test_historical_raw_cloud_result_passes_current_parser(self):
        payload = json.loads((HISTORY / "responses" / "query_02.raw.json").read_bytes())
        qid = "2096591449966673921"
        results = sdk.validate_results(payload, [qid], self.noisy_batch()["circuits"], 1024)
        self.assertEqual(results[qid]["counts"], {"0": 110, "1": 914})
        self.assertEqual(results[qid]["shots"], 1024)
        self.assertEqual(results[qid]["measurement_order"], [0])
        self.assertEqual(self.fake.calls, [])

    def test_only_176_credential_selected_for_submit_and_query(self):
        app = self.app()
        app.prepare(self.noisy_batch())
        app.submit("historical_x")
        self.assertEqual(self.app().query("historical_x")["state"], "COMPLETED")
        self.assertEqual(self.credential_names,
                         ["TIANYAN176_CONNECTION_KEY", "TIANYAN176_CONNECTION_KEY"])

    def test_287_credential_fee_evidence_is_rejected_before_network(self):
        fee_path = self.root / "tianyan_swn_fee.json"
        fee = json.loads(fee_path.read_bytes())
        fee["credential_name"] = "TIANYAN287_CONNECTION_KEY"
        fee_path.write_bytes(fixtures.body(fee))
        self.package["zero_cost_evidence"]["tianyan_swn"]["sha256"] = sdk.digest(fee_path.read_bytes())
        self.save_package()
        app = self.app()
        app.prepare(self.noisy_batch())
        with self.assertRaisesRegex(sdk.ContractError, "PENDING_ZERO_COST_VERIFICATION"):
            app.submit("historical_x")
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.credential_names, [])

    def test_reproduction_refuses_other_targets_before_credentials_or_transport(self):
        app = self.app()
        for target in ("tianyan_sw", "tianyan176", "tianyan-287"):
            with self.subTest(target=target):
                with self.assertRaisesRegex(sdk.ContractError, "REPRODUCTION_NOISE_TARGET_ONLY"):
                    app.prepare(self.batch(target=target))
                with self.assertRaisesRegex(sdk.ContractError, "REPRODUCTION_NOISE_TARGET_ONLY"):
                    app.login(target)
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.credential_names, [])

    def test_completed_submission_cannot_be_replayed_from_fresh_instance(self):
        app = self.app()
        app.prepare(self.noisy_batch())
        accepted = app.submit("historical_x")
        self.assertEqual(accepted["query_ids"], ["2096591449966673921"])
        self.assertEqual(self.app().query("historical_x")["state"], "COMPLETED")
        before = len(self.fake.calls)
        self.assertEqual(self.app().query("historical_x")["state"], "COMPLETED")
        self.assertEqual(len(self.fake.calls), before)
        with self.assertRaises(sdk.ContractError):
            self.app().submit("historical_x")
        self.assertEqual(len(self.submit_calls()), 1)
        for path in Path(self.package["ledger_root"]).rglob("*"):
            if path.is_file():
                self.assertNotIn(b"test-token-memory-only", path.read_bytes())
                self.assertNotIn(b"test-credential-only", path.read_bytes())

    def test_unknown_submission_stops_replay_and_other_batch(self):
        app = self.app()
        app.prepare(self.noisy_batch())
        app.prepare(self.noisy_batch("second"))
        self.fake.submit_error = True
        with self.assertRaisesRegex(sdk.ContractError, "UNKNOWN_SUBMIT_OUTCOME"):
            app.submit("historical_x")
        for bid in ("historical_x", "second"):
            with self.subTest(batch=bid), self.assertRaises(sdk.ContractError):
                self.app().submit(bid)
        self.assertEqual(len(self.submit_calls()), 1)
        self.assertEqual(self.app().inventory()["sticky_batches"], ["historical_x"])

    def test_observation_accepts_only_noisy_simulator_with_176_credential(self):
        self.select_package(sdk.REPRODUCTION_OBSERVATION_ID)
        app = self.app()
        for target in ("tianyan_sw", "tianyan176", "tianyan-287"):
            with self.subTest(target=target), self.assertRaisesRegex(
                    sdk.ContractError, "REPRODUCTION_NOISE_TARGET_ONLY"):
                app.observe("quota", target)
        self.assertEqual(self.fake.calls, [])
        observed = app.observe("quota", "tianyan_swn")
        self.assertEqual(observed["target"], "tianyan_swn")
        self.assertEqual(self.credential_names, ["TIANYAN176_CONNECTION_KEY"])
        self.assertEqual([call[1] for call in self.fake.calls],
                         [sdk.TianYanPlatform.LOGIN_PATH, sdk.TianYanPlatform.MACHINE_LIST_PATH])

    def test_observation_package_rejects_write_query_and_config_authorizations(self):
        self.select_package(sdk.REPRODUCTION_OBSERVATION_ID)
        for action in ("SUBMIT", "QUERY", "READ_CONFIG"):
            with self.subTest(action=action):
                self.package["allowed_actions"] = ["LOGIN", "DISCOVER", action]
                self.save_package()
                with self.assertRaises(sdk.ContractError):
                    self.app()
        self.assertEqual(self.fake.calls, [])

    def test_observation_methods_cannot_prepare_submit_query_or_reconcile(self):
        self.select_package(sdk.REPRODUCTION_OBSERVATION_ID)
        app = self.app()
        calls = (lambda: app.prepare(self.noisy_batch()),
                 lambda: app.submit("historical_x"),
                 lambda: app.query("historical_x"),
                 lambda: app.reconcile("historical_x"),
                 lambda: app.read_request("READ_CONFIG", "GET",
                     sdk.TianYanPlatform.DOWNLOAD_CONFIG_PATH + "/tianyan-287"))
        for index, call in enumerate(calls):
            with self.subTest(operation=index), self.assertRaises(sdk.ContractError):
                call()
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.credential_names, [])

    def test_observation_cannot_disguise_submit_as_discovery_read(self):
        self.select_package(sdk.REPRODUCTION_OBSERVATION_ID)
        app = self.app()
        with self.assertRaises(sdk.ContractError):
            app.read_request("DISCOVER", "POST", sdk.TianYanPlatform.SUBMIT_EXP_PATH,
                             sdk.serialize_batch(self.noisy_batch(), self.package))
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(app.inventory()["read_requests_reserved"], 0)

    def test_observation_cannot_disguise_query_or_config_as_discovery(self):
        self.select_package(sdk.REPRODUCTION_OBSERVATION_ID)
        app = self.app()
        attempts = (("POST", sdk.TianYanPlatform.QUERY_EXP_PATH,
                     {"query_ids": ["2096591449966673921"]}),
                    ("GET", sdk.TianYanPlatform.DOWNLOAD_CONFIG_PATH + "/tianyan-287", None))
        for method, path, data in attempts:
            with self.subTest(path=path), self.assertRaises(sdk.ContractError):
                app.read_request("DISCOVER", method, path, data)
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(app.inventory()["read_requests_reserved"], 0)


class NoiseReproductionRunnerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.package_sha = "b" * 64
        self.ids = ["2096591449966673921"]
        self.ledger = {"query_ids": {qid: {"batch_id": "historical_depolarizing"}
                                     for qid in self.ids},
                       "batches": {"historical_depolarizing": {
                           "query_ids": self.ids, "state": "QUERY_ID_PERSISTED"}}}
        self.app = SimpleNamespace(root=self.root, load_ledger=lambda: self.ledger,
                                   package_sha=self.package_sha)

    def response(self, payload, *, action="QUERY", ids=None):
        raw = fixtures.body(payload)
        request = {"query_ids": ids or self.ids}
        intent = {"action": action, "method": "POST",
                  "path": sdk.TianYanPlatform.QUERY_EXP_PATH,
                  "package_sha256": self.package_sha,
                  "request_sha256": sdk.digest(fixtures.body(request)),
                  "observed_at": sdk.utc().isoformat(), "automatic_retry": False}
        sdk.write_once(self.root / "reads" / "000001.intent.json", intent)
        sdk.write_once(self.root / "reads" / "000001.raw.json", raw)
        sdk.write_once(self.root / "reads" / "000001.receipt.json",
                       {**intent, "http_status": 200, "response_sha256": sdk.digest(raw)})

    def spec(self):
        authorization = {"authorized": True, "run_id": "offline_noise_v4",
                         "credential_name": "TIANYAN176_CONNECTION_KEY", "target": "tianyan_swn",
                         "issued_at": (sdk.utc() - timedelta(minutes=1)).isoformat(),
                         "expires_at": (sdk.utc() + timedelta(hours=1)).isoformat()}
        authorization_path = self.root / "authorization.json"
        authorization_path.write_bytes(fixtures.body(authorization))
        spec = {"schema_version": "qf.cloud-noise-reproduction-run.v1",
                "run_id": "offline_noise_v4", "credential_name": "TIANYAN176_CONNECTION_KEY",
                "target": "tianyan_swn", "campaign_path": str(self.root / "campaign.json"),
                "authorization_sha256": sdk.digest(authorization_path.read_bytes()),
                "implementation_sha256": {Path(runner.__file__).name:
                                            sdk.digest(Path(runner.__file__).read_bytes())}}
        spec_path = self.root / "run_spec.json"
        spec_path.write_bytes(fixtures.body(spec))
        return spec_path, spec, authorization_path, authorization

    def test_run_spec_binds_current_implementation_target_credential_and_authorization(self):
        path, spec, _, _ = self.spec()
        self.assertEqual(runner.verify_spec(path), spec)
        for field, value in (("target", "tianyan-287"),
                             ("credential_name", "TIANYAN287_CONNECTION_KEY"),
                             ("authorization_sha256", "0" * 64)):
            changed = copy.deepcopy(spec)
            changed[field] = value
            path.write_bytes(fixtures.body(changed))
            with self.subTest(field=field), self.assertRaises(sdk.ContractError):
                runner.verify_spec(path)
        changed = copy.deepcopy(spec)
        changed["implementation_sha256"][Path(runner.__file__).name] = "0" * 64
        path.write_bytes(fixtures.body(changed))
        with self.assertRaisesRegex(sdk.ContractError, "RUNNER_SHA"):
            runner.verify_spec(path)

    def test_expired_or_different_run_authorization_rejected_even_with_fresh_sha(self):
        path, spec, authorization_path, authorization = self.spec()
        for field, value in (("expires_at", (sdk.utc() - timedelta(seconds=1)).isoformat()),
                             ("run_id", "different_run"), ("authorized", False)):
            changed = copy.deepcopy(authorization)
            changed[field] = value
            authorization_path.write_bytes(fixtures.body(changed))
            spec["authorization_sha256"] = sdk.digest(authorization_path.read_bytes())
            path.write_bytes(fixtures.body(spec))
            with self.subTest(field=field), self.assertRaisesRegex(sdk.ContractError, "AUTHORIZATION_ENVELOPE"):
                runner.verify_spec(path)

    def test_query_operation_archives_explicit_provider_failure_and_cannot_repeat(self):
        path, _, _, _ = self.spec()
        self.response({"code": 1, "msg": "任务2096591449966673921运行失败"})
        package_path = self.root / "package.json"
        package_path.write_bytes(b"{}")
        sdk.write_once(self.root / "execution_binding.json",
                       {"package_sha256": sdk.digest(package_path.read_bytes())})
        self.app.query = mock.Mock(side_effect=sdk.ContractError("READ_INTERRUPTED"))
        args = SimpleNamespace(command="query", operation="query_once",
                               batch_id="historical_depolarizing", spec=path)
        with mock.patch.object(sdk, "CloudPackage", return_value=self.app), mock.patch("builtins.print"):
            self.assertEqual(runner.run(args), 2)
            with self.assertRaises(sdk.ContractError):
                runner.run(args)
        self.app.query.assert_called_once_with("historical_depolarizing")
        receipt = json.loads((self.root / "operations" / "query_once.json").read_bytes())
        self.assertEqual(receipt["state"], "PROVIDER_TERMINAL_FAILURE")
        self.assertEqual(receipt["query_ids"], self.ids)
        self.assertEqual(receipt["valid_shots"], 0)

    def test_exact_original_id_error_is_provider_failure_with_zero_valid_shots(self):
        self.response({"code": 1, "msg": "任务2096591449966673921运行失败"})
        result = runner.terminal_failure(self.app)
        self.assertEqual(result["state"], "PROVIDER_TERMINAL_FAILURE")
        self.assertEqual(result["query_ids"], self.ids)
        self.assertEqual(result["valid_shots"], 0)
        self.assertFalse(result["automatic_resubmit"])
        self.assertEqual(result["original_response_sha256"],
                         sdk.digest((self.root / "reads" / "000001.raw.json").read_bytes()))

    def test_failure_for_longer_different_id_is_not_original_id_evidence(self):
        self.response({"code": 1, "msg": "任务20965914499666739210运行失败"})
        self.assertIsNone(runner.terminal_failure(self.app))

    def test_empty_pending_result_is_not_provider_terminal_failure(self):
        self.response({"code": 0, "data": {"experimentResultModelList": []}})
        self.assertIsNone(runner.terminal_failure(self.app))

    def test_malformed_shots_are_not_provider_terminal_failure(self):
        self.response({"code": 0, "data": {"experimentResultModelList": [
            {"experimentTaskId": self.ids[0], "resultStatus": [[0], [1]]}]}})
        self.assertIsNone(runner.terminal_failure(self.app))

    def test_nonquery_failure_is_not_task_terminal_evidence(self):
        self.response({"code": 1, "msg": "任务2096591449966673921运行失败"}, action="DISCOVER")
        self.assertIsNone(runner.terminal_failure(self.app))

    def test_tampered_raw_failure_is_rejected(self):
        self.response({"code": 1, "msg": "任务2096591449966673921运行失败"})
        (self.root / "reads" / "000001.raw.json").write_bytes(b"{}")
        with self.assertRaisesRegex(sdk.ContractError, "QUERY_RAW_SHA"):
            runner.terminal_failure(self.app)

    def test_no_persisted_query_id_cannot_be_classified_failed(self):
        self.response({"code": 1, "msg": "任务2096591449966673921运行失败"})
        self.ledger["query_ids"] = {}
        self.assertIsNone(runner.terminal_failure(self.app))

    def test_gate_blocks_failed_and_stale_snapshots_before_transport(self):
        gateway = runner.GatedTLS(self.root / "network_gates")
        gateway.transport = mock.Mock(return_value=(200, b"{}"))
        failed = {"passed": False, "observed_at": sdk.utc().isoformat()}
        stale = {"passed": True, "observed_at": (sdk.utc() - timedelta(seconds=16)).isoformat()}
        for snapshot in (failed, stale):
            with self.subTest(snapshot=snapshot), mock.patch.object(sdk, "resource_gate", return_value=snapshot):
                with self.assertRaises(sdk.ContractError):
                    gateway("GET", sdk.TianYanPlatform.MACHINE_LIST_PATH, {}, None)
        gateway.transport.assert_not_called()

    def test_each_http_request_has_new_gate_without_headers_or_body_archive(self):
        snapshots = [{"passed": True, "observed_at": sdk.utc().isoformat(), "sample": i}
                     for i in (1, 2)]
        gateway = runner.GatedTLS(self.root / "network_gates")
        gateway.transport = mock.Mock(return_value=(200, b"{}"))
        with mock.patch.object(sdk, "resource_gate", side_effect=snapshots) as gate:
            for _ in range(2):
                gateway("POST", sdk.TianYanPlatform.LOGIN_PATH,
                        {"Authorization": "offline-private-token"}, b"offline-private-credential")
        self.assertEqual(gate.call_count, 2)
        self.assertEqual(gateway.transport.call_count, 2)
        files = list((self.root / "network_gates").glob("*.json"))
        self.assertEqual(len(files), 2)
        self.assertEqual({json.loads(path.read_bytes())["resource"]["sample"] for path in files}, {1, 2})
        for path in files:
            self.assertNotIn(b"offline-private-token", path.read_bytes())
            self.assertNotIn(b"offline-private-credential", path.read_bytes())

    def test_operation_batch_and_command_validation_precedes_spec_read(self):
        cases = (("submit", "../outside", "historical_depolarizing"),
                 ("submit", "/tmp/outside", "historical_depolarizing"),
                 ("prepare", "prepare", "../outside"),
                 ("prepare", "prepare", "/tmp/outside"),
                 ("__getattribute__", "operation", "historical_depolarizing"))
        with mock.patch.object(runner, "verify_spec", side_effect=AssertionError("unsafe args reached spec read")):
            for command, operation, bid in cases:
                with self.subTest(command=command, operation=operation, batch_id=bid):
                    args = SimpleNamespace(command=command, operation=operation, batch_id=bid,
                                           spec=self.root / "run_spec.json")
                    with self.assertRaises(sdk.ContractError):
                        runner.run(args)


class NativeNoiseReproductionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.spec_path = self.root / "run_identity.json"
        self.spec = {"run_id": "offline_native_noise_v4",
                     "implementation_root": str(Path(__file__).resolve().parent),
                     "campaign_path": str(self.root / "campaign.json"),
                     "implementation_sha256": {Path(native_runner.__file__).name:
                         sdk.digest(Path(native_runner.__file__).read_bytes())}}
        self.spec_path.write_bytes(fixtures.body(self.spec))
        self.rows = []
        for index in range(13):
            bid = f"noise_native_{index:03d}"
            count = 5 if index < 12 else 4
            batch = {"batch_id": bid, "target": "tianyan_swn", "shots": 1024,
                     "circuits": [{"circuit_id": f"{bid}_{i}", "qcis": "X Q0\nM Q0",
                                   "measurement_order": [0]} for i in range(count)],
                     "noise": [{"id": 0, "noise_type": "depolarizing",
                                "data": {"prob": .2, "num_qubits": 1}}],
                     "rules": [{"noise_id": 0, "add_type": 0, "gates": ["x"], "qubits": [0]}]}
            path = self.root / "batches" / (bid + ".json")
            sdk.write_once(path, batch)
            self.rows.append({"batch_id": bid, "circuits": count,
                              "sha256": sdk.digest(path.read_bytes())})
        self.manifest_path = self.root / "native_manifest.json"
        self.manifest = {"run_id": self.spec["run_id"], "circuits": 64, "batches": self.rows}
        self.save_manifest()
        self.control_state = "COMPLETED"
        self.calls = []
        self.pending_queries = 0
        self.fail_on = None
        self.accepted = {}
        self.fake_app = SimpleNamespace(load_ledger=lambda: {"batches": {
            "historical_depolarizing": {"state": self.control_state}}})

    def save_manifest(self):
        self.manifest_path.write_bytes(fixtures.body(self.manifest))
        self.manifest_sha = sdk.digest(self.manifest_path.read_bytes())

    def fake_operation(self, args):
        self.calls.append((args.command, args.batch_id, args.operation))
        bid = args.batch_id
        if self.fail_on == (args.command, bid):
            result = {"state": "PROVIDER_TERMINAL_FAILURE", "query_ids": self.accepted.get(bid, []),
                      "valid_shots": 0, "automatic_resubmit": False}
            code = 2
        elif args.command == "prepare":
            result, code = {"state": "PREPARED"}, 0
        elif args.command == "submit":
            self.assertNotIn(bid, self.accepted, "pending batch was submitted a second time")
            self.accepted[bid] = [f"offline_query_{bid}"]
            result, code = {"state": "QUERY_ID_PERSISTED", "query_ids": self.accepted[bid]}, 0
        elif args.command == "query":
            self.assertIn(bid, self.accepted, "query changed to a batch without persisted IDs")
            state = "PENDING" if self.pending_queries > 0 else "COMPLETED"
            self.pending_queries = max(0, self.pending_queries - 1)
            result, code = {"state": state, "query_ids": list(self.accepted[bid])}, 0
        else:
            raise AssertionError(args.command)
        sdk.write_once(self.root / "operations" / (args.operation + ".json"), result)
        return code

    def execute(self):
        with mock.patch.object(runner, "verify_spec", return_value=self.spec), \
                mock.patch.object(sdk, "CloudPackage", return_value=self.fake_app), \
                mock.patch.object(runner, "run", side_effect=self.fake_operation), \
                mock.patch.object(native_runner.time, "sleep") as sleep, mock.patch("builtins.print"):
            result = native_runner.execute(self.spec_path, self.manifest_path, self.manifest_sha)
            return result, sleep.call_count

    def progress(self):
        return sdk.read_json(self.root / "native_progress.json")

    def test_control_must_complete_before_any_native_operation(self):
        for state in ("PREPARED", "QUERY_ID_PERSISTED", "PENDING", "RESULT_INVALID"):
            self.control_state = state
            with self.subTest(state=state), self.assertRaisesRegex(sdk.ContractError, "HISTORICAL_CONTROL_REQUIRED"):
                self.execute()
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / "native_progress.json").exists())

    def test_exact_13_batches_cover_64_circuits_and_65536_shots(self):
        self.assertEqual(self.execute(), (0, 0))
        progress = self.progress()
        self.assertEqual(progress["state"], "COMPLETED")
        self.assertEqual(progress["completed_batches"], 13)
        self.assertEqual(progress["completed_circuits"], 64)
        self.assertEqual(progress["valid_shots"], 65536)
        self.assertEqual(len(self.calls), 39)
        self.assertEqual([command for command, _, _ in self.calls], ["prepare", "submit", "query"] * 13)

    def test_manifest_and_batch_byte_changes_stop_before_native_operations(self):
        self.manifest_path.write_bytes(self.manifest_path.read_bytes() + b"\n")
        with self.assertRaisesRegex(sdk.ContractError, "NATIVE_MANIFEST_SHA"):
            self.execute()
        self.save_manifest()
        # A semantically identical JSON with different bytes must still fail SHA binding.
        path = self.root / "batches" / (self.rows[-1]["batch_id"] + ".json")
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(sdk.ContractError, "NATIVE_BATCH_SHA"):
            self.execute()
        self.assertEqual(self.calls, [])

    def test_scope_rejects_incorrect_total_batch_count_and_duplicate_ids(self):
        original = copy.deepcopy(self.manifest)
        variants = []
        wrong_count = copy.deepcopy(original)
        wrong_count["circuits"] = 63
        variants.append(wrong_count)
        missing_batch = copy.deepcopy(original)
        missing_batch["batches"] = missing_batch["batches"][:-1]
        variants.append(missing_batch)
        wrong_sum = copy.deepcopy(original)
        wrong_sum["batches"][0]["circuits"] = 4
        variants.append(wrong_sum)
        duplicate = copy.deepcopy(original)
        duplicate["batches"][1] = copy.deepcopy(duplicate["batches"][0])
        variants.append(duplicate)
        for index, value in enumerate(variants):
            self.manifest = value
            self.save_manifest()
            with self.subTest(variant=index), self.assertRaises(sdk.ContractError):
                self.execute()
        self.assertEqual(self.calls, [])

    def test_batch_actual_circuit_count_must_match_manifest(self):
        path = self.root / "batches" / (self.rows[0]["batch_id"] + ".json")
        batch = sdk.read_json(path)
        batch["circuits"] = batch["circuits"][:-1]
        path.write_bytes(fixtures.body(batch))
        self.rows[0]["sha256"] = sdk.digest(path.read_bytes())
        self.save_manifest()
        with self.assertRaises(sdk.ContractError):
            self.execute()
        self.assertEqual(self.calls, [])

    def test_provider_failure_stops_all_later_batch_submissions(self):
        self.fail_on = ("query", self.rows[1]["batch_id"])
        self.assertEqual(self.execute(), (2, 0))
        self.assertEqual(len(self.accepted), 2)
        self.assertEqual(len(self.calls), 6)
        progress = self.progress()
        self.assertEqual(progress["state"], "STOPPED")
        self.assertEqual(progress["completed_circuits"], 5)
        self.assertEqual(progress["valid_shots"], 5120)
        self.assertEqual(progress["last_result"]["state"], "PROVIDER_TERMINAL_FAILURE")

    def test_pending_only_queries_same_persisted_batch_and_never_resubmits(self):
        self.pending_queries = 3
        self.assertEqual(self.execute(), (2, 2))
        self.assertEqual([command for command, _, _ in self.calls],
                         ["prepare", "submit", "query", "query", "query"])
        self.assertEqual({bid for _, bid, _ in self.calls}, {self.rows[0]["batch_id"]})
        progress = self.progress()
        self.assertEqual(progress["state"], "PENDING_ORIGINAL_IDS_ONLY")
        self.assertEqual(progress["last_result"]["query_ids"], self.accepted[self.rows[0]["batch_id"]])
        self.assertEqual(progress["valid_shots"], 0)
        before = list(self.calls)
        with self.assertRaisesRegex(sdk.ContractError, "NATIVE_EXECUTION_ALREADY_STARTED"):
            self.execute()
        self.assertEqual(self.calls, before)

    def test_pending_then_complete_advances_without_reprepare_or_resubmit(self):
        self.pending_queries = 1
        self.assertEqual(self.execute(), (0, 1))
        first = [command for command, bid, _ in self.calls if bid == self.rows[0]["batch_id"]]
        self.assertEqual(first, ["prepare", "submit", "query", "query"])
        self.assertEqual(len(self.accepted), 13)
        self.assertEqual(self.progress()["valid_shots"], 65536)


if __name__ == "__main__":
    unittest.main()

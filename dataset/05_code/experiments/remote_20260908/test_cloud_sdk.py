"""Offline contract tests: fake provider exchanges, actual cqlib serialization."""
from __future__ import annotations

from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_sdk as sdk


def body(data):
    return sdk.canonical(data)


class FakeExchange:
    def __init__(self, ids=None, pending=False, submit_error=False, status=200):
        self.ids = ids or ["2096591449966673921"]
        self.calls = []
        self.pending, self.submit_error, self.status = pending, submit_error, status

    def __call__(self, method, path, headers, payload):
        self.calls.append((method, path, payload))
        if path == sdk.TianYanPlatform.LOGIN_PATH:
            return 200, body({"code": 0, "data": {"access_token": "test-token-memory-only"}})
        if path == sdk.TianYanPlatform.MACHINE_LIST_PATH:
            return 200, body({"code": 0, "data": [{"code": t, "status": 0, "price": 0} for t in sdk.SIMULATORS+sdk.HARDWARE]})
        if path.startswith(sdk.TianYanPlatform.DOWNLOAD_CONFIG_PATH):
            return 200, body({"code": 0, "data": {"computerId": path.rsplit("/", 1)[1]}})
        if path == sdk.TianYanPlatform.SUBMIT_EXP_PATH:
            if self.submit_error:
                raise TimeoutError("fake private body must not escape")
            return self.status, body({"code": 0, "data": {"query_ids": self.ids}})
        if path == sdk.TianYanPlatform.QUERY_EXP_PATH:
            ids = json.loads(payload)["query_ids"]
            return 200, body({"code": 0, "data": {"experimentResultModelList": [] if self.pending else [
                {"experimentTaskId": q, "resultStatus": [[0]] + [[1]]*1024, "probability": {"1": 1.0}} for q in ids]}})
        raise AssertionError(path)


class CloudSdkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.campaign_path = self.root / "campaign.json"
        campaign = {"campaign_id": sdk.CAMPAIGN_ID, "source_commit": "a"*40,
                    "remote_root": str(self.root / "remote")}
        self.campaign_path.write_bytes(body(campaign))
        ident = sdk.sdk_identity()
        self.package = {"schema_version": "qf.cloud-sdk-reference-package.v1",
            "package_id": sdk.PACKAGE_ID, "campaign_id": sdk.CAMPAIGN_ID,
            "source_commit": "a"*40, "campaign_sha256": sdk.digest(self.campaign_path.read_bytes()),
            "authorized": True, "issued_at": (sdk.utc()-timedelta(hours=1)).isoformat(),
            "expires_at": (sdk.utc()+timedelta(days=1)).isoformat(),
            "allowed_actions": ["LOGIN", "DISCOVER", "READ_CONFIG", "SUBMIT", "QUERY"],
            "ledger_root": str(self.root / "remote" / sdk.PACKAGE_ID / "ledger"),
            "sdk_source_sha256": ident["source_sha256"], "implementation_hashes": ident["implementation_hashes"],
            "max_qubits": 6, "max_submit_requests": 512, "max_read_requests": 4096,
            "max_total_shots": 524288, "incremental_spend_max": 0,
            "target_budgets": {t: {"max_circuits": 256, "max_shots": 262144, "shots_per_circuit": 1024} for t in sdk.SIMULATORS},
            "zero_cost_evidence": {}}
        source = self.root / "fee_observation.json"
        source.write_bytes(body({"source": "OFFLINE_TEST_FIXTURE", "price": 0}))
        for target in sdk.SIMULATORS:
            ev = {"schema_version": "qf.cloud-zero-cost-evidence.v1", "status": "VERIFIED_ZERO_COST",
                "campaign_id": sdk.CAMPAIGN_ID, "target": target, "credential_name": "TIANYAN176_CONNECTION_KEY",
                "fee_per_shot": 0, "fee_per_circuit": 0, "reserved_free_shots": 262144,
                "observed_at": self.package["issued_at"], "valid_until": self.package["expires_at"],
                "provider_observation_path": source.name, "provider_observation_sha256": sdk.digest(source.read_bytes())}
            path = self.root / (target + "_fee.json")
            path.write_bytes(body(ev))
            self.package["zero_cost_evidence"][target] = {"path": path.name, "sha256": sdk.digest(path.read_bytes())}
        self.package_path = self.root / "package.json"
        self.save_package()
        self.fake = FakeExchange()

    def save_package(self):
        self.package_path.write_bytes(body(self.package))

    def app(self, fake=None, gate=None):
        return sdk.CloudPackage(self.campaign_path, self.package_path,
            transport=fake or self.fake, credential_loader=lambda _: "test-credential-only",
            gate=gate or (lambda: {"observed_at": sdk.utc().isoformat(), "passed": True,
                "cpu_busy_percent": 1, "memory_available_bytes": 2*1024**3}))

    def batch(self, bid="b001", target="tianyan_sw", count=1):
        batch = {"batch_id": bid, "target": target, "shots": 1024,
            "circuits": [{"circuit_id": bid + f"_c{i}", "qcis": "X Q0\nM Q0", "measurement_order": [0]} for i in range(count)]}
        if target == "tianyan_swn":
            batch.update(noise=[{"id": 0, "noise_type": "depolarizing", "data": {"prob": 0.2, "num_qubits": 1}}],
                         rules=[{"noise_id": 0, "add_type": 0, "gates": ["x"], "qubits": [0]}])
        return batch

    def test_actual_sdk_serialization_ideal_and_noise(self):
        a = sdk.serialize_batch(self.batch(), self.package)
        b = sdk.serialize_batch(self.batch(target="tianyan_swn"), self.package)
        self.assertEqual(a["computerCode"], "tianyan_sw")
        self.assertNotIn("noise", a)
        self.assertEqual(b["nm"][0]["gates"], ["x"])
        self.assertEqual(b["noise"][0]["data"]["prob"], 0.2)
        self.assertEqual(a["shots"], 1024)
        self.assertTrue(a["is_verify"])

    def test_actual_sdk_parameter_substitution(self):
        b = self.batch()
        b["circuits"][0]["qcis"] = "RY Q0 {theta}\nM Q0"
        b.update(parameters=[["theta"]], values=[[0.25]])
        p = sdk.serialize_batch(b, self.package)
        self.assertIn("0.25", p["circuit"][0])
        self.assertNotIn("theta", p["circuit"][0])

    def test_documented_noise_diagnostic_identity_and_spellings(self):
        self.package['package_id'] = sdk.DIAGNOSTIC_PACKAGE_ID
        self.package['ledger_root'] = str(self.root / 'remote' / sdk.DIAGNOSTIC_PACKAGE_ID / 'ledger')
        self.save_package()
        app = self.app()
        b = self.batch(target='tianyan_swn')
        b['noise'] = [{'id': 0, 'noise_type': 'bitflip', 'data': {'prob': .1}},
                      {'id': 1, 'noise_type': 'phaseflip', 'data': {'prob': .1}}]
        b['rules'] = [{'noise_id': i, 'add_type': 0, 'gates': ['x'], 'qubits': [0]} for i in range(2)]
        self.assertEqual(app.prepare(b)['state'], 'PREPARED')
        frozen = app.batch('b001')
        self.assertEqual(frozen['request']['noise'], b['noise'])
        self.assertEqual(frozen['request']['nm'], b['rules'])

    def test_hardware_submit_rejected(self):
        for target in sdk.HARDWARE:
            with self.assertRaisesRegex(sdk.ContractError, "HARDWARE_SUBMISSION_UNAVAILABLE"):
                sdk.serialize_batch(self.batch(target=target), self.package)

    def test_provider_fee_flag_rechecked_before_submit(self):
        path = self.root / 'tianyan_sw_fee.json'
        evidence = json.loads(path.read_text())
        evidence['provider_is_toll_observed'] = 999
        path.write_bytes(body(evidence))
        self.package['zero_cost_evidence']['tianyan_sw']['sha256'] = sdk.digest(path.read_bytes())
        self.save_package()
        app = self.app(); app.prepare(self.batch())
        with self.assertRaisesRegex(sdk.ContractError, 'PROVIDER_FEE_FLAG_CHANGED'):
            app.submit('b001')
        self.assertFalse(any(r[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH for r in self.fake.calls))

    def test_six_circuit_batch_rejected(self):
        with self.assertRaisesRegex(sdk.ContractError, "ATOMIC_BATCH_SIZE"):
            sdk.serialize_batch(self.batch(count=6), self.package)

    def test_ideal_noise_fields_rejected(self):
        b = self.batch(); b["noise"] = []
        with self.assertRaisesRegex(sdk.ContractError, "IDEAL_NOISE_FIELDS"):
            sdk.serialize_batch(b, self.package)

    def test_invalid_qcis_and_measurement(self):
        for qcis in ("RX Q0 NaN\nM Q0", "M Q0\nX Q0", "X Q0\nM Q1", "X Q0\nM Q0\nM Q0"):
            b = self.batch(); b["circuits"][0]["qcis"] = qcis
            with self.assertRaises((sdk.ContractError, ValueError)):
                sdk.serialize_batch(b, self.package)

    def test_submit_once_query_in_new_process_identity(self):
        app = self.app(); app.prepare(self.batch()); accepted = app.submit("b001")
        self.assertEqual(accepted["query_ids"], ["2096591449966673921"])
        fresh = self.app()
        self.assertEqual(fresh.query("b001")["state"], "COMPLETED")
        before = len(self.fake.calls)
        self.assertEqual(self.app().query("b001")["state"], "COMPLETED")
        self.assertEqual(len(self.fake.calls), before)
        with self.assertRaises(sdk.ContractError):
            self.app().submit("b001")
        submits = [r for r in self.fake.calls if r[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH]
        self.assertEqual(len(submits), 1)
        for p in Path(self.package["ledger_root"]).rglob("*"):
            if p.is_file():
                self.assertNotIn(b"test-token-memory-only", p.read_bytes())
                self.assertNotIn(b"test-credential-only", p.read_bytes())

    def test_unknown_stops_other_batches_and_replay(self):
        app = self.app(); app.prepare(self.batch()); app.prepare(self.batch("b002"))
        self.fake.submit_error = True
        with self.assertRaisesRegex(sdk.ContractError, "UNKNOWN_SUBMIT_OUTCOME"):
            app.submit("b001")
        for bid in ("b001", "b002"):
            with self.assertRaises(sdk.ContractError):
                self.app().submit(bid)
        self.assertEqual(len([r for r in self.fake.calls if r[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH]), 1)

    def test_partial_ids_become_sticky(self):
        app = self.app(); app.prepare(self.batch(count=2))
        with self.assertRaisesRegex(sdk.ContractError, "UNKNOWN_SUBMIT_OUTCOME"):
            app.submit("b001")
        self.assertEqual(app.inventory()["sticky_batches"], ["b001"])

    def test_cross_batch_duplicate_id_sticky(self):
        app = self.app(); app.prepare(self.batch()); app.prepare(self.batch("b002")); app.submit("b001")
        with self.assertRaisesRegex(sdk.ContractError, "UNKNOWN_SUBMIT_OUTCOME"):
            self.app().submit("b002")
        self.assertEqual(self.app().inventory()["batches"]["b002"]["query_ids"], [])

    def test_missing_fee_proof_no_network(self):
        self.package["zero_cost_evidence"] = {}; self.save_package()
        app = self.app(); app.prepare(self.batch())
        with self.assertRaisesRegex(sdk.ContractError, "PENDING_ZERO_COST_VERIFICATION"):
            app.submit("b001")
        self.assertEqual(self.fake.calls, [])

    def test_fee_proof_expiry(self):
        p = self.root / "tianyan_sw_fee.json"; ev = json.loads(p.read_bytes())
        ev["valid_until"] = (sdk.utc()-timedelta(seconds=1)).isoformat(); p.write_bytes(body(ev))
        self.package["zero_cost_evidence"]["tianyan_sw"]["sha256"] = sdk.digest(p.read_bytes()); self.save_package()
        app = self.app(); app.prepare(self.batch())
        with self.assertRaisesRegex(sdk.ContractError, "ZERO_COST_EVIDENCE_EXPIRED"):
            app.submit("b001")

    def test_resource_gate_stale_no_submit(self):
        app = self.app(gate=lambda: {"observed_at": (sdk.utc()-timedelta(seconds=16)).isoformat(),
            "passed": True, "cpu_busy_percent": 0, "memory_available_bytes": 10*1024**3})
        app.prepare(self.batch())
        with self.assertRaisesRegex(sdk.ContractError, "RESOURCE_GATE_FAILED_OR_STALE"):
            app.submit("b001")
        self.assertFalse(any(c[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH for c in self.fake.calls))

    def test_resource_busy_even_if_passed_flag(self):
        app = self.app(gate=lambda: {"observed_at": sdk.utc().isoformat(), "passed": True,
            "cpu_busy_percent": 99, "memory_available_bytes": 10*1024**3})
        app.prepare(self.batch())
        with self.assertRaises(sdk.ContractError): app.submit("b001")

    def test_frozen_package_and_sdk_hash(self):
        app = self.app(); self.package["sdk_source_sha256"] = "f"*64; self.save_package()
        with self.assertRaises(sdk.ContractError): app.prepare(self.batch())
        with self.assertRaises(sdk.ContractError): self.app()

    def test_target_budget_reserved_at_prepare(self):
        self.package["target_budgets"]["tianyan_sw"].update(max_circuits=1, max_shots=1024)
        self.save_package(); app = self.app(); app.prepare(self.batch())
        with self.assertRaisesRegex(sdk.ContractError, "TARGET_BUDGET_EXCEEDED"):
            app.prepare(self.batch("b002"))

    def test_read_budget_and_no_relogin(self):
        self.package["max_read_requests"] = 1; self.save_package(); app = self.app()
        app.login()
        with self.assertRaisesRegex(sdk.ContractError, "LOGIN_TARGET_OR_RELOGIN"): app.login()
        with self.assertRaisesRegex(sdk.ContractError, "READ_REQUEST_BUDGET"): app.discover("tianyan_sw")

    def test_hardware_read_config_only(self):
        result = self.app().observe("config", "tianyan-287")
        self.assertEqual(result["state"], "DEVICE_CONFIG_OBSERVED")
        self.assertFalse(any(c[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH for c in self.fake.calls))

    def test_observation_package_has_separate_ledger_and_no_submit(self):
        self.package["package_id"] = sdk.OBSERVATION_ID
        self.package["allowed_actions"] = ["LOGIN", "DISCOVER", "READ_CONFIG"]
        self.package["ledger_root"] = str(self.root / "remote" / sdk.OBSERVATION_ID / "ledger")
        self.save_package(); app = self.app()
        self.assertEqual(app.observe("quota", "tianyan_sw")["zero_cost_status"], "PENDING_ZERO_COST_VERIFICATION")
        with self.assertRaisesRegex(sdk.ContractError, "REFERENCE_PACKAGE_REQUIRED"):
            app.prepare(self.batch())

    def test_cross_process_claim_allows_one_submission(self):
        import multiprocessing
        app = self.app(); app.prepare(self.batch())
        ctx = multiprocessing.get_context("fork")
        counter = ctx.Value("i", 0); outputs = ctx.Queue()
        def run():
            class SharedFake(FakeExchange):
                def __call__(self, method, path, headers, payload):
                    if path == sdk.TianYanPlatform.SUBMIT_EXP_PATH:
                        with counter.get_lock(): counter.value += 1
                    return super().__call__(method, path, headers, payload)
            try: outputs.put(self.app(fake=SharedFake()).submit("b001")["state"])
            except sdk.ContractError as error: outputs.put(error.code)
        processes = [ctx.Process(target=run) for _ in range(2)]
        for process in processes: process.start()
        for process in processes:
            process.join(10)
            self.assertEqual(process.exitcode, 0)
        states = [outputs.get(timeout=2) for _ in range(2)]
        self.assertEqual(counter.value, 1)
        self.assertIn("QUERY_ID_PERSISTED", states)

    def test_completed_result_tamper_detected(self):
        app = self.app(); app.prepare(self.batch()); app.submit("b001"); self.app().query("b001")
        path = Path(self.package["ledger_root"])/"results/2096591449966673921.json"
        path.write_bytes(b"{}")
        with self.assertRaisesRegex(sdk.ContractError, "COMPLETED_RESULT_CHANGED"):
            self.app().query("b001")

    def test_quota_observation_preserves_pending_status(self):
        self.assertEqual(self.app().observe("quota", "tianyan_swn")["zero_cost_status"], "PENDING_ZERO_COST_VERIFICATION")

    def test_pending_query_recovery(self):
        app = self.app(); app.prepare(self.batch()); app.submit("b001")
        self.fake.pending = True
        self.assertEqual(self.app().query("b001")["state"], "PENDING")
        self.fake.pending = False
        self.assertEqual(self.app().query("b001")["state"], "COMPLETED")

    def test_reconcile_persisted_response_after_receipt_crash(self):
        app = self.app(); app.prepare(self.batch())
        with mock.patch.object(app, "persist_ids", side_effect=OSError()):
            with self.assertRaises(sdk.ContractError): app.submit("b001")
        self.assertEqual(self.app().reconcile("b001")["state"], "QUERY_ID_PERSISTED")
        self.assertEqual(self.app().query("b001")["state"], "COMPLETED")
        self.assertEqual(len([r for r in self.fake.calls if r[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH]), 1)

    def test_raw_result_validation(self):
        circuit = {"circuit_id": "two", "measurement_order": [5, 2]}
        row = {"experimentTaskId": "123", "resultStatus": [["Q5", "Q2"], [1, 0], [0, 1]],
               "probability": {"10": .5, "01": .5}}
        payload = {"data": {"experimentResultModelList": [row]}}
        out = sdk.validate_results(payload, ["123"], [circuit], 2)
        self.assertEqual(out["123"]["counts"], {"10": 1, "01": 1})
        for field, value in (("resultStatus", [[2, 5], [1, 0], [0, 1]]),
                             ("resultStatus", [[5, 2], [1, 0]]),
                             ("resultStatus", [[5, 2], [True, 0], [0, 1]]),
                             ("probability", {"10": 1}), ("experimentTaskId", "999")):
            changed = dict(row); changed[field] = value
            with self.assertRaises(sdk.ContractError):
                sdk.validate_results({"data": {"experimentResultModelList": [changed]}}, ["123"], [circuit], 2)

    def test_redirect_response_is_not_followed(self):
        app = self.app(); app.prepare(self.batch()); self.fake.status = 302
        with self.assertRaisesRegex(sdk.ContractError, "UNKNOWN_SUBMIT_OUTCOME"): app.submit("b001")
        self.assertEqual(len([r for r in self.fake.calls if r[1] == sdk.TianYanPlatform.SUBMIT_EXP_PATH]), 1)

    def test_asymmetric_sdk_probability_axis(self):
        circuit={"circuit_id":"x0","measurement_order":[0,1,2,3,4,5]}
        row={"experimentTaskId":"123","resultStatus":[[0,1,2,3,4,5],[1,0,0,0,0,0]],
             "probability":{"000001":1.0}}
        out=sdk.validate_results({"data":{"experimentResultModelList":[row]}},["123"],[circuit],1)
        self.assertEqual(out['123']['counts'],{'100000':1})
        self.assertEqual(out['123']['provider_probability_columns_left_to_right'],[5,4,3,2,1,0])
        row['probability']={'100000':1.0}
        with self.assertRaisesRegex(sdk.ContractError,'PROBABILITY_COUNTS_MISMATCH'):
            sdk.validate_results({"data":{"experimentResultModelList":[row]}},["123"],[circuit],1)

    def test_credential_metadata_before_read_and_symlink(self):
        home = self.root / "home"; (home/"Downloads").mkdir(parents=True)
        p = home/"Downloads/.env"; p.write_text("TIANYAN176_CONNECTION_KEY=offline-fixture\n"); p.chmod(0o644)
        with mock.patch.object(Path, "home", return_value=home):
            with self.assertRaisesRegex(sdk.ContractError, "CREDENTIAL_METADATA"): sdk.load_credential("TIANYAN176_CONNECTION_KEY")
            p.chmod(0o600)
            self.assertEqual(sdk.load_credential("TIANYAN176_CONNECTION_KEY"), "offline-fixture")
            p.rename(home/"fixture"); p.symlink_to(home/"fixture")
            with self.assertRaises(OSError): sdk.load_credential("TIANYAN176_CONNECTION_KEY")

    def test_direct_transport_pins_host_tls_and_one_request(self):
        con = mock.Mock(); response = mock.Mock(); response.status = 302; response.read.return_value = b"{}"; con.getresponse.return_value = response
        with mock.patch.object(sdk.http.client, "HTTPSConnection", return_value=con) as factory:
            with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://invalid.invalid:1"}):
                code, _ = sdk.DirectTLS()("GET", sdk.TianYanPlatform.MACHINE_LIST_PATH, {}, None)
            self.assertEqual(code, 302); self.assertEqual(con.request.call_count, 1)
            self.assertEqual(factory.call_args.args[0], "qc.zdxlz.com")
            self.assertTrue(factory.call_args.kwargs["context"].check_hostname)
            self.assertEqual(factory.call_args.kwargs["context"].verify_mode, sdk.ssl.CERT_REQUIRED)


if __name__ == "__main__":
    unittest.main()

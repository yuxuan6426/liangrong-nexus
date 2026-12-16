"""Offline adversarial checks for query-only recovery; no real credentials or network."""
from datetime import timedelta
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import cloud_query_recovery as r

sdk = r.sdk
CODE = Path(r.__file__).parent
KEY = "offline-key-never-persist"
TOKEN = "offline-token-never-persist"


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(sdk.canonical(value))


class Exchange:
    def __init__(self, test, mode="complete"):
        self.test = test
        self.mode = mode
        self.calls = []
        self.queries = 0

    def __call__(self, method, path, headers, body):
        ledger = sdk.read_json(self.test.new / "read_ledger.json")
        sequence = ledger["reads_reserved"]
        intent = self.test.new / "reads" / f"{sequence:06d}.intent.json"
        self.test.assertTrue(intent.exists())  # Durable reservation before any actual exchange.
        self.test.assertEqual(len(list((self.test.new / "network_gates" / f"{sequence:06d}").glob("*.json"))), 1)
        self.calls.append((method, path, body))
        if self.mode == "transport":
            raise TimeoutError("private provider text must not escape")
        if path == sdk.TianYanPlatform.LOGIN_PATH:
            return 200, sdk.canonical({"code": 0, "data": {"access_token": TOKEN}})
        self.test.assertEqual(path, sdk.TianYanPlatform.QUERY_EXP_PATH)
        ids = json.loads(body)["query_ids"]
        self.test.assertEqual(ids, self.test.rows[0]["query_ids"])
        self.queries += 1
        selected = [] if self.mode == "pending" else ids[:1] if self.mode in ("partial", "change") and self.queries == 1 else ids
        rows = []
        for qid in selected:
            bits = [1, 0, 0, 0, 0, 0]
            if self.mode == "change" and self.queries > 1 and qid == ids[0]:
                bits = [0, 0, 0, 0, 0, 0]
            row = {"queryId": qid, "status": "COMPLETED",
                   "resultStatus": [list(range(6))] + [bits] * (1023 if self.mode == "shots" else 1024),
                   "probability": {"".join(str(x) for x in reversed(bits)): 1.}}
            if self.mode == "axis":
                row["resultStatus"][0] = list(reversed(range(6)))
            rows.append(row)
        return 200, sdk.canonical({"code": 0, "data": {"experimentResultModelList": rows}})


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.campaign = Path(self.tmp.name) / "campaign"
        self.source = self.campaign / r.RELATIVE_CLOUD / "s00"
        self.new = self.campaign / r.RELATIVE_CLOUD / "query_recovery_v1/s00"
        self.impl = self.campaign / "implementation/recovery"
        self.oldimpl = self.campaign / "implementation/original"
        for directory in (self.impl, self.oldimpl):
            directory.mkdir(parents=True)
            for name in r.OWNED_FILES:
                (directory / name).write_bytes((CODE / name).read_bytes())
        for obj, key, value in ((r, "CAMPAIGN", self.campaign), (r, "__file__", str(self.impl / "cloud_query_recovery.py")),
                                (sdk, "__file__", str(self.impl / "cloud_sdk.py")), (sdk, "CODE", self.impl / "cloud_sdk.py"),
                                (sdk, "SCHEMA", self.impl / "cloud_sdk_schema.json"),
                                (r.gates, "__file__", str(self.impl / "cloud_noise_reproduction_v4.py"))):
            patcher = patch.object(obj, key, value); patcher.start(); self.addCleanup(patcher.stop)
        patcher = patch.object(r, "process_identity", return_value=None);patcher.start();self.addCleanup(patcher.stop)
        patcher = patch.object(sdk, "resource_gate", side_effect=lambda: {"passed": True, "observed_at": sdk.utc().isoformat()})
        patcher.start();self.addCleanup(patcher.stop)
        self.issued = sdk.utc() - timedelta(seconds=5)
        pid = "E07_hwmatched_noise_20260908_v2_s00"
        self.oldledger = self.campaign / pid / "ledger"
        campaign = {"campaign_id": sdk.CAMPAIGN_ID, "source_commit": "a"*40, "remote_root": str(self.campaign)}
        cp = self.campaign / "inputs/campaign.json";put(cp, campaign)
        sdkident = sdk.sdk_identity()
        package = {"package_id": pid, "campaign_id": sdk.CAMPAIGN_ID, "source_commit": "a"*40,
                   "campaign_sha256": r.digest(cp), "ledger_root": str(self.oldledger),
                   "sdk_source_sha256": sdkident["source_sha256"], "implementation_hashes": sdkident["implementation_hashes"],
                   "max_qubits": 6, "target_budgets": {"tianyan_swn": {"max_circuits":65,"max_shots":66560,"shots_per_circuit":1024}}}
        put(self.source / "package.json", package)
        put(self.source / "authorization.json", {"run_id":"hardware_matched_reference_20260908_v2_s00","target":"tianyan_swn","credential_name":"TIANYAN176_CONNECTION_KEY"})
        original_spec = {"run_id":"hardware_matched_reference_20260908_v2_s00","target":"tianyan_swn","source_commit":"a"*40,
                         "credential_name":"TIANYAN176_CONNECTION_KEY","data_epoch":"hardware-matched-noise-production-20260908-v2",
                         "campaign_path":str(cp),"authorization_sha256":r.digest(self.source/"authorization.json"),
                         "implementation_root":str(self.oldimpl),
                         "implementation_sha256":{n:r.digest(self.oldimpl/n) for n in r.OWNED_FILES}}
        put(self.source/"run_identity.json",original_spec)
        self.rows = []; oldrows = []; entries = {}; accepted = {}
        qcis = "X Q0\n" + "\n".join(f"M Q{q}" for q in range(6))
        for i in range(13):
            bid = f"matched_s00_b{i:03d}";ids=[str(2000000000000000000+i*5+j) for j in range(5)]
            circuits=[{"circuit_id":f"c{i*5+j:03d}","qcis":qcis,"measurement_order":list(range(6))} for j in range(5)]
            batch={"batch_id":bid,"target":"tianyan_swn","shots":1024,"circuits":circuits,
                   "noise":[{"id":0,"noise_type":"depolarizing","data":{"prob":.002,"num_qubits":1}}],
                   "rules":[{"noise_id":0,"add_type":1,"gates":["x"]}]}
            request=sdk.serialize_batch(batch,package);request_sha=sdk.digest(sdk.canonical(request))
            bp=self.source/"batches"/(bid+".json");put(bp,batch)
            fp=self.oldledger/"batches"/(bid+".json")
            put(fp,{"batch":batch,"request":request,"request_sha256":request_sha,"package_sha256":r.digest(self.source/"package.json")})
            results={}
            originals=[]
            if i:
                for j,qid in enumerate(ids):
                    result={"circuit_id":circuits[j]["circuit_id"],"query_id":qid,"target":"tianyan_swn","shots":1024,
                            "request_sha256":request_sha,"scientific_status":"REAL_CLOUD_SIMULATOR_RESULT",
                            "measurement_order":list(range(6)),"bitstring_columns_left_to_right":list(range(6)),
                            "provider_probability_columns_left_to_right":list(reversed(range(6))),
                            "counts":{"100000":1024},"probabilities":{"100000":1.}}
                    rp=self.oldledger/"results"/(qid+".json");put(rp,result)
                    results[qid]=r.digest(rp);originals.append({"query_id":qid,"path":str(rp),"sha256":r.digest(rp)})
            row={"batch_id":bid,"query_ids":ids,"circuit_ids":[c["circuit_id"] for c in circuits],
                 "prepared_path":str(fp),"prepared_sha256":r.digest(fp),"batch_path":str(bp),"batch_sha256":r.digest(bp),
                 "request_sha256":request_sha,"original_results":originals}
            self.rows.append(row);oldrows.append({"batch_id":bid,"circuits":5,"sha256":r.digest(bp)})
            entries[bid]={"state":"COMPLETED" if i else "PENDING","query_ids":ids,"circuit_ids":row["circuit_ids"],
                          "circuit_count":5,"shots":5120,"freeze_sha256":r.digest(fp),"request_sha256":request_sha,"result_sha256":results}
            accepted.update({qid:{"batch_id":bid,"ordinal":j} for j,qid in enumerate(ids)})
        put(self.source/"manifest.json",{"batches":oldrows,"circuit_count":65})
        put(self.oldledger/"ledger.json",{"package_sha256":r.digest(self.source/"package.json"),
             "campaign_id":sdk.CAMPAIGN_ID,"batches":entries,"query_ids":accepted})
        predecessor={"job_id":"hwmatched_cloud_v2_s00_run","pid":123456,"process_start_ticks":"123",
                     "supervisor_pid":123457,"supervisor_start_ticks":"124"}
        jp=self.campaign/"jobs"/predecessor["job_id"]/"state.json";put(jp,{**predecessor,"state":"COMPLETED"})
        terminal=self.source/"query_limit.json";put(terminal,{"run_id":original_spec["run_id"],"state":"KNOWN_IDS_STILL_PENDING"})
        self.auth={"schema_version":"qf.AuthorizationEnvelope.cloud-query-recovery.v1","authorized":True,
            "run_id":f"{r.RUN_PREFIX}_s00","allowed_actions":["LOGIN","QUERY"],"target":"tianyan_swn",
            "credential_name":"TIANYAN176_CONNECTION_KEY","issued_at":self.issued.isoformat(),
            "expires_at":(self.issued+timedelta(hours=12)).isoformat(),"max_read_requests":4096,"max_submit_requests":0,
            "max_new_circuits":0,"max_new_shots":0,"incremental_spend_max":0,"cpu_slots_global_max":16,
            "memory_mib_global_max":24576,"query_sweeps_max":120,"query_cadence_seconds":300}
        self.manifest={"schema_version":"qf.cloud-query-recovery-manifest.v1","run_id":self.auth["run_id"],
            "source_package_id":pid,"source_run_id":original_spec["run_id"],"target":"tianyan_swn",
            "circuit_count":65,"shots_each":1024,"query_sweeps_max":120,"query_cadence_seconds":300,
            "parents":{k:{"path":str(p),"sha256":r.digest(p)} for k,p in {
                "run_identity":self.source/"run_identity.json","authorization":self.source/"authorization.json",
                "package":self.source/"package.json","manifest":self.source/"manifest.json","ledger":self.oldledger/"ledger.json",
                "job_state":jp,"worker_terminal":terminal}.items()},
            "batches":self.rows,"predecessor":predecessor,"shared_stop_path":str(self.new.parent/"STOP.json")}
        admission={"schema_version":"qf.cloud-query-recovery-admission.v1","state":"PASS","observed_at":self.issued.isoformat(),
                   "source_job_state_sha256":r.digest(jp),"predecessor_not_live":True,"active_registered_job_ids":[]}
        put(self.new/"admission.json",admission)
        self.spec={"schema_version":"qf.cloud-query-recovery-run.v1","run_id":self.auth["run_id"],"data_epoch":r.DATA_EPOCH,
             "experiment_id":"E07","source_commit":"a"*40,"workspace_commit":"b"*40,"target":"tianyan_swn",
             "credential_name":"TIANYAN176_CONNECTION_KEY","campaign_root":str(self.campaign),"recovery_root":str(self.new),
             "source_shard":str(self.source),"source_ledger_root":str(self.oldledger),
             "admission_sha256":r.digest(self.new/"admission.json"),"implementation_root":str(self.impl),
             "implementation_sha256":{n:r.digest(self.impl/n) for n in r.OWNED_FILES}}
        self.freeze()
        self.original_bytes={str(p):p.read_bytes() for p in self.campaign.rglob("*") if p.is_file() and not p.is_relative_to(self.new)}
        self.loads=[]
        self.loader=lambda name:self.loads.append(name) or KEY

    def freeze(self):
        put(self.new/"authorization.json",self.auth);put(self.new/"manifest.json",self.manifest)
        self.spec["authorization_sha256"]=r.digest(self.new/"authorization.json")
        self.spec["manifest_sha256"]=r.digest(self.new/"manifest.json")
        put(self.new/"run_identity.json",self.spec)

    def execute(self,mode="complete",sleeps=None):
        exchange=Exchange(self,mode)
        result=r.execute(self.new/"run_identity.json",credential_loader=self.loader,transport=exchange,
                         sleeper=lambda seconds:(sleeps.append(seconds) if sleeps is not None else None))
        return result,exchange

    def test_partial_then_complete_preserves_originals_and_secrets_and_gate_lineage(self):
        sleeps=[];result,exchange=self.execute("partial",sleeps)
        self.assertEqual((result["state"],result["completed_circuits"],result["original_results"],result["recovery_results"]),("COMPLETED",65,60,5))
        self.assertEqual(len(exchange.calls),4);self.assertEqual(sleeps,[300])
        for name,body in self.original_bytes.items():self.assertEqual(Path(name).read_bytes(),body)
        for p in self.new.rglob("*"):
            if p.is_file():
                self.assertNotIn(KEY.encode(),p.read_bytes());self.assertNotIn(TOKEN.encode(),p.read_bytes())
        ledger=sdk.read_json(self.new/"read_ledger.json")
        self.assertEqual(len(ledger["result_sha256"]),5);self.assertEqual(len(ledger["original_results"]),60)
        for receipt in (self.new/"reads").glob("*.receipt.json"):
            rr=sdk.read_json(receipt)
            self.assertEqual(r.digest(Path(rr["resource_gate_path"])),rr["resource_gate_sha256"])
            self.assertIn("manifest_sha256",rr);self.assertIn("source_package_sha256",rr)
        with self.assertRaisesRegex(sdk.ContractError,"FRESH_RECOVERY_REQUIRED"):self.execute()

    def test_expired_or_altered_authorization_rejected_before_credential(self):
        self.auth["issued_at"]=(sdk.utc()-timedelta(hours=13)).isoformat()
        self.auth["expires_at"]=(sdk.timestamp(self.auth["issued_at"])+timedelta(hours=12)).isoformat()
        self.freeze()
        with self.assertRaisesRegex(sdk.ContractError,"AUTHORIZATION_EXPIRED"):self.execute()
        self.assertEqual(self.loads,[])
        self.auth["allowed_actions"].append("SUBMIT");self.freeze()
        with self.assertRaisesRegex(sdk.ContractError,"QUERY_ONLY_AUTHORIZATION"):self.execute()

    def test_live_predecessor_changed_source_and_partial_ids_rejected(self):
        with patch.object(r,"process_identity",return_value="123"):
            with self.assertRaisesRegex(sdk.ContractError,"PREDECESSOR_STILL_LIVE"):self.execute()
        self.assertEqual(self.loads,[])
        self.rows[0]["query_ids"]=self.rows[0]["query_ids"][:4];self.freeze()
        with self.assertRaisesRegex(sdk.ContractError,"ORIGINAL_FIVE_IDS_REQUIRED"):self.execute()

    def test_changed_source_and_ordinal_map_rejected(self):
        lp=self.oldledger/"ledger.json";ledger=sdk.read_json(lp)
        ledger["query_ids"][self.rows[0]["query_ids"][0]]["ordinal"]=4;put(lp,ledger)
        with self.assertRaisesRegex(sdk.ContractError,"FROZEN_PARENT_SHA"):self.execute()
        self.manifest["parents"]["ledger"]["sha256"]=r.digest(lp);self.freeze()
        with self.assertRaisesRegex(sdk.ContractError,"ORIGINAL_ID_COVERAGE"):self.execute()

    def test_arbitrary_action_and_query_ids_cannot_consume_budget(self):
        context=r.validate(self.new/"run_identity.json")
        client=r.Recovery(context,self.loader,Exchange(self))
        for action in ("SUBMIT","DISCOVER","READ_CONFIG"):
            with self.assertRaisesRegex(sdk.ContractError,"READ_ONLY_ACTION"):client.request(action,{},KEY)
        with self.assertRaisesRegex(sdk.ContractError,"QUERY_ORIGINAL_ID_SCOPE"):
            client.request("QUERY",{"query_ids":["999"]},KEY,TOKEN)
        self.assertEqual(client.ledger["reads_reserved"],0)

    def test_read_cap_enforced_before_network(self):
        context=r.validate(self.new/"run_identity.json")
        exchange=Exchange(self);client=r.Recovery(context,self.loader,exchange)
        client.ledger["reads_reserved"]=4096
        with self.assertRaisesRegex(sdk.ContractError,"READ_REQUEST_BUDGET"):
            client.request("LOGIN",{},KEY)
        self.assertEqual(exchange.calls,[])

    def test_pending_has_exact_120_sweeps_and_no_resubmission(self):
        sleeps=[];result,exchange=self.execute("pending",sleeps)
        self.assertEqual(result["state"],"KNOWN_IDS_STILL_PENDING")
        self.assertEqual(result["sweep"],120);self.assertEqual(result["reads_reserved"],240)
        self.assertEqual(sleeps,[300]*119)
        self.assertEqual(exchange.queries,120);self.assertEqual(len(exchange.calls),240)
        self.assertTrue(all(x[1] in (sdk.TianYanPlatform.LOGIN_PATH,sdk.TianYanPlatform.QUERY_EXP_PATH) for x in exchange.calls))
        self.assertFalse((self.new.parent/"STOP.json").exists())

    def test_changed_results_stop_globally(self):
        result,_=self.execute("change")
        self.assertEqual((result["state"],result["code"]),("STOPPED","RESULT_CHANGED"))
        self.assertTrue((self.new.parent/"STOP.json").exists())

    def test_wrong_shots_stop_globally(self):
        result,_=self.execute("shots")
        self.assertEqual((result["state"],result["code"]),("STOPPED","RAW_SHOT_COUNT"))
        self.assertTrue((self.new.parent/"STOP.json").exists())

    def test_wrong_axis_stop_globally(self):
        result,_=self.execute("axis")
        self.assertEqual((result["state"],result["code"]),("STOPPED","MEASUREMENT_ORDER_MISMATCH"))
        self.assertTrue((self.new.parent/"STOP.json").exists())

    def test_transport_error_stops_only_own_shard_and_no_replay(self):
        result,exchange=self.execute("transport")
        self.assertEqual((result["state"],result["code"]),("STOPPED","READ_INTERRUPTED"))
        self.assertEqual(len(exchange.calls),1)
        self.assertFalse((self.new.parent/"STOP.json").exists())

    def test_expiry_during_resource_gate_prevents_actual_exchange(self):
        now=sdk.utc();self.auth["issued_at"]=(now-timedelta(hours=12)+timedelta(seconds=1)).isoformat()
        self.auth["expires_at"]=(now+timedelta(seconds=1)).isoformat();self.freeze()
        def expire_gate():
            future=now+timedelta(seconds=2)
            self.clock.return_value=future
            return {"passed":True,"observed_at":future.isoformat()}
        with patch.object(sdk,"utc",return_value=now) as self.clock,patch.object(sdk,"resource_gate",side_effect=expire_gate):
            result,exchange=self.execute()
        self.assertEqual((result["state"],result["code"]),("STOPPED","AUTHORIZATION_EXPIRED_OR_ACTION"))
        self.assertEqual(exchange.calls,[])
        self.assertFalse((self.new.parent/"STOP.json").exists())

    def test_rehashed_duplicate_imported_ids_are_rejected(self):
        self.rows[1]["query_ids"] = list(self.rows[0]["query_ids"])
        lp = self.oldledger / "ledger.json"; value = sdk.read_json(lp)
        value["batches"][self.rows[1]["batch_id"]]["query_ids"] = self.rows[1]["query_ids"]
        put(lp, value); self.manifest["parents"]["ledger"]["sha256"] = r.digest(lp); self.freeze()
        with self.assertRaisesRegex(sdk.ContractError, "DUPLICATE_QUERY_ID_OR_AXIS"): self.execute()
        self.assertEqual(self.loads, [])

    def test_source_campaign_bytes_are_bound_before_credentials(self):
        cp = self.campaign / "inputs/campaign.json"
        value = sdk.read_json(cp); value["source_commit"] = "c" * 40; put(cp, value)
        with self.assertRaisesRegex(sdk.ContractError, "FROZEN_PARENT_SHA"): self.execute()
        self.assertEqual(self.loads, [])

    def test_stale_resource_sample_never_reaches_transport(self):
        with patch.object(sdk, "resource_gate", return_value={"passed": True, "observed_at": (sdk.utc()-timedelta(seconds=16)).isoformat()}):
            result, exchange = self.execute()
        self.assertEqual((result["state"], result["code"]), ("STOPPED", "RESOURCE_GATE_STALE"))
        self.assertEqual(exchange.calls, [])


if __name__=="__main__":unittest.main()

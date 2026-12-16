"""Offline tamper/axis checks for the strict matched-cloud auditor."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import cloud_matched_audit as a
import cloud_sdk as sdk

class CloudMatchedAuditTests(unittest.TestCase):
    def test_snapshot_bytes_are_checked_and_unsafe_manifest_paths_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            body=sdk.canonical({"code":0,"data":{"marker":"original"}})
            (root/"raw.json").write_bytes(body)
            manifest={"status":"PASS","remote_root":"/frozen/campaign","files":[{"path":"raw.json","sha256":sdk.digest(body),"bytes":len(body)}],"file_count":1,"bytes":len(body)}
            (root/"retrieval_manifest.json").write_bytes(sdk.canonical(manifest))
            self.assertEqual(a.Snapshot(root).read("raw.json")["data"]["marker"],"original")
            (root/"raw.json").write_bytes(body.replace(b"original",b"tampered"))
            with self.assertRaisesRegex(a.AuditError,"RETRIEVAL_SHA_OR_BYTES"):a.Snapshot(root)
            manifest["files"][0]["path"]="../outside.json"
            (root/"retrieval_manifest.json").write_bytes(sdk.canonical(manifest))
            with self.assertRaisesRegex(a.AuditError,"UNSAFE"):a.Snapshot(root)

    def test_raw_header_and_parsed_count_axis_must_match(self):
        circuits=[{"circuit_id":"tianyan-287__qaoa_0000","measurement_order":list(range(6)),"qcis":"X Q0\n"+"\n".join(f"M Q{q}" for q in range(6))}]
        payload={"code":0,"data":{"experimentResultModelList":[{"queryId":"123","status":"COMPLETED",
                 "resultStatus":[list(range(6))]+[[1,0,0,0,0,0] for _ in range(1024)],"probability":{"000001":1.}}]}}
        parsed=sdk.validate_results(payload,["123"],circuits,1024)["123"]
        saved={**parsed,"target":"tianyan_swn","request_sha256":"abc","scientific_status":"REAL_CLOUD_SIMULATOR_RESULT"}
        a.validate_saved_result(parsed,saved,"tianyan_swn","abc")
        wrong=copy.deepcopy(payload);wrong["data"]["experimentResultModelList"][0]["resultStatus"][0]=list(reversed(range(6)))
        with self.assertRaisesRegex(sdk.ContractError,"MEASUREMENT_ORDER_MISMATCH"):sdk.validate_results(wrong,["123"],circuits,1024)
        wrong=copy.deepcopy(saved);wrong["counts"]={"000001":1024}
        with self.assertRaisesRegex(a.AuditError,"RAW_TO_SAVED"):a.validate_saved_result(parsed,wrong,"tianyan_swn","abc")
        wrong=copy.deepcopy(payload);wrong["data"]["experimentResultModelList"][0]["resultStatus"].pop()
        with self.assertRaisesRegex(sdk.ContractError,"RAW_SHOT_COUNT"):sdk.validate_results(wrong,["123"],circuits,1024)

    def test_rehashed_wrong_circuit_noise_or_duplicate_ids_cannot_pass(self):
        qcis="X Q0\nCZ Q0 Q1\n"+"\n".join(f"M Q{q}" for q in range(6))
        noise,rules=a.expected_noise(a.local.NOISE_MODEL,{"x","cz"})
        circuits=[{"circuit_id":f"tianyan-287__qaoa_{i:04d}","qcis":qcis,"measurement_order":list(range(6))} for i in range(5)]
        inputs={r["circuit_id"]:{"qcis_no_terminal_newline":qcis,"canonical_qcis_sha256":sdk.digest(qcis.encode()),"measurement_order":list(range(6))} for r in circuits}
        batch={"batch_id":"matched_s00_b000","target":"tianyan_swn","shots":1024,"circuits":circuits,"noise":noise,"rules":rules}
        a.validate_batch_lineage(batch,inputs,noise,rules)
        changed=copy.deepcopy(batch);changed["circuits"][0]["qcis"]=qcis.replace("X Q0","X Q1")
        # Updating a request or retrieval hash cannot change the trusted local reference.
        self.assertNotEqual(sdk.digest(sdk.canonical(changed)),sdk.digest(sdk.canonical(batch)))
        with self.assertRaisesRegex(a.AuditError,"CANONICAL_QCIS_BINDING"):a.validate_batch_lineage(changed,inputs,noise,rules)
        changed=copy.deepcopy(batch);changed["noise"][1]["data"]["num_qubits"]=1
        with self.assertRaisesRegex(a.AuditError,"NOISE_RULE_BINDING"):a.validate_batch_lineage(changed,inputs,noise,rules)
        changed=copy.deepcopy(batch);changed["rules"][1]["add_type"]=0
        with self.assertRaisesRegex(a.AuditError,"NOISE_RULE_BINDING"):a.validate_batch_lineage(changed,inputs,noise,rules)
        records=[{"circuit_id":str(i),"query_id":str(10000+i),"shots":1024} for i in range(1000)]
        a.validate_coverage(records,{str(i) for i in range(1000)})
        records[-1]["query_id"]=records[0]["query_id"]
        with self.assertRaisesRegex(a.AuditError,"GLOBAL_QUERY_ID_DUPLICATE"):a.validate_coverage(records,{str(i) for i in range(1000)})
        with self.assertRaisesRegex(a.AuditError,"CIRCUIT_COUNT"):a.validate_coverage(records[:-1],{str(i) for i in range(1000)})


    def test_v2_parent_manifest_sha_and_finite_package_namespace(self):
        with tempfile.TemporaryDirectory() as directory:
            cloud=Path(directory)/"cloud"; fresh=cloud/"production_v2";fresh.mkdir(parents=True)
            sdk.write_once(cloud/"production_budget_freeze.json",{})
            original={"circuits":1000,"parent_manifest_sha256":"reference",
                      "budget_sha256":a.sha(cloud/"production_budget_freeze.json"),
                      "shards":[{"shard":f"s{i:02d}","circuits":65 if i<8 else 60,
                                 "package_id":a.production_package_id("v1",f"s{i:02d}")} for i in range(16)]}
            sdk.write_once(cloud/"production_manifest.json",original)
            parent_sha=a.sha(cloud/"production_manifest.json")
            production={"production_revision":"v2","circuits":1000,
                        "parent_manifest_sha256":"reference","parent_production_manifest_sha256":parent_sha}
            budget={"parent_production_manifest_sha256":parent_sha,"query_sweeps_max":120,
                    "query_requests_per_batch_max":120,"query_cadence_seconds":60,
                    "old_production_authorization_consumed":False}
            revision,parent=a.production_revision(fresh,production,budget,cloud)
            self.assertEqual(revision,"v2");self.assertEqual(parent,original)
            self.assertEqual(a.production_revision(cloud,original,{},cloud),("v1",None))
            self.assertEqual(a.production_package_id("v2","s15"),"E07_hwmatched_noise_20260908_v2_s15")
            with self.assertRaisesRegex(a.AuditError,"FINITE_PRODUCTION_IDENTITY"):
                a.production_package_id("v2","s16")
            changed=dict(production,parent_production_manifest_sha256="0"*64)
            with self.assertRaisesRegex(a.AuditError,"PARENT_PRODUCTION_MANIFEST_SHA"):
                a.production_revision(fresh,changed,budget,cloud)
            with self.assertRaisesRegex(a.AuditError,"PRODUCTION_REVISION"):
                a.production_revision(fresh,dict(production,production_revision="v3"),budget,cloud)

    def test_v2_parent_path_and_byte_identity_cannot_be_relabelled(self):
        with tempfile.TemporaryDirectory() as directory:
            cloud=Path(directory)/"cloud"; old=cloud/"s00"; fresh=cloud/"production_v2/s00"
            batch={"batch_id":"b000","marker":"frozen-input"}
            for location in (old,fresh):sdk.write_once(location/"batches/b000.json",batch)
            rows=[{"batch_id":"b000","circuits":5,"sha256":a.sha(old/"batches/b000.json")}]
            original={"batches":rows,"circuit_count":5,
                      "shared_stop_path":"/campaign/hardware_matched_reference_v1/cloud/production_STOP.json",
                      "parent_reference":{"sha256":"reference"}}
            sdk.write_once(old/"manifest.json",original)
            production={"shards":[{"shard":"s00","package_id":a.production_package_id("v1","s00"),
                                   "circuits":5,"manifest_sha256":a.sha(old/"manifest.json")}]}
            sdk.write_once(cloud/"production_manifest.json",production)
            manifest={"batches":rows,"circuit_count":5,"query_sweeps_max":120,"query_cadence_seconds":60,
                      "parent_reference":{"sha256":"reference",
                        "original_manifest_path":"/campaign/hardware_matched_reference_v1/cloud/s00/manifest.json",
                        "original_manifest_sha256":a.sha(old/"manifest.json"),
                        "original_production_manifest_sha256":a.sha(cloud/"production_manifest.json")}}
            result=a.validate_v2_shard_parent(cloud,fresh,"s00",manifest,production)
            self.assertEqual(result["byte_identical_batches"],1)
            changed=copy.deepcopy(manifest)
            changed["parent_reference"]["original_manifest_path"]=changed["parent_reference"]["original_manifest_path"].replace("/s00/","/s01/")
            with self.assertRaisesRegex(a.AuditError,"ORIGINAL_REMOTE_MANIFEST_PATH"):
                a.validate_v2_shard_parent(cloud,fresh,"s00",changed,production)
            # Even semantically identical JSON reformatting breaks the original byte freeze.
            (fresh/"batches/b000.json").write_text(json.dumps(batch,indent=2))
            with self.assertRaisesRegex(a.AuditError,"NEW_OLD_BATCH_BYTES_CHANGED"):
                a.validate_v2_shard_parent(cloud,fresh,"s00",manifest,production)

    def test_cli_preserves_legacy_default_and_selects_v2_output(self):
        import contextlib,io
        from unittest.mock import patch
        result={"status":"PASS","circuit_count":1000,"valid_shots":1024000,
                "local_reference_manifest_sha256":"reference"}
        base=["audit","--snapshot","/run/snapshot","--local-reference","/run/local_reference/manifest.json"]
        for extra,plan,output in [([],None,"/run/cloud/production_audit/audit.json"),
             (["--cloud-plan","/run/cloud/production_v2"],Path("/run/cloud/production_v2"),
              "/run/cloud/production_v2/production_audit/audit.json")]:
            with self.subTest(extra=extra),patch.object(sys,"argv",base+extra),                  patch.object(a,"audit",return_value=result) as call,contextlib.redirect_stdout(io.StringIO()):
                a.main()
            self.assertEqual(call.call_args.kwargs["cloud_plan_path"],plan)
            self.assertEqual(call.call_args.args[2],Path(output))

if __name__=="__main__":unittest.main()

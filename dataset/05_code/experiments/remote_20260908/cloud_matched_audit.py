"""Strict offline lineage audit for the 1000 matched cloud-noise circuits.

Inputs: terminal fetch.py snapshot and the frozen local_reference manifest.
No provider calls or credential loading.  audit.json is a new write-once artifact.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import re

import cloud_sdk as sdk
import hardware_matched_local as local
from cloud_noise_audit import AuditError, check, safe_path, load, sha, gate_age

ROOT = Path(__file__).resolve().parents[3]
QUERY_PATH = "/qccp-quantum/sdk/experiment/result/find"
COUNT = 1000
SHOTS = 1024


def expected_noise(model, all_gates):
    check(model == local.NOISE_MODEL, "LOCAL_NOISE_MODEL_CHANGED")
    check("cz" in all_gates and all_gates <= set(g.lower() for g in model["single_qubit_gates"]) | {"cz"},
          "CANONICAL_GATE_ALPHABET")
    noise = [{"id":0,"noise_type":"depolarizing","data":{"prob":.002,"num_qubits":1}},
             {"id":1,"noise_type":"depolarizing","data":{"prob":.02,"num_qubits":2}}]
    rules = [{"noise_id":0,"add_type":1,"gates":sorted(all_gates-{"cz"})},
             {"noise_id":1,"add_type":1,"gates":["cz"]}]
    return noise, rules


def validate_batch_lineage(batch, inputs, noise, rules):
    check(batch["target"] == "tianyan_swn" and batch["shots"] == SHOTS and
          len(batch["circuits"]) == 5, "BATCH_SCOPE")
    check(batch["noise"] == noise and batch["rules"] == rules, "NOISE_RULE_BINDING")
    check(set(batch) == {"batch_id","target","shots","circuits","noise","rules"}, "BATCH_EXTRA_FIELDS")
    seen = set()
    for circuit in batch["circuits"]:
        cid = circuit["circuit_id"]
        check(cid in inputs and cid not in seen, "CIRCUIT_ID_COVERAGE")
        seen.add(cid)
        parent = inputs[cid]
        check(circuit["qcis"] == parent["qcis_no_terminal_newline"] and
              sdk.digest(circuit["qcis"].encode()) == parent["canonical_qcis_sha256"], "CANONICAL_QCIS_BINDING")
        check(not circuit["qcis"].endswith(("\r","\n")), "TERMINAL_QCIS_NEWLINE")
        check(circuit["measurement_order"] == parent["measurement_order"] == list(range(6)) and
              sdk.measurement_order(circuit["qcis"], 6) == list(range(6)), "CANONICAL_MEASUREMENT_AXIS")


def validate_saved_result(parsed, saved, target, request_sha):
    expected = {**parsed, "target":target, "request_sha256":request_sha,
                "scientific_status":"REAL_CLOUD_SIMULATOR_RESULT"}
    check(saved == expected, "RAW_TO_SAVED_RESULT_CHANGED")
    check(parsed["shots"] == SHOTS and sum(parsed["counts"].values()) == SHOTS and
          parsed["measurement_order"] == parsed["bitstring_columns_left_to_right"] == list(range(6)) and
          parsed["provider_probability_columns_left_to_right"] == list(reversed(range(6))),
          "RESULT_SHOTS_OR_AXIS")


def validate_coverage(records, expected_ids):
    check(len(records) == COUNT and len(expected_ids) == COUNT, "CIRCUIT_COUNT")
    check({r["circuit_id"] for r in records} == set(expected_ids) and
          len({r["circuit_id"] for r in records}) == COUNT, "EXACT_CIRCUIT_COVERAGE")
    check(len({r["query_id"] for r in records}) == COUNT, "GLOBAL_QUERY_ID_DUPLICATE")
    check(all(r["shots"] == SHOTS for r in records), "SHOTS_PER_CIRCUIT")


class Snapshot:
    def __init__(self, root):
        self.root = Path(root).absolute()
        check(self.root == self.root.resolve(), "SNAPSHOT_SYMLINK")
        self.manifest_path = safe_path(self.root, "retrieval_manifest.json")
        self.manifest = load(self.manifest_path)
        check(self.manifest["status"] == "PASS", "RETRIEVAL_STATUS")
        self.entries = {}
        for row in self.manifest["files"]:
            p = safe_path(self.root, row["path"])
            check(row["path"] not in self.entries, "DUPLICATE_RETRIEVAL_PATH")
            raw = sdk.read_bytes(p, 64*1024*1024)
            check(len(raw) == row["bytes"] and sdk.digest(raw) == row["sha256"], "RETRIEVAL_SHA_OR_BYTES")
            self.entries[row["path"]] = row
        check(len(self.entries) == self.manifest["file_count"] and
              sum(r["bytes"] for r in self.entries.values()) == self.manifest["bytes"], "RETRIEVAL_TOTALS")

    def path(self, relative):
        relative = str(relative)
        check(relative in self.entries, "EVIDENCE_NOT_RETRIEVED:" + relative)
        return safe_path(self.root, relative)

    def read(self, relative):
        return load(self.path(relative))

    def remote_relative(self, absolute):
        try:
            relative = PurePosixPath(absolute).relative_to(PurePosixPath(self.manifest["remote_root"]))
        except ValueError:
            raise AuditError("REMOTE_PATH_ESCAPES_CAMPAIGN") from None
        safe_path(self.root, relative)
        return str(relative)



def production_package_id(revision, shard):
    check(revision in ("v1", "v2") and shard in {f"s{i:02d}" for i in range(16)},
          "FINITE_PRODUCTION_IDENTITY")
    return f"E07_hwmatched_noise_20260908_{revision}_{shard}"


def production_revision(cloud_plan, production, budget, original_cloud_plan):
    revision = production.get("production_revision", "v1")
    check(revision in ("v1", "v2"), "PRODUCTION_REVISION")
    if revision == "v1":
        check(cloud_plan == original_cloud_plan, "V1_PLAN_LOCATION")
        return revision, None
    check(cloud_plan == safe_path(original_cloud_plan, "production_v2"), "V2_PLAN_LOCATION")
    parent_path = safe_path(original_cloud_plan, "production_manifest.json")
    check(sha(parent_path) == production["parent_production_manifest_sha256"] ==
          budget["parent_production_manifest_sha256"], "PARENT_PRODUCTION_MANIFEST_SHA")
    original = load(parent_path)
    check(original.get("production_revision", "v1") == "v1" and
          original["parent_manifest_sha256"] == production["parent_manifest_sha256"] and
          original["circuits"] == production["circuits"] == COUNT and
          len(original["shards"]) == 16 and
          {r["shard"] for r in original["shards"]} == {f"s{i:02d}" for i in range(16)},
          "ORIGINAL_PRODUCTION_SCOPE")
    check(sha(safe_path(original_cloud_plan, "production_budget_freeze.json")) == original["budget_sha256"],
          "ORIGINAL_PRODUCTION_BUDGET_SHA")
    check(budget["query_sweeps_max"] == budget["query_requests_per_batch_max"] == 120 and
          budget["query_cadence_seconds"] == 60 and
          budget["old_production_authorization_consumed"] is False, "V2_SCHEDULING_SCOPE")
    return revision, original


def validate_v2_shard_parent(original_cloud_plan, local_shard, name, manifest, original_production):
    parents = [r for r in original_production["shards"] if r["shard"] == name]
    check(len(parents) == 1, "ORIGINAL_SHARD_COVERAGE")
    parent_row = parents[0]
    check(parent_row["package_id"] == production_package_id("v1", name), "ORIGINAL_PACKAGE_ID")
    old_shard = safe_path(original_cloud_plan, name)
    old_manifest_path = safe_path(old_shard, "manifest.json")
    parent = manifest["parent_reference"]
    check(sha(old_manifest_path) == parent_row["manifest_sha256"] == parent["original_manifest_sha256"],
          "ORIGINAL_SHARD_MANIFEST_SHA")
    check(parent["original_production_manifest_sha256"] ==
          sha(safe_path(original_cloud_plan, "production_manifest.json")), "SHARD_PARENT_PRODUCTION_SHA")
    old_manifest = load(old_manifest_path)
    expected_remote_path = PurePosixPath(old_manifest["shared_stop_path"]).parent / name / "manifest.json"
    check(parent["original_manifest_path"] == str(expected_remote_path), "ORIGINAL_REMOTE_MANIFEST_PATH")
    check(manifest["batches"] == old_manifest["batches"] and
          manifest["circuit_count"] == old_manifest["circuit_count"] == parent_row["circuits"] and
          manifest["parent_reference"]["sha256"] == old_manifest["parent_reference"]["sha256"],
          "ORIGINAL_SHARD_BATCH_MAPPING")
    check(manifest["query_sweeps_max"] == 120 and manifest["query_cadence_seconds"] == 60,
          "V2_SHARD_QUERY_SCHEDULE")
    for row in manifest["batches"]:
        old = safe_path(old_shard, "batches/" + row["batch_id"] + ".json")
        fresh = safe_path(local_shard, "batches/" + row["batch_id"] + ".json")
        check(sha(old) == row["sha256"] and sdk.read_bytes(old) == sdk.read_bytes(fresh),
              "NEW_OLD_BATCH_BYTES_CHANGED")
    return {"original_manifest_path":str(old_manifest_path.relative_to(original_cloud_plan.parent)),
            "original_manifest_sha256":sha(old_manifest_path),
            "original_remote_manifest_path":str(expected_remote_path),
            "byte_identical_batches":len(manifest["batches"])}


def audit(snapshot_path, local_manifest_path, output_path, cloud_plan_path=None, allow_query_recovery=False):
    snapshot = Snapshot(snapshot_path)
    local_manifest_path = Path(local_manifest_path).absolute()
    check(local_manifest_path == local_manifest_path.resolve(), "LOCAL_MANIFEST_SYMLINK")
    reference = load(local_manifest_path)
    local_manifest_sha = sha(local_manifest_path)
    check(reference["input_count"] == len(reference["inputs"]) == COUNT and
          reference["run_id"] == local.RUN_ID and reference["data_epoch"] == local.DATA_EPOCH, "LOCAL_REFERENCE_IDENTITY")
    check(reference["implementation"]["sha256"] == sha(safe_path(ROOT, reference["implementation"]["path"])),
          "LOCAL_TRANSFORM_IMPLEMENTATION_SHA")
    directory = local_manifest_path.parent
    original_cloud_plan = safe_path(directory.parent, "cloud")
    cloud_plan = original_cloud_plan if cloud_plan_path is None else Path(cloud_plan_path).absolute()
    check(cloud_plan == cloud_plan.resolve() and cloud_plan.is_relative_to(directory.parent), "CLOUD_PLAN_SCOPE")
    production_path = safe_path(cloud_plan, "production_manifest.json")
    production = load(production_path)
    budget_path = safe_path(cloud_plan, "production_budget_freeze.json")
    budget = load(budget_path)
    check(sha(budget_path) == production["budget_sha256"] and production["parent_manifest_sha256"] ==
          budget["parent_reference_manifest_sha256"] == local_manifest_sha, "PRODUCTION_PARENT_SHA")
    check(production["circuits"] == budget["circuits"] == COUNT and budget["shots_each"] == SHOTS and
          budget["shots_reserved"] == COUNT*SHOTS and budget["submit_requests_reserved"] == 200 and
          budget["new_hardware_submissions"] == 0 and budget["automatic_submit_retry"] is False,
          "PRODUCTION_BUDGET")
    revision, original_production = production_revision(cloud_plan, production, budget, original_cloud_plan)
    check(not allow_query_recovery or revision == "v2", "QUERY_RECOVERY_V2_ONLY")
    inputs = {}; input_bindings = {}; all_gates = set(); hardware_freezes = {}
    for binding in reference["inputs"]:
        cid = binding["circuit_id"]; p = safe_path(directory, binding["path"])
        check(cid not in inputs and sha(p) == binding["sha256"], "LOCAL_INPUT_SHA_OR_DUPLICATE")
        x = load(p)
        check(x["circuit_id"] == cid and x["canonical_qcis_sha256"] == binding["canonical_qcis_sha256"],
              "LOCAL_CIRCUIT_IDENTITY")
        fp = safe_path(ROOT, x["hardware_freeze_path"])
        if str(fp) not in hardware_freezes:
            check(sha(fp) == x["hardware_freeze_sha256"], "HARDWARE_FREEZE_SHA")
            hardware_freezes[str(fp)] = load(fp)
        f = hardware_freezes[str(fp)]
        actual = f["batch"]["circuits"][x["hardware_batch_ordinal"]]
        check(actual["circuit_id"] == cid and sdk.digest(actual["qcis"].encode()) == x["hardware_actual_qcis_sha256"] and
              f["request"]["circuit"][x["hardware_batch_ordinal"]] == actual["qcis"], "HARDWARE_ACTUAL_SUBMISSION")
        check(f["request_sha256"] == x["hardware_request_sha256"] == sdk.digest(sdk.canonical(f["request"])),
              "HARDWARE_REQUEST_SHA")
        transformed = local.canonicalize(actual["qcis"], actual["measurement_order"])
        check(all(x[k] == v for k,v in transformed.items()), "HARDWARE_CANONICAL_TRANSFORMATION")
        hp = safe_path(ROOT, x["hardware_result_path"])
        check(sha(hp) == x["hardware_result_sha256"], "HARDWARE_RESULT_SHA")
        h = load(hp)
        check(h["circuit_id"] == cid and h["query_id"] == x["hardware_query_id"] and
              h["parent_freeze_sha256"] == x["hardware_freeze_sha256"] and
              h["request_sha256"] == x["hardware_request_sha256"] and
              h["scientific_status"] == "REAL_TIANYAN287_RESULT", "HARDWARE_RESULT_PARENT")
        inputs[cid] = x; input_bindings[cid] = binding
        all_gates.update(line.split()[0].lower() for line in x["qcis_no_terminal_newline"].splitlines() if not line.startswith("M "))
    noise, rules = expected_noise(reference["noise_model"], all_gates)
    check(budget["noise"] == noise and budget["rules"] == rules, "BUDGET_NOISE_RULES")
    noise_rules_sha = sdk.digest(sdk.canonical({"noise":noise,"rules":rules}))
    check(len(production["shards"]) == 16 and {r["shard"] for r in production["shards"]} ==
          {f"s{i:02d}" for i in range(16)}, "SHARD_COVERAGE")
    results = []; global_ids = set(); batches_total = reads_total = 0; gate_ages = []
    shard_rows = []; original_batch_checks = 0
    for shard in production["shards"]:
        name = shard["shard"]; pid = shard["package_id"]
        check(pid == production_package_id(revision, name), "PRODUCTION_PACKAGE_ID")
        local_shard = safe_path(cloud_plan, name)
        manifest_path = safe_path(local_shard, "manifest.json")
        check(sha(manifest_path) == shard["manifest_sha256"], "SHARD_MANIFEST_SHA")
        m = load(manifest_path)
        check(m["parent_reference"]["sha256"] == local_manifest_sha and m["circuit_count"] == shard["circuits"] and
              m["shots_each"] == SHOTS and m["noise_model_role"] == "PREDECLARED_SCENARIO_NOT_FITTED_TO_HARDWARE",
              "SHARD_REFERENCE_BINDING")
        parent_review = {}
        if revision == "v2":
            parent_review = validate_v2_shard_parent(original_cloud_plan, local_shard, name, m, original_production)
            original_batch_checks += parent_review["byte_identical_batches"]
            expected_remote_shard = PurePosixPath(parent_review["original_remote_manifest_path"]).parents[1] / "production_v2" / name
            identity_relative = snapshot.remote_relative(str(expected_remote_shard / "run_identity.json"))
            candidates = [p for p in snapshot.entries if p == identity_relative]
        else:
            candidates = [p for p in snapshot.entries if p.endswith("/"+name+"/run_identity.json")]
        check(len(candidates) == 1, "REMOTE_SHARD_IDENTITY_LOCATION")
        remote_shard = str(PurePosixPath(candidates[0]).parent)
        recovery_relative = str(PurePosixPath(remote_shard).parent / "query_recovery_v1" / name)
        has_recovery = recovery_relative + "/run_identity.json" in snapshot.entries
        check(not has_recovery or allow_query_recovery, "QUERY_RECOVERY_EXPLICIT_AUDIT_REQUIRED")
        for fn in ("manifest.json","package.json","run_identity.json","authorization.json","execution_binding.json"):
            check(sha(snapshot.path(remote_shard+"/"+fn)) == sha(safe_path(local_shard, fn)), "REMOTE_LOCAL_SHARD_SHA:"+fn)
        package = snapshot.read(remote_shard+"/package.json"); identity = snapshot.read(remote_shard+"/run_identity.json")
        package_sha = sha(snapshot.path(remote_shard+"/package.json"))
        binding = snapshot.read(remote_shard+"/execution_binding.json")
        check(binding["package_sha256"] == package_sha and binding["manifest_sha256"] == shard["manifest_sha256"],
              "EXECUTION_BINDING")
        check(identity["authorization_sha256"] == sha(snapshot.path(remote_shard+"/authorization.json")) and
              identity["run_id"] == m["run_id"] and identity["target"] == "tianyan_swn" and
              identity["credential_name"] == "TIANYAN176_CONNECTION_KEY", "RUN_AUTHORIZATION_SCOPE")
        if revision == "v2":
            check(identity["run_id"] == f"hardware_matched_reference_20260908_v2_{name}" and
                  identity["data_epoch"] == "hardware-matched-noise-production-20260908-v2",
                  "V2_RUN_DATA_EPOCH")
        check(package["package_id"] == pid and package["source_commit"] == reference["source_commit"] and
              package["authorized"] is True and package["incremental_spend_max"] == 0, "PACKAGE_SCOPE")
        impl = snapshot.remote_relative(identity["implementation_root"])
        for fn,expected_sha in identity["implementation_sha256"].items():
            check(sha(snapshot.path(impl+"/"+fn)) == expected_sha, "EXECUTION_IMPLEMENTATION_SHA")
        for fn,expected_sha in package["implementation_hashes"].items():
            check(identity["implementation_sha256"][fn] == expected_sha, "PACKAGE_IMPLEMENTATION_SHA")
        prefix = pid+"/ledger/"
        check(snapshot.remote_relative(package["ledger_root"]) == prefix.rstrip("/"), "LEDGER_LOCATION")
        ledger = snapshot.read(prefix+"ledger.json")
        check(ledger["package_sha256"] == package_sha and ledger["campaign_id"] == package["campaign_id"], "LEDGER_PACKAGE")
        check(len(ledger["batches"]) == len(m["batches"]) <= package["max_submit_requests"] and
              {b["batch_id"] for b in m["batches"]} == set(ledger["batches"]), "COMPLETE_BATCH_COVERAGE")
        accepted = {}; prepared = {}; query_forms = {}; parsed_results = {}
        for plan_row in m["batches"]:
            bid = plan_row["batch_id"]; row = ledger["batches"][bid]
            bp = safe_path(local_shard, "batches/"+bid+".json")
            check(sha(bp) == plan_row["sha256"] == sha(snapshot.path(remote_shard+"/batches/"+bid+".json")), "PLANNED_BATCH_SHA")
            batch = load(bp); validate_batch_lineage(batch, inputs, noise, rules)
            check(plan_row["circuits"] == len(batch["circuits"]) == 5, "BATCH_FIVE_CIRCUITS")
            fp = snapshot.path(prefix+"batches/"+bid+".json")
            check(sha(fp) == row["freeze_sha256"], "PREPARED_FREEZE_SHA")
            frozen = load(fp); request = frozen["request"]
            check(frozen["batch"] == batch and frozen["package_sha256"] == package_sha and
                  sdk.digest(sdk.canonical(request)) == frozen["request_sha256"] == row["request_sha256"], "PREPARED_REQUEST_BINDING")
            check(request == sdk.serialize_batch(batch, package), "OFFLINE_SDK_SERIALIZATION_MISMATCH")
            check(frozen["sdk"]["version"] == "1.3.11" and frozen["sdk"]["source_sha256"] == package["sdk_source_sha256"] == sdk.sdk_identity()["source_sha256"], "EXECUTION_SDK_SOURCE_SHA")
            check(request["circuit"] == [c["qcis"] for c in batch["circuits"]] and
                  request["computerCode"] == row["target"] == "tianyan_swn" and request["shots"] == SHOTS and
                  request["noise"] == noise and request["nm"] == rules and request["language"] == "qcis", "SERIALIZED_REQUEST_BINDING")
            check((row["state"] == "COMPLETED" or
                   (has_recovery and row["state"] in ("QUERY_ID_PERSISTED", "PENDING"))) and
                  row["circuit_ids"] == [c["circuit_id"] for c in batch["circuits"]] and
                  row["circuit_count"] == 5 and row["shots"] == 5*SHOTS and len(row["query_ids"]) == 5 and
                  set(row.get("result_sha256", {})) <= set(row["query_ids"]) and
                  (row["state"] != "COMPLETED" or set(row["result_sha256"]) == set(row["query_ids"])),
                  "BATCH_TERMINAL_COMPLETENESS")
            ids = row["query_ids"]
            for ordinal,qid in enumerate(ids):
                check(isinstance(qid,str) and re.fullmatch(r"[0-9]{1,40}",qid) and str(int(qid)) == qid and
                      qid not in global_ids, "GLOBAL_ACCEPTED_QUERY_ID")
                global_ids.add(qid); accepted[qid] = {"batch_id":bid,"ordinal":ordinal}
            submit = prefix+"submit/"+bid
            intent = snapshot.read(submit+".intent.json"); receipt = snapshot.read(submit+".receipt.json")
            response = snapshot.read(submit+".response.json"); raw = snapshot.read(submit+".raw.json")
            check(intent["batch_id"] == receipt["batch_id"] == bid and intent["package_sha256"] ==
                  receipt["package_sha256"] == package_sha and intent["request_sha256"] == receipt["request_sha256"] ==
                  response["request_sha256"] == row["request_sha256"] and
                  intent["resubmit_allowed"] is False and receipt["resubmit_allowed"] is False, "SUBMIT_CHAIN_BINDING")
            check(sdk.timestamp(package["issued_at"]) <= sdk.timestamp(intent["claimed_at"]) <= sdk.timestamp(package["expires_at"]),
                  "SUBMIT_AUTHORIZATION_TIME")
            gate_ages.append(gate_age(intent["resource_snapshot"],intent["claimed_at"]))
            fee = package["zero_cost_evidence"]["tianyan_swn"]
            check(intent["zero_cost_evidence_sha256"] == fee["sha256"] ==
                  sha(snapshot.path(remote_shard+"/"+fee["path"])), "FEE_EVIDENCE_SHA")
            check(response["http_status"] == 200 and response["response_sha256"] == sha(snapshot.path(submit+".raw.json")) and
                  type(raw.get("code")) is int and raw["code"] == 0 and sdk.query_ids(raw,5) == ids, "RAW_SUBMIT_IDS")
            form_sha = sdk.digest(sdk.canonical({"query_ids":ids}))
            check(form_sha not in query_forms, "QUERY_REQUEST_COLLISION")
            query_forms[form_sha] = bid
            prepared[bid] = {"batch":batch,"row":row,"plan_sha256":plan_row["sha256"],"freeze_sha256":sha(fp),
                             "submit_raw_sha256":response["response_sha256"],"submit_receipt_sha256":sha(snapshot.path(submit+".receipt.json"))}
        check(accepted == ledger["query_ids"], "PACKAGE_QUERY_ID_MAP")
        read_intents = sorted(p for p in snapshot.entries if p.startswith(prefix+"reads/") and p.endswith(".intent.json"))
        check(len(read_intents) == ledger["read_requests_reserved"] <= package["max_read_requests"], "READ_BUDGET")
        for rel in read_intents:
            ri = snapshot.read(rel)
            check(ri["package_sha256"] == package_sha and ri["automatic_retry"] is False and
                  ri["action"] in package["allowed_actions"], "READ_INTENT_SCOPE")
            rr = rel.replace(".intent.json",".receipt.json")
            if rr not in snapshot.entries:
                continue
            receipt = snapshot.read(rr)
            check(all(receipt.get(k) == ri.get(k) for k in ("action","method","path","package_sha256","request_sha256")),
                  "READ_RECEIPT_BINDING")
            if ri["action"] != "QUERY":
                continue
            check(ri["method"] == "POST" and ri["path"] == QUERY_PATH and ri["request_sha256"] in query_forms, "QUERY_REQUEST_SCOPE")
            rawrel = rel.replace(".intent.json",".raw.json")
            check(sha(snapshot.path(rawrel)) == receipt["response_sha256"], "RAW_QUERY_SHA")
            payload = snapshot.read(rawrel)
            if receipt["http_status"] != 200 or type(payload.get("code")) is not int or payload["code"] != 0:
                continue
            bid = query_forms[ri["request_sha256"]]; item = prepared[bid]
            parsed = sdk.validate_results(payload,item["row"]["query_ids"],item["batch"]["circuits"],SHOTS)
            for qid,result in parsed.items():
                prior = parsed_results.get(qid)
                check(prior is None or prior["parsed"] == result, "RAW_RESULT_CHANGED_BETWEEN_QUERIES")
                parsed_results[qid] = {"parsed":result,"raw_query_path":str(snapshot.path(rawrel).relative_to(ROOT)),
                                      "raw_query_sha256":receipt["response_sha256"],
                                      "query_intent_sha256":sha(snapshot.path(rel)),"query_receipt_sha256":sha(snapshot.path(rr))}
        recovered_paths = {}; recovery_review = {}
        if has_recovery:
            from cloud_query_recovery_audit import audit_recovery
            recovered_paths, parsed_results, recovery_review = audit_recovery(
                snapshot, cloud_plan, name, remote_shard, package, ledger, accepted, prepared, parsed_results)
        check(set(parsed_results) == set(accepted), "RAW_TERMINAL_RESULT_COVERAGE")
        for qid,index in accepted.items():
            item = prepared[index["batch_id"]]; row = item["row"]
            selected = recovered_paths.get(qid)
            rp = snapshot.path(selected["path"] if selected else prefix+"results/"+qid+".json")
            check(sha(rp) == (selected["sha256"] if selected else row["result_sha256"][qid]), "SAVED_RESULT_SHA")
            result = load(rp); evidence = parsed_results[qid]
            validate_saved_result(evidence["parsed"],result,"tianyan_swn",row["request_sha256"])
            circuit = item["batch"]["circuits"][index["ordinal"]]; cid = circuit["circuit_id"]; parent = inputs[cid]
            results.append({"circuit_id":cid,"query_id":qid,"shots":SHOTS,"shard":name,"package_id":pid,
                "batch_id":index["batch_id"],"batch_ordinal":index["ordinal"],
                "result_path":str(rp.relative_to(ROOT)),"result_sha256":sha(rp),
                "canonical_qcis_sha256":parent["canonical_qcis_sha256"],"request_sha256":row["request_sha256"],
                "batch_sha256":item["plan_sha256"],"prepared_freeze_sha256":item["freeze_sha256"],
                "noise_rules_sha256":noise_rules_sha,"local_input_sha256":input_bindings[cid]["sha256"],
                "hardware_query_id":parent["hardware_query_id"],"hardware_result_sha256":parent["hardware_result_sha256"],
                "hardware_freeze_sha256":parent["hardware_freeze_sha256"],"hardware_actual_qcis_sha256":parent["hardware_actual_qcis_sha256"],
                "submit_raw_sha256":item["submit_raw_sha256"],"submit_receipt_sha256":item["submit_receipt_sha256"],
                **{k:v for k,v in evidence.items() if k != "parsed"}})
        shard_count = sum(len(x["batch"]["circuits"]) for x in prepared.values())
        check(shard_count == m["circuit_count"] and shard_count*SHOTS <= package["max_total_shots"] and
              shard_count <= package["target_budgets"]["tianyan_swn"]["max_circuits"] and
              shard_count*SHOTS <= package["target_budgets"]["tianyan_swn"]["max_shots"], "PACKAGE_SHOTS_BUDGET")
        batches_total += len(prepared); reads_total += len(read_intents)
        shard_rows.append({"shard":name,"package_id":pid,"package_sha256":package_sha,
                           "manifest_sha256":shard["manifest_sha256"],"ledger_sha256":sha(snapshot.path(prefix+"ledger.json")),
                           "circuits":shard_count,"batches":len(prepared),"read_requests":len(read_intents),
                           **parent_review, **recovery_review})
    if revision == "v2":
        check(original_batch_checks == 200, "ORIGINAL_200_BATCH_COVERAGE")
    validate_coverage(results,inputs)
    check(batches_total == 200 and len(global_ids) == COUNT, "FINAL_PACKAGE_COVERAGE")
    output_path = Path(output_path).absolute()
    check(output_path == output_path.resolve() and output_path.is_relative_to(directory.parent), "AUDIT_OUTPUT_SCOPE")
    check(not output_path.exists(), "AUDIT_ALREADY_EXISTS")
    report = {"schema_version":"qf.cloud-matched-lineage-audit.v1","status":"PASS",
        "created_at":datetime.now(timezone.utc).isoformat(),
        "run_id":budget["run_id"] if revision == "v2" else directory.parent.name,
        "experiment_id":"E07","data_epoch":"hardware-matched-noise-production-20260908-v2" if revision == "v2" else local.DATA_EPOCH,
        "source_commit":reference["source_commit"],"production_revision":revision,
        "cloud_plan_path":str(cloud_plan.relative_to(ROOT)),
        "parent_production_manifest_sha256":production.get("parent_production_manifest_sha256"),
        "original_batches_byte_identical_verified":original_batch_checks,
        "query_recovery_audit_enabled":allow_query_recovery,
        "query_recovery_shards":sum("query_recovery_run_id" in r for r in shard_rows),
        "query_recovery_read_requests":sum(r.get("query_recovery_read_requests",0) for r in shard_rows),
        "execution_mode":"OFFLINE_RAW_CLOUD_RESULT_LINEAGE_AUDIT","scientific_status":"REAL_CLOUD_SIMULATOR_RESULT",
        "circuit_count":COUNT,"unique_query_ids":COUNT,"valid_shots":COUNT*SHOTS,"batch_count":batches_total,
        "local_reference_manifest_sha256":local_manifest_sha,
        "production_manifest_sha256":sha(production_path),"production_budget_sha256":sha(budget_path),
        "retrieval_manifest_sha256":sha(snapshot.manifest_path),"noise_rules_sha256":noise_rules_sha,
        "audit_implementation_sha256":sha(Path(__file__)),"parser_implementation_sha256":sha(Path(sdk.__file__)),
        "canonical_transform_implementation_sha256":sha(Path(local.__file__)),
        "raw_parent_files_verified":snapshot.manifest["file_count"],"read_requests":reads_total,
        "submit_resource_gate_age_seconds_max":max(gate_ages),"external_calls":0,
        "archive_status":"LOCAL_AUDIT_COMPLETE","release_status":"NOT_RELEASED","shards":shard_rows,"records":results}
    sdk.write_once(output_path,report)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path,required=True)
    p.add_argument("--local-reference",type=Path,required=True,help="local_reference/manifest.json")
    p.add_argument("--output",type=Path)
    p.add_argument("--cloud-plan",type=Path,help="Optional cloud/production_v2 directory; defaults to cloud")
    p.add_argument("--allow-query-recovery",action="store_true",
                   help="Audit explicit independent query-only continuations as well as original receipts")
    a=p.parse_args()
    cloud_plan=a.cloud_plan or a.local_reference.parent.parent/"cloud"
    output=a.output or cloud_plan/"production_audit/audit.json"
    result=audit(a.snapshot,a.local_reference,output,cloud_plan_path=a.cloud_plan,
                 allow_query_recovery=a.allow_query_recovery)
    print(json.dumps({k:result[k] for k in ("status","circuit_count","valid_shots","local_reference_manifest_sha256")}),flush=True)


if __name__=="__main__": main()

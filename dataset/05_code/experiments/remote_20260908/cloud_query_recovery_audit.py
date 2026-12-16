"""Offline audit of fresh query-only continuation and its unchanged original IDs."""
from datetime import timedelta
from pathlib import Path, PurePosixPath
import cloud_sdk as sdk
from cloud_noise_audit import check, load, sha, safe_path, gate_age

ROOT = Path(__file__).resolve().parents[3]
BASE = "hardware_matched_reference_v1/cloud/production_v2"
FILES = {"cloud_query_recovery.py", "cloud_sdk.py", "cloud_sdk_schema.json",
         "cloud_noise_reproduction_v4.py", "remote_supervisor.py", "research_common.py"}


def validate_auth(auth, spec):
    check(auth["schema_version"] == "qf.AuthorizationEnvelope.cloud-query-recovery.v1" and
          auth["authorized"] is True and auth["run_id"] == spec["run_id"] and
          auth["allowed_actions"] == ["LOGIN", "QUERY"] and
          auth["target"] == "tianyan_swn" and auth["credential_name"] == "TIANYAN176_CONNECTION_KEY",
          "RECOVERY_READ_ONLY_AUTHORIZATION")
    check(all(type(auth[k]) is int and auth[k] == 0 for k in
          ("max_submit_requests", "max_new_circuits", "max_new_shots", "incremental_spend_max")) and
          auth["max_read_requests"] == 4096 and auth["query_sweeps_max"] == 120 and
          auth["query_cadence_seconds"] == 300 and auth["cpu_slots_global_max"] == 16 and
          auth["memory_mib_global_max"] == 24576, "RECOVERY_AUTHORIZATION_BUDGET")
    start, end = sdk.timestamp(auth["issued_at"]), sdk.timestamp(auth["expires_at"])
    check(end - start == timedelta(hours=12), "RECOVERY_AUTHORIZATION_DURATION")
    return start, end


def merge_observation(parsed_results, qid, evidence):
    prior = parsed_results.get(qid)
    check(prior is None or prior["parsed"] == evidence["parsed"], "RECOVERY_RAW_RESULT_CHANGED")
    parsed_results[qid] = evidence


def audit_recovery(snapshot, cloud_plan, name, remote_shard, package, ledger, accepted, prepared, original_parsed):
    """Return selected paths and merged raw evidence, never mutate the source ledger."""
    check(name in {f"s{i:02d}" for i in range(16)} and remote_shard == BASE + "/" + name,
          "RECOVERY_FINITE_SHARD_SCOPE")
    rel = BASE + "/query_recovery_v1/" + name
    local_root = safe_path(cloud_plan, "query_recovery_v1/" + name)
    remote_root = PurePosixPath(snapshot.manifest["remote_root"])
    absolute = remote_root / rel
    spec = snapshot.read(rel + "/run_identity.json")
    for fn in ("run_identity.json", "authorization.json", "manifest.json", "admission.json"):
        check(sha(snapshot.path(rel + "/" + fn)) == sha(safe_path(local_root, fn)),
              "RECOVERY_LOCAL_REMOTE_FREEZE_SHA")
    auth = snapshot.read(rel + "/authorization.json")
    manifest = snapshot.read(rel + "/manifest.json")
    admission = snapshot.read(rel + "/admission.json")
    check(spec["schema_version"] == "qf.cloud-query-recovery-run.v1" and
          spec["run_id"] == f"hardware_matched_query_20260908_v1_{name}" and
          spec["experiment_id"] == "E07" and spec["data_epoch"] == "hardware-matched-query-recovery-20260908-v1" and
          spec["target"] == "tianyan_swn" and spec["credential_name"] == "TIANYAN176_CONNECTION_KEY" and
          spec["source_commit"] == package["source_commit"], "RECOVERY_RUN_IDENTITY")
    for field, expected in (("campaign_root", remote_root), ("recovery_root", absolute),
                            ("source_shard", remote_root / remote_shard),
                            ("source_ledger_root", PurePosixPath(package["ledger_root"]))):
        check(spec[field] == str(expected), "RECOVERY_BOUND_PATH")
    for field, filename in (("authorization_sha256", "authorization.json"),
                            ("manifest_sha256", "manifest.json"), ("admission_sha256", "admission.json")):
        check(spec[field] == sha(snapshot.path(rel + "/" + filename)), "RECOVERY_BOUND_SHA")
    issued, expires = validate_auth(auth, spec)
    check(manifest["schema_version"] == "qf.cloud-query-recovery-manifest.v1" and
          manifest["run_id"] == spec["run_id"] and manifest["source_package_id"] == package["package_id"] and
          manifest["source_run_id"] == f"hardware_matched_reference_20260908_v2_{name}" and
          manifest["target"] == "tianyan_swn" and manifest["circuit_count"] == len(accepted) in (60, 65) and
          manifest["shots_each"] == 1024 and manifest["query_sweeps_max"] == 120 and
          manifest["query_cadence_seconds"] == 300 and
          manifest["shared_stop_path"] == str(absolute.parent / "STOP.json"), "RECOVERY_MANIFEST_SCOPE")
    check(snapshot.remote_relative(manifest["shared_stop_path"]) not in snapshot.entries and
          not any(rel + "/" + f in snapshot.entries for f in ("failure.json", "query_limit.json")),
          "RECOVERY_STICKY_OR_PENDING")
    impl = snapshot.remote_relative(spec["implementation_root"])
    check(impl == "implementation/hardware_matched_query_v1/" + sdk.digest(sdk.canonical(spec["implementation_sha256"])) and
          set(spec["implementation_sha256"]) == FILES, "RECOVERY_IMPLEMENTATION_SCOPE")
    for fn, digest in spec["implementation_sha256"].items():
        check(sha(snapshot.path(impl + "/" + fn)) == digest ==
              sha(safe_path(local_root, "implementation_snapshot/" + fn)), "RECOVERY_IMPLEMENTATION_SHA")
    for fn, digest in package["implementation_hashes"].items():
        check(spec["implementation_sha256"][fn] == digest, "RECOVERY_ORIGINAL_SDK_SHA")
    parents = manifest["parents"]
    expected = {"run_identity": remote_shard + "/run_identity.json",
                "authorization": remote_shard + "/authorization.json", "package": remote_shard + "/package.json",
                "manifest": remote_shard + "/manifest.json", "ledger": package["package_id"] + "/ledger/ledger.json",
                "job_state": f"jobs/hwmatched_cloud_v2_{name}_run/state.json"}
    terminal_rel = snapshot.remote_relative(parents["worker_terminal"]["path"])
    check(terminal_rel in (remote_shard + "/query_limit.json", remote_shard + "/failure.json"),
          "RECOVERY_PREDECESSOR_TERMINAL_PATH")
    expected["worker_terminal"] = terminal_rel
    check(set(parents) == set(expected), "RECOVERY_PARENT_COVERAGE")
    for key, path in expected.items():
        check(parents[key]["path"] == str(remote_root / path) and
              parents[key]["sha256"] == sha(snapshot.path(path)) ==
              sha(safe_path(local_root, "parent_snapshot/" + path)), "RECOVERY_PARENT_SHA")
    old_identity = snapshot.read(expected["run_identity"])
    campaign_rel = snapshot.remote_relative(old_identity["campaign_path"])
    check(campaign_rel == "inputs/campaign.json" and sha(snapshot.path(campaign_rel)) == package["campaign_sha256"],
          "RECOVERY_CAMPAIGN_SHA")
    job, terminal = snapshot.read(expected["job_state"]), snapshot.read(terminal_rel)
    check(job["state"] in ("COMPLETED", "PROCESS_FAILED") and
          manifest["predecessor"]["job_id"] == f"hwmatched_cloud_v2_{name}_run" and
          set(manifest["predecessor"]) == {"job_id", "pid", "process_start_ticks", "supervisor_pid", "supervisor_start_ticks"} and
          all(job[k] == v for k, v in manifest["predecessor"].items()), "RECOVERY_PREDECESSOR_JOB")
    check(terminal["run_id"] == manifest["source_run_id"] and
          ((terminal_rel.endswith("/query_limit.json") and terminal["state"] == "KNOWN_IDS_STILL_PENDING") or
           (terminal_rel.endswith("/failure.json") and terminal["state"] == "STOPPED" and
            terminal["code"] in ("AUTHORIZATION_ENVELOPE", "AUTHORIZATION_EXPIRED_OR_ACTION", "READ_REQUEST_BUDGET"))),
          "RECOVERY_PREDECESSOR_CAUSE")
    check(admission["schema_version"] == "qf.cloud-query-recovery-admission.v1" and
          admission["state"] == "PASS" and admission["predecessor_not_live"] is True and
          admission["source_job_state_sha256"] == parents["job_state"]["sha256"] and
          manifest["predecessor"]["job_id"] not in admission["active_registered_job_ids"] and
          sdk.timestamp(admission["observed_at"]) == issued, "RECOVERY_ADMISSION_BINDING")
    rows = manifest["batches"]
    check(len(rows) == len(prepared) and {r["batch_id"] for r in rows} == set(prepared), "RECOVERY_BATCH_COVERAGE")
    originals = {}
    for row in rows:
        bid = row["batch_id"]; item = prepared[bid]; old = item["row"]
        check(row["query_ids"] == old["query_ids"] and row["circuit_ids"] == old["circuit_ids"] and
              row["request_sha256"] == old["request_sha256"] and row["prepared_sha256"] == item["freeze_sha256"] and
              row["batch_sha256"] == item["plan_sha256"] and
              row["prepared_path"] == package["ledger_root"] + "/batches/" + bid + ".json" and
              row["batch_path"] == str(remote_root / remote_shard / "batches" / (bid + ".json")),
              "RECOVERY_ORIGINAL_BATCH_BINDING")
        check(len({r["query_id"] for r in row["original_results"]}) == len(row["original_results"]) and
              {r["query_id"] for r in row["original_results"]} == set(old.get("result_sha256", {})),
              "RECOVERY_ORIGINAL_RESULTS_COVERAGE")
        for result in row["original_results"]:
            qid = result["query_id"]
            check(result["path"] == package["ledger_root"] + "/results/" + qid + ".json" and
                  result["sha256"] == old["result_sha256"][qid], "RECOVERY_ORIGINAL_RESULT_BINDING")
            originals[qid] = {"path": result["path"], "sha256": result["sha256"]}
    check(len(originals) < len(accepted), "RECOVERY_ALREADY_COMPLETE_SOURCE")
    read_ledger = snapshot.read(rel + "/read_ledger.json")
    check(read_ledger["schema_version"] == "qf.cloud-query-recovery-ledger.v1" and
          read_ledger["run_id"] == spec["run_id"] and read_ledger["original_results"] == originals and
          set(read_ledger["results"]) == set(accepted), "RECOVERY_COMPLETE_LEDGER")
    run_intent = snapshot.read(rel + "/run.intent.json")
    check(run_intent["run_id"] == spec["run_id"] and run_intent["resubmit_allowed"] is False and
          run_intent["authorization_sha256"] == spec["authorization_sha256"] and
          run_intent["manifest_sha256"] == spec["manifest_sha256"] and
          run_intent["run_identity_sha256"] == sha(snapshot.path(rel + "/run_identity.json")) and
          issued <= sdk.timestamp(run_intent["started_at"]) <= expires, "RECOVERY_RUN_INTENT")
    new_job = snapshot.read(rel + "/job.json")
    new_job_state = snapshot.read(f"jobs/hwmatched_query_v1_{name}_run/state.json")
    check(new_job["job_id"] == new_job_state["job_id"] == f"hwmatched_query_v1_{name}_run" and
          new_job_state["state"] == "COMPLETED" and new_job_state["command"] == new_job["command"] and
          new_job_state["exit_code"] == 0 and
          new_job_state["job_manifest_sha256"] == sha(snapshot.path(rel + "/job.json")) and
          new_job_state["script_sha256"] == new_job["script_sha256"] == spec["implementation_sha256"]["cloud_query_recovery.py"] and
          new_job["command"][2:] == [spec["implementation_root"] + "/cloud_query_recovery.py", "--spec",
                                   str(absolute / "run_identity.json")] and
          new_job["run_id"] == spec["run_id"] and new_job["authorization_sha256"] == spec["authorization_sha256"] and
          new_job["cpu_affinity"] == [int(name[1:])] and new_job["memory_mib"] == 1024 and
          new_job["cpu_seconds_cap"] == 1800 and new_job["wall_seconds_cap"] == 43200, "RECOVERY_EXECUTION_JOB")
    read_paths = sorted(p for p in snapshot.entries if p.startswith(rel + "/reads/") and p.endswith(".intent.json"))
    check(0 < len(read_paths) == read_ledger["reads_reserved"] <= auth["max_read_requests"] and
          read_paths == [rel + f"/reads/{n:06d}.intent.json" for n in range(1, len(read_paths)+1)], "RECOVERY_READ_BUDGET")
    forms = {sdk.digest(sdk.canonical({"query_ids": x["row"]["query_ids"]})): bid for bid, x in prepared.items()}
    merged = dict(original_parsed); new_parsed = {}; queries = {bid: 0 for bid in prepared}; ages = []
    for intent_path in read_paths:
        intent = snapshot.read(intent_path); receipt_path = intent_path.replace(".intent.json", ".receipt.json")
        receipt = snapshot.read(receipt_path)
        check(all(receipt.get(k) == v for k, v in intent.items()) and
              intent["run_id"] == spec["run_id"] and intent["authorization_sha256"] == spec["authorization_sha256"] and
              intent["manifest_sha256"] == spec["manifest_sha256"] and
              intent["source_package_sha256"] == parents["package"]["sha256"] and intent["automatic_retry"] is False,
              "RECOVERY_READ_BINDING")
        action = intent["action"]
        check(action in ("LOGIN", "QUERY") and intent["method"] == "POST" and
              intent["path"] == (sdk.TianYanPlatform.LOGIN_PATH if action == "LOGIN" else sdk.TianYanPlatform.QUERY_EXP_PATH),
              "RECOVERY_ENDPOINT_SCOPE")
        check(issued <= sdk.timestamp(intent["observed_at"]) <=
              sdk.timestamp(receipt["resource_checked_before_send_at"]) <= expires, "RECOVERY_READ_AUTHORIZATION_TIME")
        gate_rel = snapshot.remote_relative(receipt["resource_gate_path"])
        sequence = PurePosixPath(intent_path).name.split(".")[0]
        gate_prefix = rel + "/network_gates/" + sequence + "/"
        check(gate_rel.startswith(gate_prefix) and
              [p for p in snapshot.entries if p.startswith(gate_prefix)] == [gate_rel] and
              sha(snapshot.path(gate_rel)) == receipt["resource_gate_sha256"], "RECOVERY_READ_RESOURCE_SHA")
        gate = snapshot.read(gate_rel)
        check(gate["method"] == intent["method"] and gate["path"] == intent["path"] and
              gate["automatic_retry"] is False and gate["credential_name"] == "TIANYAN176_CONNECTION_KEY",
              "RECOVERY_READ_RESOURCE_SCOPE")
        ages.append(gate_age(gate["resource"], receipt["resource_checked_before_send_at"]))
        check(receipt["http_status"] == 200, "RECOVERY_HTTP_FAILURE")
        if action == "LOGIN":
            check(receipt["state"] == "TOKEN_MEMORY_ONLY" and receipt["token_persisted"] is False and
                  intent_path.replace(".intent.json", ".raw.json") not in snapshot.entries, "RECOVERY_LOGIN_SECRET_BOUNDARY")
            continue
        check(intent["request_sha256"] in forms, "RECOVERY_QUERY_ID_SCOPE")
        bid = forms[intent["request_sha256"]]; item = prepared[bid]; queries[bid] += 1
        check(queries[bid] <= 120, "RECOVERY_BATCH_QUERY_BUDGET")
        raw_rel = intent_path.replace(".intent.json", ".raw.json")
        check(sha(snapshot.path(raw_rel)) == receipt["response_sha256"], "RECOVERY_RAW_QUERY_SHA")
        payload = snapshot.read(raw_rel)
        check(type(payload.get("code")) is int and payload["code"] == 0, "RECOVERY_PROVIDER_FAILURE")
        parsed = sdk.validate_results(payload, item["row"]["query_ids"], item["batch"]["circuits"], 1024)
        for qid, value in parsed.items():
            evidence = {"parsed": value, "raw_query_path": str(snapshot.path(raw_rel).relative_to(ROOT)),
                        "raw_query_sha256": receipt["response_sha256"], "query_intent_sha256": sha(snapshot.path(intent_path)),
                        "query_receipt_sha256": sha(snapshot.path(receipt_path))}
            merge_observation(merged, qid, evidence)
            new_parsed[qid] = evidence
    check(set(merged) == set(accepted), "RECOVERY_RAW_TERMINAL_COVERAGE")
    selected = {}; expected_new = {}
    for qid, row in read_ledger["results"].items():
        origin = "original" if qid in originals else "recovery"
        path = (package["ledger_root"] if origin == "original" else str(absolute)) + "/results/" + qid + ".json"
        check(row["origin"] == origin and row["result_path"] == path and
              row["result_sha256"] == sha(snapshot.path(snapshot.remote_relative(path))), "RECOVERY_SELECTED_RESULT_SHA")
        if origin == "original":
            check(row == {"origin": "original", "result_path": path, "result_sha256": originals[qid]["sha256"]},
                  "RECOVERY_ORIGINAL_RESULT_INDEX")
        else:
            check(qid in new_parsed, "RECOVERY_RESULT_WITHOUT_RAW")
            expected_new[qid] = row["result_sha256"]
            for path_key, sha_key in (("raw_query_path", "raw_query_sha256"), ("query_intent_path", "query_intent_sha256"),
                                      ("query_receipt_path", "query_receipt_sha256")):
                evidence_rel = snapshot.remote_relative(row[path_key])
                check(evidence_rel.startswith(rel + "/reads/") and sha(snapshot.path(evidence_rel)) == row[sha_key],
                      "RECOVERY_SELECTED_QUERY_EVIDENCE_SHA")
            selected_receipt = snapshot.read(snapshot.remote_relative(row["query_receipt_path"]))
            selected_intent = snapshot.read(snapshot.remote_relative(row["query_intent_path"]))
            check(selected_intent["action"] == "QUERY" and forms[selected_intent["request_sha256"]] == accepted[qid]["batch_id"] and
                  selected_receipt["response_sha256"] == row["raw_query_sha256"] and
                  row["query_receipt_path"] == row["query_intent_path"].replace(".intent.json", ".receipt.json") and
                  row["raw_query_path"] == row["query_intent_path"].replace(".intent.json", ".raw.json"),
                  "RECOVERY_SELECTED_QUERY_MAPPING")
            selected_payload = snapshot.read(snapshot.remote_relative(row["raw_query_path"]))
            item = prepared[accepted[qid]["batch_id"]]
            selected_parsed = sdk.validate_results(selected_payload, item["row"]["query_ids"], item["batch"]["circuits"], 1024)
            check(qid in selected_parsed and selected_parsed[qid] == merged[qid]["parsed"], "RECOVERY_SELECTED_RAW_RESULT")
        selected[qid] = {"path": snapshot.remote_relative(path), "sha256": row["result_sha256"]}
    check(read_ledger["result_sha256"] == expected_new and
          {p for p in snapshot.entries if p.startswith(rel + "/results/")} ==
          {rel + "/results/" + q + ".json" for q in expected_new}, "RECOVERY_NEW_RESULT_COVERAGE")
    terminal = snapshot.read(rel + "/result.json")
    expected_records = []
    for b in rows:
        for cid, qid in zip(b["circuit_ids"], b["query_ids"]):
            expected_records.append({"circuit_id": cid, "query_id": qid, "batch_id": b["batch_id"], "shots": 1024,
                 "request_sha256": b["request_sha256"], "prepared_sha256": b["prepared_sha256"], **read_ledger["results"][qid]})
    check(terminal["state"] == "COMPLETED" and terminal["run_id"] == spec["run_id"] and
          terminal["data_epoch"] == spec["data_epoch"] and terminal["completed_circuits"] == len(accepted) and
          terminal["valid_shots"] == len(accepted)*1024 and terminal["original_results"] == len(originals) and
          terminal["recovery_results"] == len(expected_new) and terminal["records"] == expected_records and
          terminal["reads_reserved"] == len(read_paths) and 1 <= terminal["sweep"] <= 120 and
          issued <= sdk.timestamp(terminal["observed_at"]) <= expires, "RECOVERY_TERMINAL_COMPLETENESS")
    return selected, merged, {"query_recovery_run_id": spec["run_id"],
        "query_recovery_auditor_implementation_sha256": sha(Path(__file__)),
        "query_recovery_authorization_sha256": spec["authorization_sha256"], "query_recovery_manifest_sha256": spec["manifest_sha256"],
        "query_recovery_implementation_sha256": spec["implementation_sha256"], "query_recovery_read_requests": len(read_paths),
        "query_recovery_read_resource_gate_age_seconds_max": max(ages),
        "query_recovery_original_results": len(originals), "query_recovery_new_results": len(expected_new),
        "query_recovery_ledger_sha256": sha(snapshot.path(rel + "/read_ledger.json"))}

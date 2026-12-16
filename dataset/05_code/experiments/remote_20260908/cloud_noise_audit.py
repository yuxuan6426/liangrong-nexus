"""Offline audit of retrieved governed cloud-noise runs; never invokes a provider.

Usage: python cloud_noise_audit.py --run 04_experiments/runs/<run_id>
Writes audit_result.json exclusively, preserving the original ledger and receipts.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys

from cloud_sdk import (ContractError, canonical, digest, measurement_order,
                       query_ids, read_bytes, timestamp, validate_results, write_once)


class AuditError(RuntimeError):
    pass


def check(condition, code):
    if not condition:
        raise AuditError(code)


def safe_path(root, relative):
    relative = PurePosixPath(str(relative))
    check(not relative.is_absolute() and relative.parts and
          all(p not in (".", "..") and not p.lower().startswith(".env")
              for p in relative.parts), "UNSAFE_OR_CREDENTIAL_PATH")
    result = root.joinpath(*relative.parts)
    check(result.absolute() == result.resolve() and result.is_relative_to(root),
          "SYMLINK_OR_ESCAPING_PATH")
    return result


def load(path):
    return json.loads(read_bytes(path, 64 * 1024 * 1024),
                      parse_constant=lambda _: (_ for _ in ()).throw(AuditError("NONFINITE_JSON")))


def sha(path):
    return digest(read_bytes(path, 64 * 1024 * 1024))


def terminal_ids(payload, expected):
    check(type(payload.get("code")) is int and payload["code"] == 1,
          "FAILURE_PROVIDER_CODE")
    message = payload.get("msg", "")
    check(isinstance(message, str) and
          ("运行失败" in message or "run failure" in message.lower()),
          "FAILURE_MESSAGE")
    tokens = set(re.findall(r"(?<![0-9])[0-9]+(?![0-9])", message))
    check(tokens == set(expected), "FAILURE_EXACT_QUERY_IDS")
    return message


def gate_age(snapshot, submitted_at):
    age = (timestamp(submitted_at) - timestamp(snapshot["observed_at"])).total_seconds()
    check(snapshot.get("passed") is True and 0 <= age <= 15 and
          0 <= snapshot["cpu_busy_percent"] < 85 and
          snapshot["memory_available_bytes"] >= 768 * 1024 * 1024,
          "SUBMIT_RESOURCE_GATE")
    return age


def reference_probabilities(values, local_axis, measurement_axis):
    check(len(set(local_axis)) == len(local_axis) and
          len(set(measurement_axis)) == len(measurement_axis) and
          set(local_axis) == set(measurement_axis), "REFERENCE_AXIS")
    check(len(values) == 2 ** len(local_axis) and
          all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1
              for v in values) and abs(sum(values) - 1) <= 1e-8,
          "REFERENCE_PROBABILITIES")
    result = {}
    for index, value in enumerate(values):
        bits = dict(zip(local_axis, format(index, f"0{len(local_axis)}b")))
        result["".join(bits[q] for q in measurement_axis)] = value
    return result


def total_variation(counts, shots, probabilities):
    check(type(shots) is int and shots > 0 and sum(counts.values()) == shots,
          "TV_SHOT_CONSERVATION")
    check(set(counts) <= set(probabilities), "TV_COUNT_AXIS")
    return sum(abs(counts.get(k, 0) / shots - v) for k, v in probabilities.items()) / 2


def audit(run):
    run = Path(run).absolute()
    check(run == run.resolve(), "RUN_SYMLINK")
    check(not (run / "audit_result.json").exists(), "AUDIT_RESULT_ALREADY_EXISTS")
    identity_path = safe_path(run, "run_identity.json")
    package_path = safe_path(run, "package.json")
    manifest_path = safe_path(run, "retrieval_manifest.json")
    identity, package, manifest = map(load, (identity_path, package_path, manifest_path))
    package_sha = sha(package_path)
    check(identity["run_id"] == manifest["run_id"] == run.name and
          manifest["status"] == "PASS", "RUN_IDENTITY")
    check(identity["source_commit"] == package["source_commit"] and
          identity["target"] == "tianyan_swn" and
          identity["credential_name"] == "TIANYAN176_CONNECTION_KEY" and
          package["authorized"] is True and package["incremental_spend_max"] == 0,
          "PACKAGE_SCOPE")
    snapshot = safe_path(run, "remote_snapshot")
    entries = {}
    for row in manifest["files"]:
        path = safe_path(snapshot, row["path"])
        check(row["path"] not in entries, "DUPLICATE_RETRIEVAL_PATH")
        raw = read_bytes(path, 64 * 1024 * 1024)
        check(len(raw) == row["bytes"] and digest(raw) == row["sha256"],
              "RETRIEVAL_HASH_OR_BYTES")
        entries[row["path"]] = row
    check(len(entries) == manifest["file_count"] and
          sum(r["bytes"] for r in entries.values()) == manifest["bytes"],
          "RETRIEVAL_TOTALS")

    def archived(relative):
        check(str(relative) in entries, "EVIDENCE_NOT_IN_RETRIEVAL_MANIFEST")
        return safe_path(snapshot, relative)

    def archived_json(relative):
        return load(archived(relative))

    pid = package["package_id"]
    check(re.fullmatch(r"[A-Za-z0-9_-]{1,96}", pid), "PACKAGE_IDENTIFIER")
    prefix = pid + "/ledger/"
    check(package["ledger_root"] == str(PurePosixPath(manifest["remote_root"]) / pid / "ledger"),
          "REMOTE_LEDGER_BINDING")
    ledger_path = archived(prefix + "ledger.json")
    ledger = load(ledger_path)
    check(ledger["package_sha256"] == package_sha and
          ledger["campaign_id"] == package["campaign_id"], "LEDGER_PACKAGE_BINDING")
    auth_path = safe_path(run, "authorization.json")
    check(sha(auth_path) == identity["authorization_sha256"], "AUTHORIZATION_SHA")
    for name, expected in (("run_identity.json", sha(identity_path)),
                           ("package.json", package_sha),
                           ("authorization.json", sha(auth_path))):
        matches = [r for p, r in entries.items()
                   if PurePosixPath(p).name == name and not p.startswith(prefix)]
        check(matches and all(r["sha256"] == expected for r in matches),
              "REMOTE_LOCAL_IDENTITY_SHA")

    plans = {}
    for path in sorted(safe_path(run, "batches").glob("*.json")):
        path = safe_path(run, str(path.relative_to(run)))
        plan = load(path)
        bid = plan["batch_id"]
        check(re.fullmatch(r"[A-Za-z0-9_-]{1,96}", bid) and bid not in plans,
              "PLANNED_BATCH_ID")
        check(plan["target"] == "tianyan_swn" and plan["shots"] == 1024 and
              1 <= len(plan["circuits"]) <= 5, "PLANNED_BATCH_SCOPE")
        plans[bid] = {"batch": plan, "sha256": sha(path)}
    check(plans, "LOCAL_BATCH_PLAN_REQUIRED")
    planned_cids = [c["circuit_id"] for p in plans.values() for c in p["batch"]["circuits"]]
    check(len(planned_cids) == len(set(planned_cids)), "DUPLICATE_CIRCUIT_ID")
    refs, reference_shas = {}, {}
    if (run / "reference_freeze.json").exists():
        refpath = safe_path(run, "reference_freeze.json")
        reference = load(refpath)
        reference_shas["reference_freeze_sha256"] = sha(refpath)
        for row in reference["reference_circuits"]:
            cid = row["circuit_id"]
            check(cid not in refs and digest(row["qcis"].encode()) == row["qcis_sha256"],
                  "REFERENCE_QCIS_SHA_OR_ID")
            refs[cid] = row
        check(len(refs) == 64 and len(reference["batches"]) == 13,
              "REFERENCE_64_CIRCUITS_13_BATCHES")
        seen_ref_cids = []
        for row in reference["batches"]:
            bid = row["batch_id"]
            check(bid in plans and plans[bid]["sha256"] == row["sha256"] and
                  len(plans[bid]["batch"]["circuits"]) == row["circuits"],
                  "REFERENCE_BATCH_SHA")
            plan = plans[bid]["batch"]
            check(plan["noise"] == reference["noise"] and
                  plan["rules"] == reference["rules"], "REFERENCE_NOISE_SCOPE")
            for circuit in plan["circuits"]:
                ref = refs[circuit["circuit_id"]]
                check(circuit["qcis"] == ref["qcis"] and
                      circuit["measurement_order"] == ref["measurement_order"],
                      "REFERENCE_CIRCUIT_ALIGNMENT")
                seen_ref_cids.append(circuit["circuit_id"])
        check(len(seen_ref_cids) == 64 and set(seen_ref_cids) == set(refs) and
              len(planned_cids) == 65 and set(planned_cids) - set(refs) == {"historical_depolarizing"},
              "REFERENCE_FULL_SCOPE")

    accepted, batches, submit_ages = {}, {}, []
    for bid, row in ledger["batches"].items():
        check(bid in plans, "UNPLANNED_BATCH")
        frozen_path = archived(prefix + "batches/" + bid + ".json")
        check(sha(frozen_path) == row["freeze_sha256"], "BATCH_FREEZE_SHA")
        frozen = load(frozen_path)
        batch, request = frozen["batch"], frozen["request"]
        check(batch == plans[bid]["batch"] and frozen["package_sha256"] == package_sha and
              digest(canonical(request)) == frozen["request_sha256"] == row["request_sha256"],
              "FROZEN_REQUEST_BINDING")
        check(request["circuit"] == [c["qcis"] for c in batch["circuits"]] and
              request["computerCode"] == batch["target"] == row["target"] == "tianyan_swn" and
              request["shots"] == batch["shots"] == 1024 and
              request["noise"] == batch["noise"] and request["nm"] == batch["rules"] and
              request["language"] == "qcis", "REQUEST_CIRCUIT_SCOPE")
        check(row["circuit_count"] == len(batch["circuits"]) and
              row["shots"] == 1024 * row["circuit_count"] and
              row["circuit_ids"] == [c["circuit_id"] for c in batch["circuits"]],
              "LEDGER_BATCH_SCOPE")
        for circuit in batch["circuits"]:
            check(measurement_order(circuit["qcis"], package["max_qubits"]) ==
                  circuit["measurement_order"], "QCIS_MEASUREMENT_ORDER")
        ids = row["query_ids"]
        check(not ids or len(ids) == row["circuit_count"], "ACCEPTED_ID_COUNT")
        for ordinal, qid in enumerate(ids):
            check(isinstance(qid, str) and re.fullmatch(r"[0-9]{1,40}", qid) and
                  str(int(qid)) == qid and qid not in accepted, "ACCEPTED_ID_UNIQUENESS")
            accepted[qid] = {"batch_id": bid, "ordinal": ordinal}
        intent_rel = prefix + "submit/" + bid + ".intent.json"
        submitted = intent_rel in entries
        if submitted:
            intent = archived_json(intent_rel)
            check(intent["batch_id"] == bid and intent["package_sha256"] == package_sha and
                  intent["request_sha256"] == row["request_sha256"] and
                  intent["resubmit_allowed"] is False and
                  timestamp(package["issued_at"]) <= timestamp(intent["claimed_at"]) <=
                  timestamp(package["expires_at"]), "SUBMIT_INTENT_BINDING")
            submit_ages.append(gate_age(intent["resource_snapshot"], intent["claimed_at"]))
            fee = package["zero_cost_evidence"][batch["target"]]
            check(intent["zero_cost_evidence_sha256"] == fee["sha256"] ==
                  sha(safe_path(run, fee["path"])), "ZERO_COST_SHA")
        if ids:
            check(submitted, "ACCEPTED_WITHOUT_INTENT")
            receipt = archived_json(prefix + "submit/" + bid + ".receipt.json")
            response = archived_json(prefix + "submit/" + bid + ".response.json")
            raw_path = archived(prefix + "submit/" + bid + ".raw.json")
            check(receipt["query_ids"] == ids and receipt["batch_id"] == bid and
                  receipt["package_sha256"] == package_sha and
                  receipt["request_sha256"] == response["request_sha256"] == row["request_sha256"] and
                  receipt["resubmit_allowed"] is False and response["http_status"] == 200 and
                  response["response_sha256"] == sha(raw_path), "SUBMIT_RECEIPT_BINDING")
            raw = load(raw_path)
            check(type(raw.get("code")) is int and raw["code"] == 0 and
                  query_ids(raw, len(ids)) == ids, "SUBMIT_RAW_QUERY_IDS")
        batches[bid] = {"row": row, "batch": batch, "submitted": submitted,
                        "raw_results": {}, "raw_query_evidence": []}
    check(accepted == ledger["query_ids"], "GLOBAL_QUERY_ID_MAP")

    read_intents = [p for p in entries if p.startswith(prefix + "reads/") and p.endswith(".intent.json")]
    check(len(read_intents) == ledger["read_requests_reserved"] <= package["max_read_requests"],
          "READ_REQUEST_BUDGET")
    query_bindings = {digest(canonical({"query_ids": b["row"]["query_ids"]})): bid
                      for bid, b in batches.items() if b["row"]["query_ids"]}
    query_raws = {}
    for rel in read_intents:
        intent = archived_json(rel)
        check(intent["package_sha256"] == package_sha and
              intent["action"] in package["allowed_actions"] and
              intent["automatic_retry"] is False, "READ_INTENT_BINDING")
        receipt_rel = rel.replace(".intent.json", ".receipt.json")
        if receipt_rel not in entries:
            continue
        receipt = archived_json(receipt_rel)
        for key in ("action", "method", "path", "package_sha256", "request_sha256"):
            check(receipt.get(key) == intent.get(key), "READ_RECEIPT_BINDING")
        if intent["action"] != "QUERY":
            continue
        check(intent["method"] == "POST" and
              intent["path"] == "/qccp-quantum/sdk/experiment/result/find" and
              receipt["http_status"] == 200 and intent["request_sha256"] in query_bindings,
              "QUERY_REQUEST_BINDING")
        raw_rel = rel.replace(".intent.json", ".raw.json")
        check(sha(archived(raw_rel)) == receipt["response_sha256"], "QUERY_RAW_SHA")
        bid = query_bindings[intent["request_sha256"]]
        payload = archived_json(raw_rel)
        query_raws[raw_rel] = {"batch_id": bid, "payload": payload,
                              "sha256": receipt["response_sha256"]}
        batches[bid]["raw_query_evidence"].append(raw_rel)
        if type(payload.get("code")) is int and payload["code"] == 0:
            parsed = validate_results(payload, batches[bid]["row"]["query_ids"],
                                      batches[bid]["batch"]["circuits"], 1024)
            for qid, result in parsed.items():
                previous = batches[bid]["raw_results"].get(qid)
                check(previous is None or previous["result"] == result, "RAW_RESULT_CHANGED")
                batches[bid]["raw_results"][qid] = {
                    "result": result, "raw_path": raw_rel, "raw_sha256": receipt["response_sha256"]}

    failures = {}
    for rel in entries:
        if "/operations/" not in rel or not rel.endswith(".json") or rel.endswith(".intent.json"):
            continue
        operation = archived_json(rel)
        if operation.get("state") != "PROVIDER_TERMINAL_FAILURE":
            continue
        check(operation["run_id"] == identity["run_id"] and
              operation["automatic_resubmit"] is False and operation["valid_shots"] == 0 and
              operation["credential_name"] == identity["credential_name"], "FAILURE_OPERATION_SCOPE")
        try:
            raw_rel = str(PurePosixPath(operation["original_response_path"]).relative_to(
                PurePosixPath(manifest["remote_root"])))
        except ValueError:
            raise AuditError("FAILURE_REMOTE_PATH") from None
        check(raw_rel in query_raws, "FAILURE_QUERY_EVIDENCE")
        raw = query_raws[raw_rel]
        ids = operation["query_ids"]
        check(ids == batches[raw["batch_id"]]["row"]["query_ids"] and
              operation["original_response_sha256"] == raw["sha256"] and
              operation["provider_code"] == 1, "FAILURE_RAW_BINDING")
        message = terminal_ids(raw["payload"], ids)
        check(message == operation["provider_message"], "FAILURE_MESSAGE_BINDING")
        for qid in ids:
            failures.setdefault(qid, {"query_id": qid, "batch_id": raw["batch_id"],
                                      "operation_path": rel, "operation_sha256": entries[rel]["sha256"],
                                      "raw_query_path": raw_rel, "raw_query_sha256": raw["sha256"]})

    successes, batch_summaries = [], []
    for bid, b in batches.items():
        row, batch = b["row"], b["batch"]
        saved = row.get("result_sha256", {})
        check(set(saved) <= set(row["query_ids"]), "RESULT_QUERY_SCOPE")
        check(set(saved) == set(b["raw_results"]), "RAW_AND_SAVED_RESULT_COVERAGE")
        for qid, expected_sha in saved.items():
            result_path = archived(prefix + "results/" + qid + ".json")
            check(sha(result_path) == expected_sha and qid not in failures,
                  "RESULT_SHA_OR_TERMINAL_CONFLICT")
            result = load(result_path)
            parsed = b["raw_results"][qid]
            check(all(result.get(k) == v for k, v in parsed["result"].items()) and
                  result["request_sha256"] == row["request_sha256"] and
                  result["target"] == "tianyan_swn", "SAVED_RESULT_RECOMPUTATION")
            circuit = batch["circuits"][accepted[qid]["ordinal"]]
            item = {**parsed["result"], "batch_id": bid, "result_sha256": expected_sha,
                    "freeze_sha256": row["freeze_sha256"], "request_sha256": row["request_sha256"],
                    "qcis_sha256": digest(circuit["qcis"].encode()),
                    "raw_query_path": parsed["raw_path"], "raw_query_sha256": parsed["raw_sha256"]}
            if circuit["circuit_id"] in refs:
                ref = refs[circuit["circuit_id"]]
                item["reference_family"] = ref["family"]
                item["reference_probability_axis"] = ref["local_bitstring_columns_left_to_right"]
                item["total_variation"] = {}
                for label, field in (
                    ("ideal", "local_ideal_probabilities"),
                    ("reset_depolarizing_p02", "local_reset_depolarizing_p02_probabilities"),
                    ("uniform_pauli_error_p02", "local_uniform_pauli_error_p02_probabilities")):
                    probabilities = reference_probabilities(ref[field],
                        ref["local_bitstring_columns_left_to_right"], circuit["measurement_order"])
                    item["total_variation"][label] = total_variation(result["counts"], 1024, probabilities)
            successes.append(item)
        batch_summaries.append({"batch_id": bid, "ledger_state": row["state"],
            "freeze_sha256": row["freeze_sha256"], "request_sha256": row["request_sha256"],
            "accepted": len(row["query_ids"]), "success": len(saved),
            "failed": len(set(row["query_ids"]) & set(failures)),
            "submitted": b["submitted"], "raw_query_paths": b["raw_query_evidence"]})
    result_files = {PurePosixPath(p).stem for p in entries
                    if p.startswith(prefix + "results/") and p.endswith(".json")}
    check(result_files == {r["query_id"] for r in successes}, "ORPHAN_RESULT_FILE")

    submitted = [b for b in batches.values() if b["submitted"]]
    submit_intents = {PurePosixPath(p).name.removesuffix(".intent.json") for p in entries
                      if p.startswith(prefix + "submit/") and p.endswith(".intent.json")}
    check(submit_intents == {bid for bid, b in batches.items() if b["submitted"]},
          "ORPHAN_SUBMIT_INTENT")
    reserved = sum(b["row"]["shots"] for b in batches.values())
    planned_shots = 1024 * len(planned_cids)
    budget = package["target_budgets"]["tianyan_swn"]
    check(len(submitted) <= package["max_submit_requests"] and
          reserved <= package["max_total_shots"] and planned_shots <= package["max_total_shots"] and
          len(planned_cids) <= budget["max_circuits"] and planned_shots <= budget["max_shots"] and
          budget["shots_per_circuit"] == 1024, "SUBMIT_OR_SHOT_BUDGET")
    unknown_submission = sum(b["row"]["circuit_count"] for b in submitted if not b["row"]["query_ids"])
    unsubmitted = len(planned_cids) - sum(b["row"]["circuit_count"] for b in submitted)

    network_gates = []
    for rel in entries:
        if "/network_gates/" not in rel or not rel.endswith(".json"):
            continue
        value = archived_json(rel)
        check(value["credential_name"] == identity["credential_name"] and
              value["automatic_retry"] is False, "NETWORK_GATE_SCOPE")
        event_time = datetime.fromtimestamp(int(PurePosixPath(rel).stem) / 1e9,
                                            timezone.utc).isoformat()
        age = gate_age(value["resource"], event_time)
        network_gates.append({"path": value["path"], "age_seconds": age})
    check(sum(g["path"] == "/qccp-quantum/sdk/experiment/submit" for g in network_gates) ==
          len(submitted), "SUBMIT_NETWORK_GATE_COVERAGE")
    reference_rows = [r for r in successes if "total_variation" in r]
    reference_summary = {"aligned_successes": len(reference_rows),
        "role": "DESCRIPTIVE_PREDECLARED_REFERENCE_COMPARISON",
        "scientific_limit": "No hardware or financial superiority inference; no new significance test."}
    if reference_rows:
        reference_summary["mean_total_variation"] = {
            label: sum(r["total_variation"][label] for r in reference_rows) / len(reference_rows)
            for label in reference_rows[0]["total_variation"]}
    return {
        "schema_version": "qf.cloud-noise-local-audit.v1", "status": "PASS",
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "run_id": identity["run_id"], "package_id": pid, "experiment_id": identity["experiment_id"],
        "source_commit": identity["source_commit"], "data_epoch": identity["data_epoch"],
        "workspace_commit_before": identity.get("workspace_commit_before"),
        "execution_mode": identity["execution_mode"], "audit_mode": "LOCAL_READ_ONLY_RECOMPUTATION",
        "scientific_status": "REAL_CLOUD_SIMULATOR_RESULT" if successes else "NO_VALIDATED_SHOTS",
        "archive_status": "RETRIEVED_SHA_VERIFIED", "release_status": identity["release_status"],
        "frozen_run_identity": identity,
        "sha256": {"audit_implementation": sha(Path(__file__).resolve()),
                   "result_validator_implementation": sha(Path(__file__).with_name("cloud_sdk.py").resolve()),
                   "run_identity": sha(identity_path), "package": package_sha,
                   "authorization": sha(auth_path), "retrieval_manifest": sha(manifest_path),
                   "original_ledger": sha(ledger_path), **reference_shas},
        "retrieval": {"verified_files": len(entries), "verified_bytes": manifest["bytes"]},
        "accepted": len(accepted), "success": len(successes), "failed": len(failures),
        "unresolved": len(accepted) - len(successes) - len(failures),
        "accepted_query_ids": sorted(accepted), "valid_shots": 1024 * len(successes),
        "planned_circuits": len(planned_cids), "unsubmitted_circuits": unsubmitted,
        "unknown_submission_circuits": unknown_submission,
        "budget": {"submit_requests": len(submitted), "submit_limit": package["max_submit_requests"],
                   "read_requests": len(read_intents), "read_limit": package["max_read_requests"],
                   "reserved_shots": reserved, "planned_shots": planned_shots,
                   "shot_limit": package["max_total_shots"], "incremental_spend_max": 0},
        "resource_gate": {"submit_intent_gate_max_age_seconds": max(submit_ages, default=0),
                          "network_gate_count": len(network_gates),
                          "network_gate_max_age_seconds": max((g["age_seconds"] for g in network_gates), default=0)},
        "batches": sorted(batch_summaries, key=lambda r: r["batch_id"]),
        "successful_circuits": sorted(successes, key=lambda r: (r["batch_id"], r["query_id"])),
        "failed_circuits": sorted(failures.values(), key=lambda r: r["query_id"]),
        "reference_comparison": reference_summary,
        "boundaries": ["Original ledger and raw receipts are unchanged.",
                       "Failed and unresolved Query IDs contribute zero valid shots.",
                       "This audit validates the retrieved snapshot and recorded resource gates."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    try:
        result = audit(args.run)
        output = Path(args.run).absolute() / "audit_result.json"
        write_once(output, result)
        print(json.dumps({k: result[k] for k in
              ("run_id", "status", "accepted", "success", "failed", "unresolved", "valid_shots")}))
        print("audit_result_sha256=" + sha(output))
        return 0
    except (AuditError, ContractError, KeyError, ValueError, TypeError, OSError) as error:
        print("AUDIT_FAILED: " + (str(error) if isinstance(error, (AuditError, ContractError))
                                  else type(error).__name__), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

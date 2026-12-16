"""Governed read-only continuation of original cloud IDs into a new directory."""
from __future__ import annotations
import argparse
from datetime import timedelta
import json
from pathlib import Path
import re
import time
from urllib.parse import urlencode
import cloud_sdk as sdk
import cloud_noise_reproduction_v4 as gates
from cloud_noise_reproduction_v4 import GatedTLS

CAMPAIGN = Path("/home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z")
RELATIVE_CLOUD = "hardware_matched_reference_v1/cloud/production_v2"
RUN_PREFIX = "hardware_matched_query_20260908_v1"
DATA_EPOCH = "hardware-matched-query-recovery-20260908-v1"
OWNED_FILES = ("cloud_query_recovery.py", "cloud_noise_reproduction_v4.py", "cloud_sdk.py", "cloud_sdk_schema.json")
LOCAL_STOP_CODES = {"READ_INTERRUPTED", "PROVIDER_READ_REJECTED", "LOGIN_REJECTED",
                    "RESOURCE_GATE_FAILED", "RESOURCE_GATE_STALE", "AUTHORIZATION_EXPIRED_OR_ACTION",
                    "READ_REQUEST_BUDGET"}
ALLOWED_PARENT_FAILURES = {"AUTHORIZATION_ENVELOPE", "AUTHORIZATION_EXPIRED_OR_ACTION", "READ_REQUEST_BUDGET"}


def digest(path):
    return sdk.digest(sdk.read_bytes(path))


def process_identity(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return None if fields[0] in ("Z", "X") else fields[19]
    except (FileNotFoundError, ProcessLookupError):
        return None


def exact_path(value, expected):
    path = Path(value)
    sdk.require(path.is_absolute() and path == expected and path.resolve() == path, "RECOVERY_PATH_SCOPE")
    return path


def checked(path, expected, pins):
    sdk.require(digest(path) == expected, "FROZEN_PARENT_SHA")
    pins[str(path)] = expected
    return sdk.read_json(path)


def result_shape(result, cid, qid, request_sha):
    sdk.require(result["circuit_id"] == cid and result["query_id"] == qid and
                result["target"] == "tianyan_swn" and result["request_sha256"] == request_sha and
                result["scientific_status"] == "REAL_CLOUD_SIMULATOR_RESULT", "RESULT_IDENTITY")
    sdk.require(result["shots"] == 1024 and
                result["measurement_order"] == result["bitstring_columns_left_to_right"] == list(range(6)) and
                result["provider_probability_columns_left_to_right"] == list(reversed(range(6))),
                "RESULT_SHOTS_OR_AXIS")
    counts = result["counts"]
    sdk.require(isinstance(counts, dict) and all(re.fullmatch("[01]{6}", k) and type(v) is int and v >= 0
                for k, v in counts.items()) and sum(counts.values()) == 1024, "RESULT_COUNT_CONSERVATION")


def validate(spec_path):
    spec_path = Path(spec_path).absolute()
    spec = sdk.read_json(spec_path)
    name = spec_path.parent.name
    sdk.require(name in {f"s{i:02d}" for i in range(16)}, "RECOVERY_SHARD")
    root = CAMPAIGN / RELATIVE_CLOUD / "query_recovery_v1" / name
    exact_path(str(spec_path), root / "run_identity.json")
    source = CAMPAIGN / RELATIVE_CLOUD / name
    pid = f"E07_hwmatched_noise_20260908_v2_{name}"
    old_ledger_root = CAMPAIGN / pid / "ledger"
    sdk.require(spec["schema_version"] == "qf.cloud-query-recovery-run.v1" and
                spec["run_id"] == f"{RUN_PREFIX}_{name}" and spec["data_epoch"] == DATA_EPOCH and
                spec["experiment_id"] == "E07", "RECOVERY_IDENTITY")
    for key, path in (("campaign_root", CAMPAIGN), ("recovery_root", root),
                      ("source_shard", source), ("source_ledger_root", old_ledger_root)):
        exact_path(spec[key], path)
    sdk.require(spec["target"] == "tianyan_swn" and spec["credential_name"] == "TIANYAN176_CONNECTION_KEY",
                "RECOVERY_TARGET")
    pins = {str(spec_path): digest(spec_path)}
    auth = checked(root / "authorization.json", spec["authorization_sha256"], pins)
    manifest = checked(root / "manifest.json", spec["manifest_sha256"], pins)
    admission = checked(root / "admission.json", spec["admission_sha256"], pins)
    sdk.require(auth["schema_version"] == "qf.AuthorizationEnvelope.cloud-query-recovery.v1" and
                auth["authorized"] is True and auth["run_id"] == spec["run_id"] and
                auth["allowed_actions"] == ["LOGIN", "QUERY"] and auth["target"] == "tianyan_swn" and
                auth["credential_name"] == "TIANYAN176_CONNECTION_KEY", "QUERY_ONLY_AUTHORIZATION")
    sdk.require(all(auth[k] == 0 for k in ("max_submit_requests", "max_new_circuits", "max_new_shots", "incremental_spend_max")) and
                auth["max_read_requests"] == 4096 and auth["query_sweeps_max"] == 120 and
                auth["query_cadence_seconds"] == 300 and auth["cpu_slots_global_max"] == 16 and
                auth["memory_mib_global_max"] == 24576, "RECOVERY_AUTHORIZATION_BUDGET")
    issued, expires = sdk.timestamp(auth["issued_at"]), sdk.timestamp(auth["expires_at"])
    sdk.require(expires - issued == timedelta(hours=12) and issued <= sdk.utc() <= expires,
                "AUTHORIZATION_EXPIRED_OR_ACTION")
    sdk.require(manifest["schema_version"] == "qf.cloud-query-recovery-manifest.v1" and
                manifest["run_id"] == spec["run_id"] and manifest["source_package_id"] == pid and
                manifest["source_run_id"] == f"hardware_matched_reference_20260908_v2_{name}" and
                manifest["target"] == "tianyan_swn" and manifest["shots_each"] == 1024 and
                manifest["query_sweeps_max"] == 120 and manifest["query_cadence_seconds"] == 300,
                "RECOVERY_MANIFEST_SCOPE")
    impl_root = Path(spec["implementation_root"])
    sdk.require(impl_root.is_absolute() and impl_root.resolve() == impl_root and impl_root.is_relative_to(CAMPAIGN),
                "IMPLEMENTATION_PATH_SCOPE")
    sdk.require(Path(__file__).resolve().parent == impl_root and Path(sdk.__file__).resolve().parent == impl_root and
                Path(gates.__file__).resolve().parent == impl_root and sdk.SCHEMA.resolve().parent == impl_root,
                "EXECUTING_MODULE_PATH")
    sdk.require(set(OWNED_FILES) <= set(spec["implementation_sha256"]), "RECOVERY_IMPLEMENTATION_COVERAGE")
    for filename, expected in spec["implementation_sha256"].items():
        sdk.require(Path(filename).name == filename and sdk.SHA.fullmatch(expected), "IMPLEMENTATION_FILE")
        checked(impl_root / filename, expected, pins) if filename.endswith(".json") else None
        sdk.require(digest(impl_root / filename) == expected and
                    digest(Path(__file__).with_name(filename)) == expected, "RECOVERY_IMPLEMENTATION_SHA")
        pins[str(impl_root / filename)] = expected
        pins[str(Path(__file__).with_name(filename))] = expected
    parents = manifest["parents"]
    sdk.require(set(parents) == {"run_identity", "authorization", "package", "manifest", "ledger", "job_state", "worker_terminal"},
                "PARENT_COVERAGE")
    expected_parent = {"run_identity": source / "run_identity.json", "authorization": source / "authorization.json",
                       "package": source / "package.json", "manifest": source / "manifest.json",
                       "ledger": old_ledger_root / "ledger.json",
                       "job_state": CAMPAIGN / "jobs" / f"hwmatched_cloud_v2_{name}_run" / "state.json"}
    terminal_path = Path(parents["worker_terminal"]["path"])
    sdk.require(terminal_path in (source / "query_limit.json", source / "failure.json"), "PREDECESSOR_TERMINAL_PATH")
    expected_parent["worker_terminal"] = terminal_path
    old = {key: checked(exact_path(binding["path"], expected_parent[key]), binding["sha256"], pins)
           for key, binding in parents.items()}
    original_spec, package, ledger = old["run_identity"], old["package"], old["ledger"]
    sdk.require(original_spec["run_id"] == manifest["source_run_id"] and original_spec["target"] == "tianyan_swn" and
                original_spec["credential_name"] == "TIANYAN176_CONNECTION_KEY" and
                original_spec["data_epoch"] == "hardware-matched-noise-production-20260908-v2" and
                original_spec["authorization_sha256"] == parents["authorization"]["sha256"] and
                original_spec["source_commit"] == spec["source_commit"] == package["source_commit"],
                "SOURCE_IDENTITY")
    sdk.require(old["authorization"]["run_id"] == original_spec["run_id"] and
                old["authorization"]["target"] == "tianyan_swn" and
                old["authorization"]["credential_name"] == "TIANYAN176_CONNECTION_KEY" and
                package["package_id"] == pid and package["ledger_root"] == str(old_ledger_root) and
                ledger["package_sha256"] == parents["package"]["sha256"], "SOURCE_PACKAGE_LEDGER")
    campaign_path = exact_path(original_spec["campaign_path"], CAMPAIGN / "inputs/campaign.json")
    campaign = checked(campaign_path, package["campaign_sha256"], pins)
    sdk.require(campaign["campaign_id"] == package["campaign_id"] == ledger["campaign_id"] == sdk.CAMPAIGN_ID and
                campaign["source_commit"] == package["source_commit"] and
                campaign["remote_root"] == str(CAMPAIGN), "SOURCE_CAMPAIGN_IDENTITY")
    current_sdk = sdk.sdk_identity()
    sdk.require(package["sdk_source_sha256"] == current_sdk["source_sha256"] and
                package["implementation_hashes"] == current_sdk["implementation_hashes"], "SOURCE_SDK_IDENTITY")
    for filename, expected in original_spec["implementation_sha256"].items():
        sdk.require(Path(filename).name == filename, "SOURCE_IMPLEMENTATION_FILE")
        ip = Path(original_spec["implementation_root"]) / filename
        sdk.require(ip.resolve() == ip and ip.is_relative_to(CAMPAIGN), "SOURCE_IMPLEMENTATION_PATH")
        sdk.require(digest(ip) == expected, "SOURCE_IMPLEMENTATION_SHA")
        pins[str(ip)] = expected
    predecessor = manifest["predecessor"]; job = old["job_state"]
    sdk.require(predecessor["job_id"] == f"hwmatched_cloud_v2_{name}_run" and
                job["state"] in ("COMPLETED", "PROCESS_FAILED") and
                all(job.get(k) == v for k, v in predecessor.items()), "PREDECESSOR_NOT_TERMINAL")
    for key, ticks in (("pid", "process_start_ticks"), ("supervisor_pid", "supervisor_start_ticks")):
        sdk.require(type(predecessor[key]) is int and predecessor[key] > 0 and
                    re.fullmatch(r"[0-9]+", str(predecessor[ticks])), "PREDECESSOR_PROCESS_ID")
        sdk.require(process_identity(predecessor[key]) != str(predecessor[ticks]), "PREDECESSOR_STILL_LIVE")
    terminal = old["worker_terminal"]
    allowed = ((terminal_path.name == "query_limit.json" and terminal["state"] == "KNOWN_IDS_STILL_PENDING") or
               (terminal_path.name == "failure.json" and terminal["state"] == "STOPPED" and
                terminal.get("code") in ALLOWED_PARENT_FAILURES))
    sdk.require(allowed and terminal["run_id"] == original_spec["run_id"], "PREDECESSOR_CAUSE")
    sdk.require(admission["schema_version"] == "qf.cloud-query-recovery-admission.v1" and
                admission["state"] == "PASS" and admission["predecessor_not_live"] is True and
                admission["source_job_state_sha256"] == parents["job_state"]["sha256"] and
                sdk.timestamp(admission["observed_at"]) <= sdk.utc() and
                isinstance(admission["active_registered_job_ids"], list) and
                predecessor["job_id"] not in admission["active_registered_job_ids"], "RECOVERY_ADMISSION")
    stop = exact_path(manifest["shared_stop_path"], root.parent / "STOP.json")
    sdk.require(not stop.exists(), "RECOVERY_SHARED_STOP")
    rows = manifest["batches"]; count = manifest["circuit_count"]
    sdk.require(count in (60, 65) and len(rows) * 5 == count and
                len(rows) == len(ledger["batches"]) == len(old["manifest"]["batches"]) and
                old["manifest"]["circuit_count"] == count, "RECOVERY_CIRCUIT_COUNT")
    original_rows = {x["batch_id"]: x for x in old["manifest"]["batches"]}
    sdk.require(len({x["batch_id"] for x in rows}) == len(rows) and
                {x["batch_id"] for x in rows} == set(ledger["batches"]) == set(original_rows), "RECOVERY_BATCH_COVERAGE")
    batches = []; accepted = {}; initial_results = {}; circuit_ids = set()
    for row in rows:
        bid = row["batch_id"]; entry = ledger["batches"][bid]
        sdk.require(sdk.IDENTIFIER.fullmatch(bid) and entry["state"] in ("QUERY_ID_PERSISTED", "PENDING", "COMPLETED"),
                    "SOURCE_STICKY_OR_UNACCEPTED")
        ids = row["query_ids"]
        sdk.require(isinstance(ids, list) and len(ids) == 5 and ids == entry["query_ids"] and
                    all(isinstance(q, str) and re.fullmatch("[0-9]{1,40}", q) and str(int(q)) == q for q in ids),
                    "ORIGINAL_FIVE_IDS_REQUIRED")
        prepared = checked(exact_path(row["prepared_path"], old_ledger_root / "batches" / (bid + ".json")),
                           row["prepared_sha256"], pins)
        batch = checked(exact_path(row["batch_path"], source / "batches" / (bid + ".json")), row["batch_sha256"], pins)
        sdk.require(row["prepared_sha256"] == entry["freeze_sha256"] and
                    row["batch_sha256"] == original_rows[bid]["sha256"] and prepared["batch"] == batch and
                    prepared["package_sha256"] == parents["package"]["sha256"], "ORIGINAL_PREPARED_SHA")
        request = prepared["request"]
        sdk.require(row["request_sha256"] == entry["request_sha256"] == prepared["request_sha256"] ==
                    sdk.digest(sdk.canonical(request)) and request == sdk.serialize_batch(batch, package),
                    "ORIGINAL_REQUEST_SHA")
        sdk.require(batch["target"] == "tianyan_swn" and batch["shots"] == 1024 and len(batch["circuits"]) == 5 and
                    row["circuit_ids"] == entry["circuit_ids"] == [c["circuit_id"] for c in batch["circuits"]],
                    "ORIGINAL_CIRCUIT_SCOPE")
        sdk.require(entry["circuit_count"] == 5 and entry["shots"] == 5120 and
                    len(set(row["circuit_ids"])) == 5 and not circuit_ids.intersection(row["circuit_ids"]),
                    "ORIGINAL_CIRCUIT_UNIQUENESS")
        circuit_ids.update(row["circuit_ids"])
        for ordinal, qid in enumerate(ids):
            sdk.require(qid not in accepted and batch["circuits"][ordinal]["measurement_order"] == list(range(6)),
                        "DUPLICATE_QUERY_ID_OR_AXIS")
            accepted[qid] = {"batch_id": bid, "ordinal": ordinal}
        originals = row["original_results"]
        sdk.require(len({r["query_id"] for r in originals}) == len(originals) and
                    {r["query_id"] for r in originals} == set(entry.get("result_sha256", {})) <= set(ids),
                    "ORIGINAL_RESULT_COVERAGE")
        if entry["state"] == "COMPLETED":
            sdk.require(len(originals) == 5, "ORIGINAL_COMPLETE_RESULTS_MISSING")
        for original in originals:
            qid = original["query_id"]
            p = exact_path(original["path"], old_ledger_root / "results" / (qid + ".json"))
            saved = checked(p, original["sha256"], pins)
            sdk.require(original["sha256"] == entry["result_sha256"][qid], "ORIGINAL_RESULT_SHA")
            result_shape(saved, row["circuit_ids"][ids.index(qid)], qid, row["request_sha256"])
            initial_results[qid] = {"result_path": str(p), "result_sha256": original["sha256"], "origin": "original"}
        batches.append({"batch_id": bid, "query_ids": ids, "circuit_ids": row["circuit_ids"],
                        "circuits": batch["circuits"], "request_sha256": row["request_sha256"],
                        "prepared_sha256": row["prepared_sha256"]})
    sdk.require(accepted == ledger["query_ids"] and len(accepted) == count and len(initial_results) < count,
                "ORIGINAL_ID_COVERAGE_OR_ALREADY_COMPLETE")
    sdk.require(2 * len(batches) * 120 <= auth["max_read_requests"], "QUERY_READ_BUDGET")
    return {"root": root, "spec": spec, "auth": auth, "manifest": manifest, "stop": stop, "pins": pins,
            "batches": batches, "initial_results": initial_results, "accepted": accepted}


class Recovery:
    def __init__(self, context, credential_loader=None, transport=None):
        self.c = context
        self.root = context["root"]
        self.credential_loader = credential_loader or sdk.load_credential
        self.ledger = {"schema_version": "qf.cloud-query-recovery-ledger.v1", "run_id": context["spec"]["run_id"],
                       "reads_reserved": 0, "results": context["initial_results"].copy()}
        self.direct = transport or sdk.DirectTLS()
        self.gate_directory = None
        self.resource_evidence = None
        self.active_action = None

    def save(self):
        self.ledger["result_sha256"] = {q: r["result_sha256"] for q, r in self.ledger["results"].items() if r["origin"] == "recovery"}
        self.ledger["original_results"] = {q: {"path": r["result_path"], "sha256": r["result_sha256"]}
                                           for q, r in self.ledger["results"].items() if r["origin"] == "original"}
        sdk.replace_json(self.root / "read_ledger.json", self.ledger)

    def check(self):
        sdk.require(not self.c["stop"].exists(), "RECOVERY_SHARED_STOP")
        for path, expected in self.c["pins"].items():
            sdk.require(digest(Path(path)) == expected, "FROZEN_SOURCE_CHANGED")
        a = self.c["auth"]
        sdk.require(a["authorized"] is True and sdk.timestamp(a["issued_at"]) <= sdk.utc() <= sdk.timestamp(a["expires_at"]),
                    "AUTHORIZATION_EXPIRED_OR_ACTION")
        for value in self.ledger["results"].values():
            sdk.require(digest(Path(value["result_path"])) == value["result_sha256"], "KNOWN_RESULT_CHANGED")

    def _network(self, method, path, headers, body):
        # GatedTLS invokes this only after its fresh resource event has been durably saved.
        self.check()
        expected = {"LOGIN": sdk.TianYanPlatform.LOGIN_PATH, "QUERY": sdk.TianYanPlatform.QUERY_EXP_PATH}
        sdk.require(self.active_action in expected and method == "POST" and path == expected[self.active_action],
                    "READ_ONLY_ENDPOINT")
        events = list(self.gate_directory.glob("*.json"))
        sdk.require(len(events) == 1, "READ_RESOURCE_GATE_COVERAGE")
        event = sdk.read_json(events[0])
        sdk.require(event["method"] == method and event["path"] == path and event["resource"]["passed"] is True and
                    0 <= (sdk.utc() - sdk.timestamp(event["resource"]["observed_at"])).total_seconds() <= 15,
                    "RESOURCE_GATE_STALE")
        self.resource_evidence = {"resource_gate_path": str(events[0]), "resource_gate_sha256": digest(events[0]),
                                  "resource_checked_before_send_at": sdk.utc().isoformat()}
        return self.direct(method, path, headers, body)

    def request(self, action, data, credential, token=None):
        sdk.require(action in ("LOGIN", "QUERY"), "READ_ONLY_ACTION")
        self.check()
        sequence = self.ledger["reads_reserved"] + 1
        sdk.require(sequence <= self.c["auth"]["max_read_requests"], "READ_REQUEST_BUDGET")
        path = sdk.TianYanPlatform.LOGIN_PATH if action == "LOGIN" else sdk.TianYanPlatform.QUERY_EXP_PATH
        if action == "QUERY":
            sdk.require(set(data) == {"query_ids"} and any(data["query_ids"] == b["query_ids"] for b in self.c["batches"]),
                        "QUERY_ORIGINAL_ID_SCOPE")
        stem = self.root / "reads" / f"{sequence:06d}"
        intent = {"action": action, "method": "POST", "path": path, "run_id": self.c["spec"]["run_id"],
                  "authorization_sha256": self.c["spec"]["authorization_sha256"],
                  "manifest_sha256": self.c["spec"]["manifest_sha256"],
                  "source_package_sha256": self.c["manifest"]["parents"]["package"]["sha256"],
                  "observed_at": sdk.utc().isoformat(),
                  "automatic_retry": False}
        if action == "QUERY":
            intent["request_sha256"] = sdk.digest(sdk.canonical(data))
        sdk.write_once(stem.with_suffix(".intent.json"), intent)
        self.ledger["reads_reserved"] = sequence
        self.save()
        headers = {"Content-Type": "application/x-www-form-urlencoded" if action == "LOGIN" else "application/json"}
        if token:
            headers.update(basicToken=token, Authorization="Bearer " + token)
        body = urlencode(data).encode() if action == "LOGIN" else sdk.canonical(data)
        self.active_action = action
        self.gate_directory = self.root / "network_gates" / f"{sequence:06d}"
        self.resource_evidence = None
        gated = GatedTLS(self.gate_directory)
        gated.transport = self._network
        try:
            status, raw = gated("POST", path, headers, body)
        except sdk.ContractError:
            raise
        except Exception:
            sdk.write_once(stem.with_suffix(".error.json"), {"state": "READ_INTERRUPTED", "automatic_retry": False})
            raise sdk.ContractError("READ_INTERRUPTED") from None
        finally:
            self.active_action = None
        if action == "QUERY":
            sdk.require(len(raw) <= sdk.MAX_RESPONSE and all(not secret or secret.encode() not in raw for secret in (credential, token)),
                        "SECRET_IN_PROVIDER_RESPONSE")
            sdk.write_once(stem.with_suffix(".raw.json"), raw)
            sdk.write_once(stem.with_suffix(".receipt.json"),
                           {**intent, "http_status": status, "response_sha256": sdk.digest(raw), **self.resource_evidence})
        try:
            payload = json.loads(raw)
        except Exception:
            raise sdk.ContractError("PROVIDER_READ_REJECTED") from None
        sdk.require(isinstance(payload, dict), "PROVIDER_READ_REJECTED")
        if action == "LOGIN":
            access = payload.get("data", {}).get("access_token") if isinstance(payload.get("data"), dict) else None
            ok = status == 200 and type(payload.get("code")) is int and payload["code"] == 0 and isinstance(access, str) and bool(access) and not any(c in access for c in "\r\n\x00")
            sdk.write_once(stem.with_suffix(".receipt.json"), {**intent, "http_status": status,
                           "state": "TOKEN_MEMORY_ONLY" if ok else "LOGIN_REJECTED", "token_persisted": False,
                           **self.resource_evidence})
            sdk.require(ok, "LOGIN_REJECTED")
            return access, None
        sdk.require(status == 200 and type(payload.get("code")) is int and payload["code"] == 0, "PROVIDER_READ_REJECTED")
        return payload, {"raw_query_path": str(stem.with_suffix(".raw.json")), "raw_query_sha256": sdk.digest(raw),
                         "query_intent_path": str(stem.with_suffix(".intent.json")), "query_intent_sha256": digest(stem.with_suffix(".intent.json")),
                         "query_receipt_path": str(stem.with_suffix(".receipt.json")), "query_receipt_sha256": digest(stem.with_suffix(".receipt.json"))}

    def query(self, batch):
        self.check()
        credential = self.credential_loader("TIANYAN176_CONNECTION_KEY")
        token, _ = self.request("LOGIN", {"grant_type": "openId", "openId": credential, "account_type": "member"}, credential)
        payload, evidence = self.request("QUERY", {"query_ids": batch["query_ids"]}, credential, token)
        parsed = sdk.validate_results(payload, batch["query_ids"], batch["circuits"], 1024)
        for qid, value in parsed.items():
            value.update(target="tianyan_swn", request_sha256=batch["request_sha256"], scientific_status="REAL_CLOUD_SIMULATOR_RESULT")
            result_shape(value, batch["circuit_ids"][batch["query_ids"].index(qid)], qid, batch["request_sha256"])
            if qid in self.ledger["results"]:
                prior = self.ledger["results"][qid]
                sdk.require(sdk.read_json(prior["result_path"]) == value, "RESULT_CHANGED")
            else:
                path = self.root / "results" / (qid + ".json")
                sdk.write_once(path, value)
                self.ledger["results"][qid] = {"result_path": str(path), "result_sha256": digest(path),
                                               "origin": "recovery", **evidence}
        self.save()

    def records(self):
        rows = []
        for batch in self.c["batches"]:
            for cid, qid in zip(batch["circuit_ids"], batch["query_ids"]):
                if qid in self.ledger["results"]:
                    rows.append({"circuit_id": cid, "query_id": qid, "batch_id": batch["batch_id"], "shots": 1024,
                                 "request_sha256": batch["request_sha256"], "prepared_sha256": batch["prepared_sha256"],
                                 **self.ledger["results"][qid]})
        return rows


def execute(spec_path, *, credential_loader=None, transport=None, sleeper=time.sleep):
    context = validate(spec_path)
    root = context["root"]
    sdk.require(not any((root / n).exists() for n in ("run.intent.json", "read_ledger.json", "reads", "results",
                "progress.json", "result.json", "query_limit.json", "failure.json")), "FRESH_RECOVERY_REQUIRED")
    sdk.write_once(root / "run.intent.json", {"run_id": context["spec"]["run_id"], "started_at": sdk.utc().isoformat(),
                   "run_identity_sha256": digest(Path(spec_path)), "manifest_sha256": context["spec"]["manifest_sha256"],
                   "authorization_sha256": context["spec"]["authorization_sha256"], "resubmit_allowed": False})
    client = Recovery(context, credential_loader, transport)
    progress = {"run_id": context["spec"]["run_id"], "data_epoch": DATA_EPOCH, "state": "QUERYING",
                "experiment_id": "E07", "source_commit": context["spec"]["source_commit"],
                "execution_mode": "GOVERNED_QUERY_ONLY_CONTINUATION", "target": "tianyan_swn",
                "run_identity_sha256": digest(Path(spec_path)), "manifest_sha256": context["spec"]["manifest_sha256"],
                "authorization_sha256": context["spec"]["authorization_sha256"],
                "target_circuits": context["manifest"]["circuit_count"], "query_sweeps_max": 120, "query_cadence_seconds": 300}
    try:
        client.save()
        for sweep in range(120):
            if sweep:
                sleeper(300)
            client.check()
            for batch in context["batches"]:
                if not all(q in client.ledger["results"] for q in batch["query_ids"]):
                    client.query(batch)
            client.check()
            progress.update(sweep=sweep + 1, completed_circuits=len(client.ledger["results"]),
                            reads_reserved=client.ledger["reads_reserved"], observed_at=sdk.utc().isoformat())
            sdk.replace_json(root / "progress.json", progress)
            if len(client.ledger["results"]) == context["manifest"]["circuit_count"]:
                result = dict(progress, state="COMPLETED", valid_shots=len(client.ledger["results"])*1024,
                              original_results=sum(v["origin"] == "original" for v in client.ledger["results"].values()),
                              recovery_results=sum(v["origin"] == "recovery" for v in client.ledger["results"].values()),
                              records=client.records())
                sdk.write_once(root / "result.json", result)
                sdk.replace_json(root / "progress.json", result)
                return result
        result = dict(progress, state="KNOWN_IDS_STILL_PENDING", records=client.records())
        sdk.write_once(root / "query_limit.json", result)
        sdk.replace_json(root / "progress.json", result)
        return result
    except Exception as error:
        code = error.code if isinstance(error, sdk.ContractError) else type(error).__name__
        failure = dict(progress, state="STOPPED", code=code, observed_at=sdk.utc().isoformat(),
                       automatic_retry=False, reads_reserved=client.ledger["reads_reserved"],
                       completed_circuits=len(client.ledger["results"]))
        sdk.write_once(root / "failure.json", failure)
        if code not in LOCAL_STOP_CODES and not context["stop"].exists():
            try:
                sdk.write_once(context["stop"], failure)
            except FileExistsError:
                pass
        sdk.replace_json(root / "progress.json", failure)
        return failure


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    result = execute(parser.parse_args().spec)
    print(json.dumps({k: result[k] for k in ("state", "run_id", "completed_circuits", "reads_reserved")}))
    if result["state"] == "STOPPED":
        raise SystemExit(2)

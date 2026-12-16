"""Submit each fresh frozen shard batch once, then poll persisted identities."""
from pathlib import Path
import argparse
import json
import time
import cloud_sdk as sdk
from cloud_noise_reproduction_v4 import GatedTLS, verify_spec, terminal_failure
from cloud_matched_worker import check_manifest

QUERY_SWEEPS = 120
QUERY_CADENCE_SECONDS = 60


class StopGatedTLS:
    """Check the shared stop again after resource sampling, just before POST."""
    def __init__(self, directory, stop):
        self.stop = stop
        self.gated = GatedTLS(directory)
        self.direct = self.gated.transport
        self.gated.transport = self._send

    def _send(self, method, path, headers, body):
        if method.upper() == "POST" and path == sdk.TianYanPlatform.SUBMIT_EXP_PATH:
            sdk.require(not self.stop.exists(), "SHARED_STOP_BEFORE_PROVIDER_WRITE")
        return self.direct(method, path, headers, body)

    def __call__(self, method, path, headers, body):
        return self.gated(method, path, headers, body)


def production_manifest(directory, spec):
    manifest = check_manifest(directory, spec)
    sdk.require(manifest.get("query_sweeps_max") == QUERY_SWEEPS and
                manifest.get("query_cadence_seconds") == QUERY_CADENCE_SECONDS,
                "FROZEN_QUERY_SCHEDULE_CHANGED")
    count = manifest["circuit_count"]
    rows = manifest["batches"]
    sdk.require(count in (60, 65) and len(rows) * 5 == count, "PRODUCTION_SHARD_SCOPE")
    campaign_root = Path(spec["campaign_path"]).parents[1]
    stop = Path(manifest["shared_stop_path"])
    sdk.require(stop.parent.resolve().is_relative_to(campaign_root.resolve()), "STOP_PATH_SCOPE")
    parent = manifest["parent_reference"]
    parent_path = Path(parent["original_manifest_path"])
    sdk.require(parent_path.resolve().is_relative_to(campaign_root.resolve()), "ORIGINAL_MANIFEST_SCOPE")
    sdk.require(sdk.digest(sdk.read_bytes(parent_path)) == parent["original_manifest_sha256"],
                "ORIGINAL_MANIFEST_SHA")
    original = sdk.read_json(parent_path)
    sdk.require(original["circuit_count"] == count and
                {r["batch_id"]: r for r in original["batches"]} ==
                {r["batch_id"]: r for r in rows}, "ORIGINAL_BATCH_MANIFEST_CHANGED")
    for row in rows:
        path = directory / "batches" / (row["batch_id"] + ".json")
        old_path = parent_path.parent / "batches" / path.name
        sdk.require(sdk.read_bytes(path) == sdk.read_bytes(old_path) and
                    sdk.digest(sdk.read_bytes(old_path)) == row["sha256"], "ORIGINAL_BATCH_BYTES_CHANGED")
        batch = sdk.read_json(path)
        sdk.require(row["circuits"] == len(batch["circuits"]) == 5 and batch["shots"] == 1024 and
                    batch["target"] == "tianyan_swn", "PRODUCTION_BATCH_SCOPE")
    package = sdk.read_json(directory / "package.json")
    target = package["target_budgets"]["tianyan_swn"]
    sdk.require(package["max_submit_requests"] == len(rows) and
                package["max_total_shots"] == target["max_shots"] == count * 1024 and
                target["max_circuits"] == count and target["shots_per_circuit"] == 1024,
                "PRODUCTION_SUBMIT_BUDGET")
    maximum_reads = len(rows) * (2 + 2 * QUERY_SWEEPS)
    sdk.require(maximum_reads <= package["max_read_requests"], "PRODUCTION_POLL_BUDGET")
    return manifest, stop


def completed_evidence(app, manifest):
    ledger = app.load_ledger()
    sdk.require(set(ledger["batches"]) == {r["batch_id"] for r in manifest["batches"]},
                "TERMINAL_BATCH_COVERAGE")
    seen = set()
    shots = 0
    for row in manifest["batches"]:
        bid = row["batch_id"]
        entry = ledger["batches"][bid]
        sdk.require(entry["state"] == "COMPLETED" and len(entry["query_ids"]) == 5,
                    "TERMINAL_BATCH_INCOMPLETE")
        frozen = app.batch(bid)
        sdk.require(set(entry.get("result_sha256", {})) == set(entry["query_ids"]),
                    "TERMINAL_RESULT_COVERAGE")
        for ordinal, qid in enumerate(entry["query_ids"]):
            sdk.require(qid not in seen, "TERMINAL_DUPLICATE_QUERY_ID")
            seen.add(qid)
            result_path = app.root / "results" / (qid + ".json")
            sdk.require(sdk.digest(sdk.read_bytes(result_path)) == entry["result_sha256"][qid],
                        "TERMINAL_RESULT_SHA")
            result = sdk.read_json(result_path)
            circuit = frozen["batch"]["circuits"][ordinal]
            sdk.require(result["query_id"] == qid and result["circuit_id"] == circuit["circuit_id"] and
                        result["request_sha256"] == entry["request_sha256"] and
                        result["measurement_order"] == result["bitstring_columns_left_to_right"] ==
                        circuit["measurement_order"], "TERMINAL_RESULT_IDENTITY")
            sdk.require(result["shots"] == 1024 and sum(result["counts"].values()) == 1024,
                        "TERMINAL_SHOT_CONSERVATION")
            shots += result["shots"]
    sdk.require(len(seen) == manifest["circuit_count"] and shots == len(seen) * 1024 and
                set(ledger["query_ids"]) == seen, "TERMINAL_CIRCUIT_COVERAGE")
    return {"circuit_count": len(seen), "valid_shots": shots,
            "ledger_sha256": sdk.digest(sdk.read_bytes(app.root / "ledger.json"))}


def execute(path):
    spec = verify_spec(path)
    directory = path.parent
    manifest, stop = production_manifest(directory, spec)
    sdk.require(not stop.exists(), "PRODUCTION_SHARED_STOP")
    sdk.write_once(directory / "run.intent.json", {
        "run_id": spec["run_id"], "started_at": sdk.utc().isoformat(),
        "authorization_sha256": spec["authorization_sha256"],
        "manifest_sha256": sdk.digest(sdk.read_bytes(directory / "manifest.json")),
        "automatic_submit_retry": False, "query_sweeps_max": QUERY_SWEEPS,
        "query_cadence_seconds": QUERY_CADENCE_SECONDS,
        "submission_schedule": "PREPARE_ALL_THEN_SUBMIT_EACH_ONCE_THEN_QUERY_ORIGINAL_IDS"})
    def credential(name):
        sdk.require(name == "TIANYAN176_CONNECTION_KEY", "CREDENTIAL_SCOPE")
        return sdk.load_credential(name)
    def app():
        return sdk.CloudPackage(spec["campaign_path"], directory / "package.json",
                                credential_loader=credential,
                                transport=StopGatedTLS(directory / "network_gates", stop))
    progress = {"run_id": spec["run_id"], "state": "PREPARING", "submitted_circuits": 0,
                "completed_circuits": 0, "completed_batches": 0, "query_ids": []}
    batch_id = None
    current_app = None
    try:
        current_app = app()
        ledger = current_app.load_ledger()
        sdk.require(not ledger["batches"] and not ledger["query_ids"] and
                    ledger["read_requests_reserved"] == 0, "FRESH_LEDGER_REQUIRED")
        for row in manifest["batches"]:
            sdk.require(not stop.exists(), "PRODUCTION_SHARED_STOP")
            batch_id = row["batch_id"]
            current_app.prepare(sdk.read_json(directory / "batches" / (batch_id + ".json")))
        for row in manifest["batches"]:
            sdk.require(not stop.exists(), "PRODUCTION_SHARED_STOP")
            batch_id = row["batch_id"]
            current_app = app()
            receipt = current_app.submit(batch_id)
            entry = current_app.load_ledger()["batches"][batch_id]
            qids = sdk.query_ids({"data": {"query_ids": entry["query_ids"]}}, 5)
            sdk.require(entry["state"] == "QUERY_ID_PERSISTED" and receipt["query_ids"] == qids and
                        not set(qids).intersection(progress["query_ids"]), "SUBMIT_IDENTITY_INCOMPLETE")
            progress["query_ids"].extend(qids)
            progress["submitted_circuits"] += len(qids)
            progress.update(state="SUBMITTING", observed_at=sdk.utc().isoformat())
            sdk.replace_json(directory / "progress.json", progress)
            print(json.dumps(progress), flush=True)
        sdk.require(len(progress["query_ids"]) == manifest["circuit_count"], "SUBMISSION_COVERAGE")
        sdk.write_once(directory / "submission_result.json", dict(progress, state="QUERY_IDS_PERSISTED"))
        for sweep in range(QUERY_SWEEPS):
            if sweep:
                time.sleep(QUERY_CADENCE_SECONDS)
            complete = 0
            for row in manifest["batches"]:
                sdk.require(not stop.exists(), "PRODUCTION_SHARED_STOP")
                batch_id = row["batch_id"]
                current_app = app()
                result = current_app.query(batch_id)
                sdk.require(result["query_ids"] == current_app.load_ledger()["batches"][batch_id]["query_ids"],
                            "QUERY_IDENTITY_CHANGED")
                complete += result["state"] == "COMPLETED"
            progress.update(state="QUERYING", sweep=sweep + 1, completed_batches=complete,
                            completed_circuits=complete * 5, observed_at=sdk.utc().isoformat())
            sdk.replace_json(directory / "progress.json", progress)
            print(json.dumps(progress), flush=True)
            if complete == len(manifest["batches"]):
                terminal = completed_evidence(app(), manifest)
                result = dict(progress, state="COMPLETED", **terminal)
                sdk.write_once(directory / "result.json", result)
                sdk.replace_json(directory / "progress.json", result)
                return result
        pending = dict(progress, state="KNOWN_IDS_STILL_PENDING")
        sdk.write_once(directory / "query_limit.json", pending)
        sdk.replace_json(directory / "progress.json", pending)
        return pending
    except Exception as error:
        provider_failure = None
        if current_app is not None and batch_id is not None:
            try:
                provider_failure = terminal_failure(current_app, batch_id)
            except Exception:
                pass  # Preserve the triggering exception and all existing raw evidence.
        failure = dict(progress, state="STOPPED", batch_id=batch_id,
                       code=error.code if isinstance(error, sdk.ContractError) else type(error).__name__,
                       provider_failure=provider_failure, observed_at=sdk.utc().isoformat(),
                       automatic_submit_retry=False)
        sdk.write_once(directory / "failure.json", failure)
        if not stop.exists():
            try:
                sdk.write_once(stop, failure)
            except FileExistsError:
                pass
        sdk.replace_json(directory / "progress.json", failure)
        print(json.dumps(failure), flush=True)
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    execute(parser.parse_args().spec)

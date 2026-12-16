"""One explicitly authorized cqlib submit; bounded query-only continuation.

Keep SDK submit serialization, replace its retrying transport with an exclusive
claim and existing one-shot HTTPS proxy transport. Credentials stay in memory.
"""
from __future__ import annotations

import argparse
from collections import Counter
import contextlib
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from urllib.parse import urlencode

from cqlib import TianYanPlatform

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "05_code/diagnostics"))
from governed_https_proxy import request_once, _parse_target_and_proxy
from qas30_tianyan176_evidence import capture_resource_snapshot
from qf_quantum_worker import qas30_production_transport, qas30_tianyan, qas30_experiment

TARGET = "tianyan_swn"
ORIGIN = "https://qc.zdxlz.com"
QCIS = "X Q0\nM Q0"
SHOTS = 1024
NOISE = [{"id": 0, "noise_type": "depolarizing", "data": {"prob": 0.2, "num_qubits": 1}}]
RULES = [{"noise_id": 0, "add_type": 0, "gates": ["x"], "qubits": [0]}]


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_once(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(obj if isinstance(obj, bytes) else canonical(obj))
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)
    parent_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(parent_fd)
    finally:
        os.close(parent_fd)


def read(path):
    return json.loads(path.read_bytes())


def expected_submit(run_id):
    return {"circuit": [QCIS], "language": "qcis", "name": run_id,
            "lab_id": None, "lab_name": None, "shots": SHOTS, "computerCode": TARGET,
            "is_verify": True, "noise": NOISE, "nm": RULES}


def single_id(payload):
    values = payload.get("data", {}).get("query_ids") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else None
    if (not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], (str, int))
            or isinstance(values[0], bool) or not re.fullmatch(r"[0-9]{1,40}", str(values[0]))):
        raise ValueError("missing, partial, duplicate or malformed Query ID; no replay")
    return str(values[0])


def validate_result(payload, query_id):
    rows = payload.get("data", {}).get("experimentResultModelList")
    if not isinstance(rows, list) or not rows:
        return None
    if len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError("unexpected result cardinality")
    row = rows[0]
    if str(row.get("status", row.get("taskStatus", ""))).upper() in {"FAILED", "ERROR", "CANCELLED", "CANCELED"}:
        raise ValueError("provider task failed")
    ids = [str(row[k]) for k in ["query_id", "queryId", "experimentTaskId", "taskId"] if row.get(k) is not None]
    if not ids or any(value != query_id for value in ids):
        raise ValueError("result Query ID binding missing or mismatched")
    raw = row.get("resultStatus")
    if isinstance(raw, str):
        raw = json.loads(raw)
    if raw is None or raw == []:
        return None
    if not isinstance(raw, list) or len(raw) != SHOTS + 1 or raw[0] not in ([0], ["0"], ["Q0"]):
        raise ValueError("raw shot count or measurement header differs")
    if any(not isinstance(bits, list) or len(bits) != 1 or type(bits[0]) is not int or bits[0] not in (0, 1) for bits in raw[1:]):
        raise ValueError("invalid raw measurement row")
    counts = Counter(str(bits[0]) for bits in raw[1:])
    counts = {label: counts.get(label, 0) for label in ["0", "1"]}
    if sum(counts.values()) != SHOTS:
        raise ValueError("shots not conserved")
    probabilities = row.get("probability")
    if isinstance(probabilities, str):
        probabilities = json.loads(probabilities)
    if probabilities is not None:
        if not isinstance(probabilities, dict) or set(probabilities) - {"0", "1"}:
            raise ValueError("invalid probability output")
        numeric = {}
        for label in counts:
            value = probabilities.get(label, 0)
            if isinstance(value, bool):
                raise ValueError("invalid boolean probability")
            numeric[label] = float(value)
            if not math.isfinite(numeric[label]) or not 0 <= numeric[label] <= 1:
                raise ValueError("non-finite or out-of-range probability")
            if abs(numeric[label] - counts[label] / SHOTS) > 0.001:
                raise ValueError("provider probability disagrees with raw counts")
        if abs(sum(numeric.values()) - 1) > 0.001:
            raise ValueError("probabilities are not normalized")
    return {"queryId": query_id, "measurementOrder": ["Q0"], "shots": SHOTS, "counts": counts,
            "probabilitiesFromRaw": {key: value / SHOTS for key, value in counts.items()},
            "localExplicitModelProbabilities": {"0": 0.1, "1": 0.9},
            "noiseSeenAgainstIdealX": counts["0"] > 0,
            "interpretation": "One SDK connectivity/result probe; not a general cloud-model equivalence proof"}


class BoundSdk(TianYanPlatform):
    def __init__(self, token, exchange):
        super().__init__(login_key="", auto_login=False, machine_name=TARGET)
        self.access_token = token
        self._exchange = exchange

    def _send_request(self, path, method="GET", data=None, params=None, raise_for_code=True):
        return self._exchange(path, method.upper(), data, params)


class Exchange:
    def __init__(self, run, token):
        self.run, self.token = run, token
        self.query_number = 0
        self.submission_attempts = 0

    def authorize(self, action):
        envelope = read(self.run / "authorization.json")
        identity = read(self.run / "run_identity.json")
        t = datetime.now(timezone.utc)
        if (envelope["schemaVersion"] != "qf.swn-sdk-authorization.v1" or envelope["runId"] != self.run.name
                or envelope["target"] != TARGET or not envelope["authorized"] or action not in envelope["allowedActions"]
                or not datetime.fromisoformat(envelope["issuedAt"]) <= t <= datetime.fromisoformat(envelope["expiresAt"])
                or envelope["maxSubmissions"] != 1 or envelope["maxShots"] != SHOTS
                or envelope["sourceCommit"] != identity["sourceCommit"]):
            raise ValueError("authorization does not match this action")
        frozen = read(self.run / "freeze.json")
        for path, digest in frozen["implementationHashes"].items():
            if sha((ROOT / path).read_bytes()) != digest:
                raise ValueError("implementation changed after freeze")
        for path, digest in frozen["inputHashes"].items():
            if sha((self.run / path).read_bytes()) != digest:
                raise ValueError("run inputs changed after freeze")
        if sha(canonical(expected_submit(self.run.name))) != frozen["requestSha256"]:
            raise ValueError("submit payload changed after freeze")
        return sha(canonical(envelope))

    def __call__(self, path, method="GET", data=None, params=None):
        if path == TianYanPlatform.MACHINE_LIST_PATH and method == "GET" and data is None and params is None:
            action, stem = "DISCOVER", "discovery"
        elif path == TianYanPlatform.SUBMIT_EXP_PATH and method == "POST" and params is None:
            action, stem = "SUBMIT_ONCE", "submit"
            if self.submission_attempts or data != expected_submit(self.run.name):
                raise ValueError("duplicate or changed SDK submission refused")
            self.submission_attempts += 1
        elif path == TianYanPlatform.QUERY_EXP_PATH and method == "POST" and params is None:
            action = "QUERY_EXISTING"
            receipt = read(self.run / "submit_receipt.json")
            if receipt["state"] != "QUERY_ID_PERSISTED" or data != {"query_ids": [receipt["queryId"]]} or self.query_number >= 20:
                raise ValueError("query does not match accepted task or exceeds bound")
            self.query_number += 1
            stem = f"query_{self.query_number:02d}"
        else:
            raise ValueError("SDK endpoint/method outside exact allowlist")
        envelope_sha = self.authorize(action)
        snapshot, snapshot_sha = capture_resource_snapshot(workspace_root=ROOT, output_path=self.run / "resource" / f"{stem}.json")
        write_once(self.run / "intents" / f"{stem}.json", {"action": action, "runId": self.run.name,
            "target": TARGET, "authorizationSha256": envelope_sha, "resourceSha256": snapshot_sha,
            "requestSha256": sha(canonical(data)) if data is not None else None, "claimedAt": now(), "replayAllowed": False})
        qas30_experiment.require_fresh_green_snapshot(snapshot)
        body = canonical(data) if data is not None else None
        response = request_once(origin=ORIGIN, endpoint=path, method=method,
            headers={"basicToken": self.token, "Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            body=body, timeout_seconds=45, maximum_response_bytes=2_000_000)
        payload = json.loads(response.body)
        # Only task/discovery payloads enter material; never authentication bodies.
        if self.token and self.token in response.body.decode(errors="replace"):
            raise ValueError("credential-bearing provider response rejected from archive")
        if action == "DISCOVER":
            all_rows = payload.get("data", []) if isinstance(payload, dict) else []
            selected = [r for r in all_rows if isinstance(r, dict) and r.get("code") == TARGET] if isinstance(all_rows, list) else []
            safe = {"code": payload.get("code"), "data": [{k: r[k] for k in ["id", "code", "name", "status", "qubits", "qubitNum", "price", "type"] if k in r} for r in selected]}
            write_once(self.run / "responses" / f"{stem}.json", {"httpStatus": response.status_code, "payload": safe, "observedAt": now()})
            payload = safe
        else:
            # Preserve raw non-auth JSON bytes and their parsed envelope.
            write_once(self.run / "responses" / f"{stem}.raw.json", response.body)
            write_once(self.run / "responses" / f"{stem}.json", {"httpStatus": response.status_code,
                "rawBodySha256": sha(response.body), "payload": payload, "observedAt": now()})
        if response.status_code != 200 or not isinstance(payload, dict) or payload.get("code") != 0:
            raise ValueError(f"provider rejected {action}; consult sanitized receipt")
        return payload


class LoginTransport:
    def request_once(self, *, method, url, headers, timeout_seconds, form_body=None, **unused):
        if method != "POST" or url != ORIGIN + TianYanPlatform.LOGIN_PATH or form_body is None:
            raise ValueError("unexpected authentication request")
        response = request_once(origin=ORIGIN, endpoint=TianYanPlatform.LOGIN_PATH, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"}, body=urlencode(form_body).encode(),
            timeout_seconds=45, maximum_response_bytes=100_000)
        return qas30_tianyan.SingleAttemptHttpResponse(response.status_code, json.loads(response.body), {})


class Discard(io.TextIOBase):
    def write(self, text):
        return len(text)


def execute(run):
    if (run / "intents/login.json").exists():
        raise ValueError("run already attempted; execute is not replayable")
    _parse_target_and_proxy(ORIGIN)
    credential_file = ROOT / ".env"
    st = credential_file.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o600
            or st.st_nlink != 1 or not 1 <= st.st_size <= 65536
            or subprocess.run(["git", "check-ignore", "-q", "--", ".env"], cwd=ROOT).returncode != 0
            or subprocess.check_output(["git", "ls-files", "--", ".env"], cwd=ROOT).strip()):
        raise ValueError("credential metadata gate failed")
    guard = Exchange(run, "")
    auth_sha = guard.authorize("LOGIN")
    snapshot, snapshot_sha = capture_resource_snapshot(workspace_root=ROOT, output_path=run / "resource/login.json")
    write_once(run / "intents/login.json", {"action": "LOGIN", "authorizationSha256": auth_sha, "resourceSha256": snapshot_sha,
               "credentialName": "TIANYAN176_CONNECTION_KEY", "credentialMetadataPassed": True, "claimedAt": now()})
    key = qas30_production_transport.load_tianyan176_connection_key(credential_file)
    qas30_experiment.require_fresh_green_snapshot(snapshot)
    token = qas30_tianyan.login_once(key, transport=LoginTransport(), token_state=qas30_tianyan.InMemoryTokenState(),
                                    receipt_path=run / "auth/login.json", timeout_seconds=45)
    del key
    guard.token = token
    sdk = BoundSdk(token, guard)
    discovery = sdk._send_request(TianYanPlatform.MACHINE_LIST_PATH)
    rows = discovery["data"]
    if len(rows) != 1 or rows[0].get("status") != 0:
        raise ValueError("requested simulator not discovered running for this account")
    write_once(run / "request.json", expected_submit(run.name))
    ids = sdk.submit_experiment(QCIS, name=run.name, num_shots=SHOTS, machine_name=TARGET,
                                is_verify=True, noise=NOISE, rules=RULES)
    query_id = single_id({"data": {"query_ids": ids}})
    response_id = single_id(read(run / "responses/submit.json")["payload"])
    if query_id != response_id:
        raise ValueError("SDK/provider Query ID mismatch")
    write_once(run / "submit_receipt.json", {"runId": run.name, "target": TARGET, "state": "QUERY_ID_PERSISTED",
               "queryId": query_id, "shots": SHOTS, "sdk": "cqlib", "sdkVersion": importlib.metadata.version("cqlib"),
               "submitHttpAttempts": guard.submission_attempts, "resubmitAllowed": False, "persistedAt": now()})
    print(json.dumps({"state": "QUERY_ID_PERSISTED", "queryId": query_id, "target": TARGET, "shots": SHOTS}), file=sys.__stdout__, flush=True)
    for attempt in range(20):
        if attempt:
            time.sleep(5)
        payload = sdk._send_request(TianYanPlatform.QUERY_EXP_PATH, method="POST", data={"query_ids": [query_id]})
        result = validate_result(payload, query_id)
        if result is not None:
            result.update(schemaVersion="qf.swn-sdk-result.v1", runId=run.name, target=TARGET,
                          executionMode="CLOUD_NOISY_SIMULATOR", scientificStatus="REAL_CLOUD_SIMULATOR_RESULT", completedAt=now())
            write_once(run / "result.json", result)
            print(json.dumps(result), file=sys.__stdout__, flush=True)
            return "COMPLETED"
    return "ACCEPTED_PENDING_QUERY_ONLY"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    run = (ROOT / args.run).resolve()
    if run.parent != ROOT / "04_experiments/runs" or not (run / "freeze.json").is_file():
        raise SystemExit("frozen active run required")
    logging.disable(logging.CRITICAL)
    try:
        with contextlib.redirect_stdout(Discard()), contextlib.redirect_stderr(Discard()):
            state = execute(run)
        write_once(run / "terminal.json", {"state": state, "at": now(), "resubmitAllowed": False})
    except Exception as error:
        state = "UNKNOWN_SUBMIT_OUTCOME" if (run / "intents/submit.json").exists() and not (run / "submit_receipt.json").exists() else "STOPPED_QUERY_ONLY" if (run / "submit_receipt.json").exists() else "STOPPED_BEFORE_SUBMIT"
        if not (run / "terminal.json").exists():
            write_once(run / "terminal.json", {"state": state, "errorType": type(error).__name__, "at": now(), "resubmitAllowed": False})
        print(json.dumps({"state": state, "errorType": type(error).__name__, "detail": "See run receipts; no automatic replay"}))
        raise SystemExit(2)

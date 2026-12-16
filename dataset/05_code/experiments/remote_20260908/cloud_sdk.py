"""Frozen cloud simulator batches through cqlib serialization and one-shot TLS.

The CLI has no hardware submission route. Network operations occur only in the
explicit observe/submit/query commands; imports, describe and prepare are local.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import http.client
import importlib.metadata
import inspect
import json
import math
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import time
from urllib.parse import urlencode

import jsonschema
from cqlib import TianYanPlatform

CAMPAIGN_ID = "e01_e07_remote_20260907T160709Z"
PACKAGE_ID = "E07_sdk_reference_package"
NATIVE_PACKAGE_ID = "E07_sdk_reference_native_v2"
DIAGNOSTIC_PACKAGE_ID = "E07_sdk_noise_diagnostic_v3"
REPRODUCTION_PACKAGE_ID = "E07_sdk_noise_reproduction_20260908_v4"
REPRODUCTION_OBSERVATION_ID = "E07_sdk_noise_observation_20260908_v4"
ISOLATION_PACKAGE_ID = "E07_sdk_noise_isolation_20260908_v5"
SYNTAX_PACKAGE_ID = "E07_sdk_noise_syntax_20260908_v6"
REPAIRED_PACKAGE_ID = "E07_sdk_noise_repaired_20260908_v7"
MATCHED_PACKAGE_IDS = ("E07_hwmatched_control_20260908_v1",) + tuple(
    f"E07_hwmatched_noise_20260908_v1_s{i:02d}" for i in range(16))
MATCHED_PRODUCTION_V2_IDS = tuple(
    f"E07_hwmatched_noise_20260908_v2_s{i:02d}" for i in range(16))
MATCHED_DIAGNOSTIC_IDS = ("E07_hwmatched_diagnostic_20260908_v2", "E07_hwmatched_recompiled_20260908_v3")
OBSERVATION_ID = "E07_sdk_reference_observation"
SIMULATORS = ("tianyan_sw", "tianyan_swn")
HARDWARE = ("tianyan176", "tianyan-287")
HOST = "qc.zdxlz.com"
CODE = Path(__file__).resolve()
SCHEMA = CODE.with_name("cloud_sdk_schema.json")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}\Z")
SHA = re.compile(r"[a-f0-9]{64}\Z")
MAX_RESPONSE = 8 * 1024 * 1024
STICKY = {"SUBMIT_INTENT_DURABLE", "UNKNOWN_SUBMIT_OUTCOME", "RESULT_INVALID"}


class ContractError(RuntimeError):
    """A stable error code; provider text and secrets never enter exceptions."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def require(condition, code):
    if not condition:
        raise ContractError(code)


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def utc():
    return datetime.now(timezone.utc)


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "TIMEZONE_REQUIRED")
    return parsed


def read_bytes(path, limit=MAX_RESPONSE):
    path = Path(path)
    require(not path.is_symlink(), "SYMLINK_INPUT")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_size <= limit, "INPUT_FILE_INVALID")
        chunks = []
        remaining = limit + 1
        while remaining:
            part = os.read(fd, min(remaining, 1024 * 1024))
            if not part:
                break
            chunks.append(part)
            remaining -= len(part)
        result = b"".join(chunks)
        require(len(result) <= limit, "INPUT_TOO_LARGE")
        return result
    finally:
        os.close(fd)


def read_json(path):
    return json.loads(read_bytes(path), parse_constant=lambda _: (_ for _ in ()).throw(ContractError("NONFINITE_JSON")))


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_once(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(path.parent.resolve() == path.parent.absolute(), "SYMLINK_OUTPUT_PARENT")
    data = value if isinstance(value, bytes) else canonical(value)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    finally:
        os.close(fd)
    sync_dir(path.parent)


def replace_json(path, value):
    temporary = path.with_name(path.name + f".{os.getpid()}.{time.monotonic_ns()}.tmp")
    write_once(temporary, value)
    os.replace(temporary, path)
    sync_dir(path.parent)


def sdk_identity():
    require(importlib.metadata.version("cqlib") == "1.3.11", "SDK_VERSION_CHANGED")
    return {"version": "1.3.11", "source_sha256": digest(read_bytes(inspect.getfile(TianYanPlatform))),
            "implementation_hashes": {p.name: digest(read_bytes(p)) for p in (CODE, SCHEMA)}}


class SerializationSdk(TianYanPlatform):
    def __init__(self, target):
        super().__init__(login_key="", auto_login=False, machine_name=target)
        self.serialized = None

    def _send_request(self, path, method="GET", data=None, params=None, **unused):
        require(path == self.SUBMIT_EXP_PATH and method.upper() == "POST" and params is None,
                "SERIALIZATION_ENDPOINT_INVALID")
        require(self.serialized is None, "SERIALIZATION_CALL_COUNT")
        self.serialized = json.loads(canonical(data))
        return {"code": 0, "data": {"query_ids": []}}


def measurement_order(qcis, maximum):
    measured, used = [], set()
    arities = {"H": (1, 0), "X": (1, 0), "Y": (1, 0), "Z": (1, 0),
               "X2P": (1, 0), "X2M": (1, 0), "Y2P": (1, 0), "Y2M": (1, 0),
               "S": (1, 0), "S+": (1, 0), "T": (1, 0), "T+": (1, 0),
               "RX": (1, 1), "RY": (1, 1), "RZ": (1, 1), "I": (1, 1),
               "CX": (2, 0), "CZ": (2, 0), "SWAP": (2, 0), "M": (1, 0)}
    lines = [line.strip() for line in qcis.splitlines() if line.strip()]
    require(1 <= len(lines) <= 10000, "CIRCUIT_SIZE_INVALID")
    for line in lines:
        tokens = line.split()
        require(tokens[0] in arities, "UNSUPPORTED_GATE")
        qn, an = arities[tokens[0]]
        require(len(tokens) == 1 + qn + an, "GATE_ARITY_INVALID")
        require(all(re.fullmatch(r"Q[0-9]{1,4}", q) for q in tokens[1:1+qn]), "QUBIT_TOKEN_INVALID")
        qs = [int(q[1:]) for q in tokens[1:1+qn]]
        require(len(set(qs)) == qn, "DUPLICATE_GATE_QUBIT")
        used.update(qs)
        if an:
            try:
                angle = float(tokens[-1])
            except ValueError:
                raise ContractError("NUMERIC_PARAMETER_REQUIRED") from None
            require(math.isfinite(angle), "NONFINITE_ANGLE")
        if tokens[0] == "M":
            require(qs[0] not in measured, "DUPLICATE_MEASUREMENT")
            measured.append(qs[0])
        else:
            require(not measured, "MID_CIRCUIT_MEASUREMENT")
    require(1 <= len(used) <= maximum and measured, "QUBIT_LIMIT_OR_MEASUREMENT")
    return measured


def serialize_batch(batch, package):
    require(isinstance(batch, dict), "BATCH_OBJECT_REQUIRED")
    allowed = {"batch_id", "target", "shots", "circuits", "noise", "rules", "parameters", "values"}
    require(set(batch) <= allowed and {"batch_id", "target", "shots", "circuits"} <= set(batch), "BATCH_FIELDS")
    require(isinstance(batch["batch_id"], str) and IDENTIFIER.fullmatch(batch["batch_id"]), "BATCH_ID_INVALID")
    require(batch["target"] in SIMULATORS, "HARDWARE_SUBMISSION_UNAVAILABLE")
    require(type(batch["shots"]) is int and batch["shots"] == 1024, "SHOTS_CONTRACT")
    circuits = batch["circuits"]
    require(isinstance(circuits, list) and 1 <= len(circuits) <= 5, "ATOMIC_BATCH_SIZE")
    ids = []
    for circuit in circuits:
        require(isinstance(circuit, dict) and set(circuit) == {"circuit_id", "qcis", "measurement_order"}, "CIRCUIT_FIELDS")
        require(isinstance(circuit["circuit_id"], str) and IDENTIFIER.fullmatch(circuit["circuit_id"]), "CIRCUIT_ID_INVALID")
        require(isinstance(circuit["qcis"], str), "QCIS_TEXT_REQUIRED")
        require(isinstance(circuit["measurement_order"], list) and
                all(type(q) is int and q >= 0 for q in circuit["measurement_order"]), "MEASUREMENT_ORDER_INVALID")
        ids.append(circuit["circuit_id"])
    require(len(set(ids)) == len(ids), "DUPLICATE_CIRCUIT_ID")
    if batch["target"] == "tianyan_sw":
        require("noise" not in batch and "rules" not in batch, "IDEAL_NOISE_FIELDS")
    else:
        require(isinstance(batch.get("noise"), list) and isinstance(batch.get("rules"), list), "NOISE_RULES_REQUIRED")
        validate_noise(batch["noise"], batch["rules"])
    require(("parameters" in batch) == ("values" in batch), "PARAMETERS_VALUES_PAIR")
    kwargs = {k: batch[k] for k in ("noise", "rules", "parameters", "values") if k in batch}
    if "values" in kwargs:
        require(len(kwargs["parameters"]) == len(kwargs["values"]) == len(circuits), "PARAMETER_VECTOR_COUNT")
        for names, values in zip(kwargs["parameters"], kwargs["values"]):
            require(isinstance(names, list) and isinstance(values, list) and len(names) == len(values), "PARAMETER_SHAPE")
            require(all(isinstance(n, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n) for n in names)
                    and len(set(names)) == len(names), "PARAMETER_NAMES")
            require(all(type(v) in (int, float) and math.isfinite(v) for v in values), "PARAMETER_VALUES")
        for circuit, names in zip(circuits, kwargs["parameters"]):
            placeholders = re.findall(r"\{(\w+)\}", circuit["qcis"].upper())
            require(len(placeholders) == len(names) and set(placeholders) == {n.upper() for n in names},
                    "SDK_PARAMETER_PLACEHOLDERS")
    sdk = SerializationSdk(batch["target"])
    sdk.submit_experiment([c["qcis"] for c in circuits], name=package["package_id"] + "_" + batch["batch_id"],
                          machine_name=batch["target"], num_shots=batch["shots"], is_verify=True, **kwargs)
    payload = sdk.serialized
    require(payload is not None and len(payload["circuit"]) == len(circuits), "SDK_SERIALIZATION_INVALID")
    for c, text in zip(circuits, payload["circuit"]):
        require(measurement_order(text, package["max_qubits"]) == c["measurement_order"], "MEASUREMENT_ORDER_CHANGED")
    require(len(canonical(payload)) <= 1024 * 1024, "REQUEST_TOO_LARGE")
    return payload


def validate_noise(noise, rules):
    require(len(noise) <= 32 and len(rules) <= 128, "NOISE_SIZE_LIMIT")
    by_id = {}
    supported = {"depolarizing", "bitflip", "phaseflip", "phasebitflip", "damping",
                 "bit_flip", "phase_flip", "bit_phase_flip", "pauli",
                 "amplitude_damping", "phase_damping", "readout"}
    for n in noise:
        require(isinstance(n, dict) and set(n) == {"id", "noise_type", "data"}, "NOISE_FIELDS")
        require(type(n["id"]) is int and n["id"] >= 0 and n["id"] not in by_id, "NOISE_ID")
        require(n["noise_type"] in supported and isinstance(n["data"], dict), "NOISE_CHANNEL")
        canonical(n)
        by_id[n["id"]] = n
    for rule in rules:
        require(isinstance(rule, dict) and set(rule) <= {"noise_id", "add_type", "gates", "qubits"}
                and {"noise_id", "add_type"} <= set(rule), "NOISE_RULE_FIELDS")
        require(type(rule["noise_id"]) is int and rule["noise_id"] in by_id and
                type(rule["add_type"]) is int and rule["add_type"] in (0, 1, 2), "NOISE_RULE_ID")
        if "gates" in rule:
            require(isinstance(rule["gates"], list) and rule["gates"] and
                    all(isinstance(g, str) and re.fullmatch(r"[a-z][a-z0-9+]*", g) for g in rule["gates"]), "CLOUD_GATE_SELECTOR")
        if "qubits" in rule:
            require(isinstance(rule["qubits"], list) and rule["qubits"] and
                    all(type(q) is int and q >= 0 for q in rule["qubits"]), "CLOUD_QUBIT_SELECTOR")


def load_credential(name):
    require(os.geteuid() != 0, "ORDINARY_USER_REQUIRED")
    require(name in ("TIANYAN176_CONNECTION_KEY", "TIANYAN287_CONNECTION_KEY"), "CREDENTIAL_SELECTOR")
    path = Path.home() / "Downloads" / ".env"
    require(path.parent.resolve() == path.parent.absolute(), "CREDENTIAL_PARENT_SYMLINK")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        first = os.fstat(fd)
        require(stat.S_ISREG(first.st_mode) and first.st_uid == os.geteuid() and
                stat.S_IMODE(first.st_mode) == 0o600 and first.st_nlink == 1 and 1 <= first.st_size <= 65536,
                "CREDENTIAL_METADATA")
        raw = os.read(fd, 65537)
        last = os.fstat(fd)
    finally:
        os.close(fd)
    linked = path.lstat()
    identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode, st.st_uid, st.st_nlink)
    require(identity(first) == identity(last) == identity(linked) and len(raw) == first.st_size, "CREDENTIAL_CHANGED")
    # Downloads is outside the checkout; reject any enclosing Git index entry.
    import subprocess
    probe = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if probe.returncode == 0:
        root = Path(probe.stdout.strip())
        tracked = subprocess.check_output(["git", "-C", str(root), "ls-files", "--", str(path.relative_to(root))])
        require(not tracked.strip(), "CREDENTIAL_TRACKED")
    selected = []
    for line in raw.decode("utf-8").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            selected.append(value)
    require(len(selected) == 1 and selected[0] and selected[0] == selected[0].strip()
            and not any(c in selected[0] for c in "\r\n\x00"), "CREDENTIAL_VALUE_INVALID")
    return selected[0]


class DirectTLS:
    """One verified TLS connection; environment proxies and SDK retries unused."""

    def __call__(self, method, path, headers, body):
        allowed = {TianYanPlatform.LOGIN_PATH, TianYanPlatform.MACHINE_LIST_PATH,
                   TianYanPlatform.SUBMIT_EXP_PATH, TianYanPlatform.QUERY_EXP_PATH}
        allowed.update(TianYanPlatform.DOWNLOAD_CONFIG_PATH + "/" + t for t in HARDWARE)
        require(path in allowed and method in ("GET", "POST"), "ENDPOINT_NOT_ALLOWED")
        connection = http.client.HTTPSConnection(HOST, timeout=45, context=ssl.create_default_context())
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, "RESPONSE_TOO_LARGE")
            return response.status, raw
        finally:
            connection.close()


def resource_gate():
    def sample():
        rows = {}
        for line in Path("/proc/stat").read_text().splitlines():
            parts = line.split()
            if re.fullmatch(r"cpu[0-9]+", parts[0]):
                values = list(map(int, parts[1:9]))
                rows[int(parts[0][3:])] = (sum(values), values[3] + values[4])
        return rows
    affinity = sorted(os.sched_getaffinity(0))
    before = sample()
    time.sleep(0.2)
    after = sample()
    total = sum(after[c][0] - before[c][0] for c in affinity)
    idle = sum(after[c][1] - before[c][1] for c in affinity)
    require(total > 0, "CPU_SAMPLE_UNAVAILABLE")
    memory = {line.split(":")[0]: int(line.split()[1]) * 1024
              for line in Path("/proc/meminfo").read_text().splitlines()}
    busy = 100 * (1 - idle / total)
    return {"observed_at": utc().isoformat(), "cpu_affinity": affinity,
            "cpu_busy_percent": busy, "memory_available_bytes": memory["MemAvailable"],
            "cpu_busy_limit": 85, "memory_required_bytes": 768 * 1024 * 1024,
            "passed": busy < 85 and memory["MemAvailable"] >= 768 * 1024 * 1024}


def query_ids(payload, count):
    values = payload.get("data", {}).get("query_ids") if isinstance(payload.get("data"), dict) else None
    require(isinstance(values, list) and len(values) == count, "INCOMPLETE_QUERY_IDS")
    require(all(type(v) in (int, str) and re.fullmatch(r"[0-9]{1,40}", str(v)) for v in values), "QUERY_ID_FORMAT")
    ids = [str(v) for v in values]
    require(all(str(int(v)) == v for v in ids) and len(set(ids)) == count, "DUPLICATE_OR_NONCANONICAL_QUERY_IDS")
    return ids


def validate_results(payload, ids, circuits, shots):
    data = payload.get("data")
    require(isinstance(data, dict), "RESULT_ENVELOPE")
    rows = data.get("experimentResultModelList")
    require(isinstance(rows, list), "RESULT_ROWS")
    results, seen = {}, set()
    for row in rows:
        require(isinstance(row, dict), "RESULT_ROW")
        aliases = [str(row[k]) for k in ("query_id", "queryId", "experimentTaskId", "taskId") if row.get(k) is not None]
        require(aliases and len(set(aliases)) == 1 and aliases[0] in ids and aliases[0] not in seen, "RESULT_ID_BINDING")
        qid = aliases[0]
        seen.add(qid)
        status = str(row.get("status", row.get("taskStatus", ""))).upper()
        require(status not in {"FAILED", "ERROR", "CANCELLED", "CANCELED"}, "PROVIDER_TASK_FAILED")
        samples = row.get("resultStatus")
        if isinstance(samples, str):
            samples = json.loads(samples)
        if samples is None or samples == []:
            continue
        require(isinstance(samples, list) and len(samples) == shots + 1, "RAW_SHOT_COUNT")
        expected = circuits[ids.index(qid)]["measurement_order"]
        header = samples[0]
        require(isinstance(header, list) and all(type(q) in (int, str) and
                re.fullmatch(r"Q?[0-9]+", str(q)) for q in header), "MEASUREMENT_HEADER")
        normalized = [int(str(q).removeprefix("Q")) for q in header]
        require(normalized == expected, "MEASUREMENT_ORDER_MISMATCH")
        counts = {}
        for values in samples[1:]:
            require(isinstance(values, list) and len(values) == len(expected) and
                    all(type(v) is int and v in (0, 1) for v in values), "SHOT_VALUES")
            key = "".join(map(str, values))
            counts[key] = counts.get(key, 0) + 1
        require(sum(counts.values()) == shots, "SHOT_CONSERVATION")
        probabilities = row.get("probability")
        if isinstance(probabilities, str):
            probabilities = json.loads(probabilities)
        if probabilities is not None:
            require(isinstance(probabilities, dict), "PROBABILITY_OBJECT")
            require(all(isinstance(k, str) and re.fullmatch(r"[01]{" + str(len(expected)) + r"}", k)
                        and type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1
                        for k, v in probabilities.items()), "PROBABILITY_VALUES")
            require(abs(sum(probabilities.values()) - 1) <= 0.001, "PROBABILITY_NORMALIZATION")
            # SDK probability keys reverse the raw shot columns; preserve both axes explicitly.
            probabilities = {k[::-1]:v for k,v in probabilities.items()}
            require(all(abs(probabilities.get(k, 0) - counts.get(k, 0)/shots) <= 0.001
                        for k in set(probabilities) | set(counts)), "PROBABILITY_COUNTS_MISMATCH")
        results[qid] = {"query_id": qid, "circuit_id": circuits[ids.index(qid)]["circuit_id"],
                        "measurement_order": expected, "bitstring_columns_left_to_right": expected,
                        "provider_probability_columns_left_to_right": list(reversed(expected)),
                        "shots": shots, "counts": counts, "probabilities": {k: v/shots for k,v in counts.items()}}
    return results


class CloudPackage:
    def __init__(self, campaign_path, package_path, *, transport=None, credential_loader=None, gate=None):
        self.campaign_path, self.package_path = Path(campaign_path).resolve(), Path(package_path).resolve()
        self.campaign_bytes, self.package_bytes = read_bytes(self.campaign_path), read_bytes(self.package_path)
        self.campaign, self.package = json.loads(self.campaign_bytes), json.loads(self.package_bytes)
        jsonschema.Draft202012Validator(read_json(SCHEMA)).validate(self.package)
        p = self.package
        require(self.campaign["campaign_id"] == p["campaign_id"] == CAMPAIGN_ID and p["package_id"] in (PACKAGE_ID, NATIVE_PACKAGE_ID, DIAGNOSTIC_PACKAGE_ID, OBSERVATION_ID, REPRODUCTION_PACKAGE_ID, REPRODUCTION_OBSERVATION_ID, ISOLATION_PACKAGE_ID, SYNTAX_PACKAGE_ID, REPAIRED_PACKAGE_ID) + MATCHED_PACKAGE_IDS + MATCHED_PRODUCTION_V2_IDS + MATCHED_DIAGNOSTIC_IDS, "CAMPAIGN_IDENTITY")
        require(os.geteuid() != 0, "ORDINARY_USER_REQUIRED")
        if p["package_id"] in (OBSERVATION_ID, REPRODUCTION_OBSERVATION_ID):
            require(set(p["allowed_actions"]) <= {"LOGIN", "DISCOVER", "READ_CONFIG"}, "OBSERVATION_ACTION_SCOPE")
        if p["package_id"] in (REPRODUCTION_PACKAGE_ID, REPRODUCTION_OBSERVATION_ID, ISOLATION_PACKAGE_ID, SYNTAX_PACKAGE_ID, REPAIRED_PACKAGE_ID) + MATCHED_PACKAGE_IDS + MATCHED_PRODUCTION_V2_IDS + MATCHED_DIAGNOSTIC_IDS:
            require("READ_CONFIG" not in p["allowed_actions"], "REPRODUCTION_SIMULATOR_ONLY")
        require(p["campaign_sha256"] == digest(self.campaign_bytes) and
                p["source_commit"] == self.campaign["source_commit"], "CAMPAIGN_HASH_OR_SOURCE")
        self.root = Path(p["ledger_root"])
        require(self.root.is_absolute() and self.root == Path(self.campaign["remote_root"]) / p["package_id"] / "ledger", "LEDGER_ROOT_BINDING")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(self.root.resolve() == self.root and self.root.stat().st_uid == os.geteuid(), "LEDGER_ROOT_UNSAFE")
        self.transport = transport or DirectTLS()
        self.credential_loader = credential_loader or load_credential
        self.gate = gate or resource_gate
        self.package_sha = digest(self.package_bytes)
        self.token = None
        self.credential = None
        self.authorize("LOGIN")
        with self.lock():
            if not (self.root / "ledger.json").exists():
                write_once(self.root / "ledger.json", {"schema_version": "qf.cloud-sdk-ledger.v1",
                    "campaign_id": CAMPAIGN_ID, "package_sha256": self.package_sha,
                    "read_requests_reserved": 0, "batches": {}, "query_ids": {}})
            self.load_ledger()

    @contextlib.contextmanager
    def lock(self):
        fd = os.open(self.root / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def authorize(self, action):
        p = self.package
        require(digest(read_bytes(self.package_path)) == self.package_sha and
                digest(read_bytes(self.campaign_path)) == p["campaign_sha256"], "FROZEN_INPUT_CHANGED")
        require(p["authorized"] is True and action in p["allowed_actions"] and
                timestamp(p["issued_at"]) <= utc() <= timestamp(p["expires_at"]), "AUTHORIZATION_EXPIRED_OR_ACTION")
        current = sdk_identity()
        require(current["source_sha256"] == p["sdk_source_sha256"] and
                current["implementation_hashes"] == p["implementation_hashes"], "IMPLEMENTATION_OR_SDK_CHANGED")

    def load_ledger(self):
        value = read_json(self.root / "ledger.json")
        require(value["package_sha256"] == self.package_sha, "LEDGER_PACKAGE_CHANGED")
        return value

    def save_ledger(self, ledger):
        replace_json(self.root / "ledger.json", ledger)

    def batch(self, batch_id):
        require(isinstance(batch_id, str) and IDENTIFIER.fullmatch(batch_id), "BATCH_ID_INVALID")
        frozen = read_json(self.root / "batches" / (batch_id + ".json"))
        ledger = self.load_ledger()
        require(digest(canonical(frozen)) == ledger["batches"][batch_id]["freeze_sha256"], "BATCH_FREEZE_CHANGED")
        require(frozen["request"] == serialize_batch(frozen["batch"], self.package), "SERIALIZED_REQUEST_CHANGED")
        return frozen

    def hazards(self, ledger):
        return [bid for bid, row in ledger["batches"].items() if row["state"] in STICKY or
                ((self.root / "submit" / (bid + ".intent.json")).exists() and row["state"] == "PREPARED")]

    def prepare(self, batch):
        require(self.package["package_id"] in (PACKAGE_ID,NATIVE_PACKAGE_ID,DIAGNOSTIC_PACKAGE_ID,REPRODUCTION_PACKAGE_ID,ISOLATION_PACKAGE_ID,SYNTAX_PACKAGE_ID,REPAIRED_PACKAGE_ID) + MATCHED_PACKAGE_IDS + MATCHED_PRODUCTION_V2_IDS + MATCHED_DIAGNOSTIC_IDS, "REFERENCE_PACKAGE_REQUIRED")
        if self.package["package_id"] in (REPRODUCTION_PACKAGE_ID,ISOLATION_PACKAGE_ID,SYNTAX_PACKAGE_ID,REPAIRED_PACKAGE_ID) + MATCHED_PACKAGE_IDS + MATCHED_PRODUCTION_V2_IDS + MATCHED_DIAGNOSTIC_IDS:
            require(batch.get("target") == "tianyan_swn", "REPRODUCTION_NOISE_TARGET_ONLY")
        self.authorize("SUBMIT")
        request = serialize_batch(batch, self.package)
        frozen = {"schema_version": "qf.cloud-sdk-batch.v1", "package_sha256": self.package_sha,
                  "batch": batch, "request": request, "request_sha256": digest(canonical(request)),
                  "sdk": sdk_identity()}
        bid = batch["batch_id"]
        with self.lock():
            ledger = self.load_ledger()
            require(bid not in ledger["batches"], "BATCH_ALREADY_PREPARED")
            require(not self.hazards(ledger), "PACKAGE_STICKY_STOP")
            existing = [row for row in ledger["batches"].values() if row["target"] == batch["target"]]
            used_ids = {cid for row in existing for cid in row["circuit_ids"]}
            require(not used_ids.intersection(c["circuit_id"] for c in batch["circuits"]), "CIRCUIT_ALREADY_RESERVED")
            count = len(batch["circuits"])
            target_budget = self.package["target_budgets"][batch["target"]]
            require(sum(r["circuit_count"] for r in existing) + count <= target_budget["max_circuits"] and
                    sum(r["shots"] for r in existing) + count * batch["shots"] <= target_budget["max_shots"], "TARGET_BUDGET_EXCEEDED")
            require(sum(r["shots"] for r in ledger["batches"].values()) + count * batch["shots"] <= self.package["max_total_shots"], "TOTAL_BUDGET_EXCEEDED")
            require(len(ledger["batches"]) < self.package["max_submit_requests"], "SUBMIT_REQUEST_BUDGET")
            write_once(self.root / "batches" / (bid + ".json"), frozen)
            ledger["batches"][bid] = {"state": "PREPARED", "target": batch["target"],
                "circuit_ids": [c["circuit_id"] for c in batch["circuits"]], "circuit_count": count,
                "shots": count * batch["shots"], "freeze_sha256": digest(canonical(frozen)),
                "request_sha256": frozen["request_sha256"], "query_ids": []}
            self.save_ledger(ledger)
        return {"state": "PREPARED", "batch_id": bid, "request_sha256": frozen["request_sha256"]}

    def read_request(self, action, method, path, data=None, *, form=False):
        endpoints = {"LOGIN": ("POST", TianYanPlatform.LOGIN_PATH),
                     "DISCOVER": ("GET", TianYanPlatform.MACHINE_LIST_PATH),
                     "QUERY": ("POST", TianYanPlatform.QUERY_EXP_PATH)}
        permitted = ((method, path) == endpoints.get(action) if action in endpoints else
                     action == "READ_CONFIG" and method == "GET" and
                     path in {TianYanPlatform.DOWNLOAD_CONFIG_PATH + "/" + t for t in HARDWARE})
        require(permitted and form == (action == "LOGIN"), "READ_ACTION_ENDPOINT_MISMATCH")
        self.authorize(action)
        with self.lock():
            ledger = self.load_ledger()
            sequence = ledger["read_requests_reserved"] + 1
            require(sequence <= self.package["max_read_requests"], "READ_REQUEST_BUDGET")
            stem = f"{sequence:06d}"
            safe = {"action": action, "path": path, "method": method, "package_sha256": self.package_sha,
                    "observed_at": utc().isoformat(), "automatic_retry": False}
            if action != "LOGIN":
                safe["request_sha256"] = digest(canonical(data))
            write_once(self.root / "reads" / (stem + ".intent.json"), safe)
            ledger["read_requests_reserved"] = sequence
            self.save_ledger(ledger)
        headers = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"}
        if self.token:
            headers.update(basicToken=self.token, Authorization="Bearer " + self.token)
        body = urlencode(data).encode() if form else canonical(data) if data is not None else None
        try:
            status, raw = self.transport(method, path, headers, body)
            payload = json.loads(raw)
            require(isinstance(payload, dict), "PROVIDER_ENVELOPE")
            if action == "LOGIN":
                token = payload.get("data", {}).get("access_token") if isinstance(payload.get("data"), dict) else None
                accepted = status == 200 and payload.get("code") == 0 and isinstance(token, str) and token and not any(c in token for c in "\r\n\x00")
                write_once(self.root / "reads" / (stem + ".receipt.json"), {**safe, "http_status": status,
                    "state": "TOKEN_MEMORY_ONLY" if accepted else "LOGIN_REJECTED", "token_persisted": False})
                require(accepted, "LOGIN_REJECTED")
                return token
            self.safe_response(raw)
            write_once(self.root / "reads" / (stem + ".raw.json"), raw)
            write_once(self.root / "reads" / (stem + ".receipt.json"), {**safe, "http_status": status, "response_sha256": digest(raw)})
            require(status == 200 and payload.get("code") == 0, "PROVIDER_READ_REJECTED")
            return payload
        except Exception:
            if not (self.root / "reads" / (stem + ".error.json")).exists():
                write_once(self.root / "reads" / (stem + ".error.json"), {"action": action, "state": "READ_INTERRUPTED", "automatic_retry": False})
            raise ContractError("READ_INTERRUPTED") from None

    def safe_response(self, raw):
        require(len(raw) <= MAX_RESPONSE, "RESPONSE_TOO_LARGE")
        for secret in (self.token, self.credential):
            require(not secret or secret.encode() not in raw, "SECRET_IN_PROVIDER_RESPONSE")

    def login(self, target="tianyan_sw"):
        require(target in SIMULATORS + HARDWARE and self.token is None, "LOGIN_TARGET_OR_RELOGIN")
        if self.package["package_id"] in (REPRODUCTION_PACKAGE_ID, REPRODUCTION_OBSERVATION_ID, ISOLATION_PACKAGE_ID, SYNTAX_PACKAGE_ID, REPAIRED_PACKAGE_ID) + MATCHED_PACKAGE_IDS + MATCHED_PRODUCTION_V2_IDS + MATCHED_DIAGNOSTIC_IDS:
            require(target == "tianyan_swn", "REPRODUCTION_NOISE_TARGET_ONLY")
        name = "TIANYAN287_CONNECTION_KEY" if target == "tianyan-287" else "TIANYAN176_CONNECTION_KEY"
        self.credential = self.credential_loader(name)
        self.token = self.read_request("LOGIN", "POST", TianYanPlatform.LOGIN_PATH,
            {"grant_type": "openId", "openId": self.credential, "account_type": "member"}, form=True)
        return {"state": "TOKEN_MEMORY_ONLY", "credential_name": name}

    def discover(self, target):
        payload = self.read_request("DISCOVER", "GET", TianYanPlatform.MACHINE_LIST_PATH)
        rows = payload.get("data")
        require(isinstance(rows, list), "DEVICE_LIST_INVALID")
        matches = [r for r in rows if isinstance(r, dict) and r.get("code") == target]
        require(len(matches) == 1, "DEVICE_NOT_UNIQUELY_VISIBLE")
        return matches[0]

    def observe(self, mode, target):
        require(target in SIMULATORS + HARDWARE and mode in ("login", "devices", "quota", "config"), "OBSERVATION_MODE")
        result = self.login(target)
        if mode == "login":
            return result
        row = self.discover(target)
        if mode == "config":
            require(target in HARDWARE, "HARDWARE_CONFIG_TARGET")
            config = self.read_request("READ_CONFIG", "GET", TianYanPlatform.DOWNLOAD_CONFIG_PATH + "/" + target)
            return {"state": "DEVICE_CONFIG_OBSERVED", "target": target, "data": config.get("data")}
        return {"state": "DEVICE_OBSERVED", "target": target, "device": row,
                "zero_cost_status": "PENDING_ZERO_COST_VERIFICATION",
                "quota_basis": "Device list fields are observations; an explicit frozen account-specific zero-cost evidence file gates submission."}

    def zero_cost(self, target):
        binding = self.package["zero_cost_evidence"].get(target)
        require(isinstance(binding, dict), "PENDING_ZERO_COST_VERIFICATION")
        path = (self.package_path.parent / binding["path"]).resolve()
        require(path.is_relative_to(self.package_path.parent), "ZERO_COST_PATH")
        raw = read_bytes(path)
        require(digest(raw) == binding["sha256"], "ZERO_COST_EVIDENCE_CHANGED")
        ev = json.loads(raw)
        require(ev.get("schema_version") == "qf.cloud-zero-cost-evidence.v1" and ev.get("status") == "VERIFIED_ZERO_COST"
                and ev.get("campaign_id") == CAMPAIGN_ID and ev.get("target") == target
                and ev.get("credential_name") == "TIANYAN176_CONNECTION_KEY", "PENDING_ZERO_COST_VERIFICATION")
        require(type(ev.get("fee_per_shot")) in (int, float) and ev["fee_per_shot"] == 0 and
                type(ev.get("fee_per_circuit")) in (int, float) and ev["fee_per_circuit"] == 0,
                "PENDING_ZERO_COST_VERIFICATION")
        require(timestamp(ev["observed_at"]) <= utc() <= timestamp(ev["valid_until"]), "ZERO_COST_EVIDENCE_EXPIRED")
        require(type(ev.get("reserved_free_shots")) is int and ev["reserved_free_shots"] >= self.package["target_budgets"][target]["max_shots"], "FREE_SHOTS_RESERVATION")
        source = (path.parent / ev["provider_observation_path"]).resolve()
        require(source.is_relative_to(self.package_path.parent) and digest(read_bytes(source)) == ev["provider_observation_sha256"], "ZERO_COST_SOURCE_BINDING")
        return binding["sha256"]

    def submit(self, bid):
        self.authorize("SUBMIT")
        frozen = self.batch(bid)
        batch = frozen["batch"]
        fee_sha = self.zero_cost(batch["target"])
        with self.lock():
            ledger = self.load_ledger()
            require(ledger["batches"][bid]["state"] == "PREPARED" and not self.hazards(ledger), "PACKAGE_STICKY_STOP_OR_CONSUMED")
        self.login(batch["target"])
        row = self.discover(batch["target"])
        require(type(row.get("status")) is int and row["status"] == 0, "DEVICE_NOT_RUNNING")
        fee_binding = self.package["zero_cost_evidence"][batch["target"]]
        fee_evidence = read_json(self.package_path.parent / fee_binding["path"])
        if "provider_is_toll_observed" in fee_evidence:
            require(row.get("isToll") == fee_evidence["provider_is_toll_observed"], "PROVIDER_FEE_FLAG_CHANGED")
        snapshot = self.gate()
        with self.lock():
            self.authorize("SUBMIT")
            fee_sha = self.zero_cost(batch["target"])
            frozen = self.batch(bid)
            ledger = self.load_ledger()
            require(ledger["batches"][bid]["state"] == "PREPARED" and not self.hazards(ledger), "PACKAGE_STICKY_STOP_OR_CONSUMED")
            age = (utc() - timestamp(snapshot["observed_at"])).total_seconds()
            require(snapshot.get("passed") is True and 0 <= age <= 15 and
                    0 <= snapshot["cpu_busy_percent"] < 85 and snapshot["memory_available_bytes"] >= 768 * 1024 * 1024,
                    "RESOURCE_GATE_FAILED_OR_STALE")
            write_once(self.root / "submit" / (bid + ".intent.json"), {"batch_id": bid,
                "package_sha256": self.package_sha, "request_sha256": frozen["request_sha256"],
                "resource_snapshot": snapshot, "zero_cost_evidence_sha256": fee_sha,
                "claimed_at": utc().isoformat(), "resubmit_allowed": False})
            ledger["batches"][bid]["state"] = "SUBMIT_INTENT_DURABLE"
            self.save_ledger(ledger)
        if not 0 <= (utc() - timestamp(snapshot["observed_at"])).total_seconds() <= 15:
            with self.lock():
                ledger = self.load_ledger()
                ledger["batches"][bid]["state"] = "NOT_SENT_RESOURCE_EXPIRED"
                self.save_ledger(ledger)
            raise ContractError("NOT_SENT_RESOURCE_EXPIRED")
        try:
            status, raw = self.transport("POST", TianYanPlatform.SUBMIT_EXP_PATH,
                {"basicToken": self.token, "Authorization": "Bearer " + self.token, "Content-Type": "application/json"}, canonical(frozen["request"]))
            self.safe_response(raw)
            write_once(self.root / "submit" / (bid + ".raw.json"), raw)
            write_once(self.root / "submit" / (bid + ".response.json"), {"http_status": status,
                "response_sha256": digest(raw), "request_sha256": frozen["request_sha256"]})
            payload = json.loads(raw)
            require(status == 200 and isinstance(payload, dict) and payload.get("code") == 0, "SUBMIT_RESPONSE_UNCONFIRMED")
            ids = query_ids(payload, len(batch["circuits"]))
            return self.persist_ids(bid, ids)
        except Exception:
            with self.lock():
                ledger = self.load_ledger()
                if ledger["batches"][bid]["state"] != "QUERY_ID_PERSISTED":
                    ledger["batches"][bid]["state"] = "UNKNOWN_SUBMIT_OUTCOME"
                    self.save_ledger(ledger)
            raise ContractError("UNKNOWN_SUBMIT_OUTCOME") from None

    def persist_ids(self, bid, ids):
        with self.lock():
            ledger = self.load_ledger()
            row = ledger["batches"][bid]
            intent = read_json(self.root / "submit" / (bid + ".intent.json"))
            require(intent["package_sha256"] == self.package_sha and
                    intent["request_sha256"] == row["request_sha256"], "SUBMIT_INTENT_BINDING")
            if row["query_ids"]:
                require(row["query_ids"] == ids, "PERSISTED_IDS_CHANGED")
                return {"state": row["state"], "batch_id": bid, "query_ids": ids}
            require(not set(ids).intersection(ledger["query_ids"]), "CROSS_BATCH_DUPLICATE_QUERY_ID")
            receipt = {"state": "QUERY_ID_PERSISTED", "batch_id": bid, "target": row["target"],
                "query_ids": ids, "request_sha256": row["request_sha256"], "package_sha256": self.package_sha,
                "resubmit_allowed": False}
            path = self.root / "submit" / (bid + ".receipt.json")
            if path.exists():
                require(read_json(path) == receipt, "RECEIPT_CHANGED")
            else:
                write_once(path, receipt)
            row.update(state="QUERY_ID_PERSISTED", query_ids=ids)
            ledger["query_ids"].update({qid: {"batch_id": bid, "ordinal": i} for i, qid in enumerate(ids)})
            self.save_ledger(ledger)
            return receipt

    def reconcile(self, bid):
        self.authorize("QUERY")
        frozen = self.batch(bid)
        receipt = read_json(self.root / "submit" / (bid + ".response.json"))
        raw = read_bytes(self.root / "submit" / (bid + ".raw.json"))
        require(receipt["response_sha256"] == digest(raw) and receipt["request_sha256"] == frozen["request_sha256"], "RECONCILE_BINDING")
        payload = json.loads(raw)
        require(receipt["http_status"] == 200 and payload.get("code") == 0, "RECONCILE_UNKNOWN")
        return self.persist_ids(bid, query_ids(payload, len(frozen["batch"]["circuits"])))

    def query(self, bid):
        self.authorize("QUERY")
        frozen = self.batch(bid)
        with self.lock():
            row = self.load_ledger()["batches"][bid]
            require(row["state"] in {"QUERY_ID_PERSISTED", "PENDING", "COMPLETED"} and row["query_ids"], "QUERY_REQUIRES_PERSISTED_IDS")
            ids = list(row["query_ids"])
            if row["state"] == "COMPLETED":
                require(set(row.get("result_sha256", {})) == set(ids) and all(
                    digest(read_bytes(self.root / "results" / (qid + ".json"))) == row["result_sha256"][qid]
                    for qid in ids), "COMPLETED_RESULT_CHANGED")
                return {"state": "COMPLETED", "batch_id": bid, "query_ids": ids}
        self.login(row["target"])
        payload = self.read_request("QUERY", "POST", TianYanPlatform.QUERY_EXP_PATH, {"query_ids": ids})
        try:
            results = validate_results(payload, ids, frozen["batch"]["circuits"], frozen["batch"]["shots"])
            with self.lock():
                ledger = self.load_ledger()
                for qid, result in results.items():
                    path = self.root / "results" / (qid + ".json")
                    result.update(target=row["target"], request_sha256=frozen["request_sha256"],
                                  scientific_status="REAL_CLOUD_SIMULATOR_RESULT")
                    if path.exists():
                        require(read_json(path) == result, "RESULT_CHANGED")
                    else:
                        write_once(path, result)
                    ledger["batches"][bid].setdefault("result_sha256", {})[qid] = digest(canonical(result))
                saved = ledger["batches"][bid].get("result_sha256", {})
                complete = all(qid in saved and digest(read_bytes(self.root / "results" / (qid + ".json"))) == saved[qid] for qid in ids)
                ledger["batches"][bid]["state"] = "COMPLETED" if complete else "PENDING"
                self.save_ledger(ledger)
            return {"state": "COMPLETED" if complete else "PENDING", "batch_id": bid, "query_ids": ids}
        except Exception:
            with self.lock():
                ledger = self.load_ledger()
                ledger["batches"][bid]["state"] = "RESULT_INVALID"
                self.save_ledger(ledger)
            raise ContractError("RESULT_INVALID") from None

    def inventory(self):
        with self.lock():
            ledger = self.load_ledger()
            return {**ledger, "sticky_batches": self.hazards(ledger), "prepared_and_attempted_shots":
                    sum(r["shots"] for r in ledger["batches"].values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("describe", "prepare", "observe", "submit", "query", "reconcile", "inventory"))
    parser.add_argument("--campaign")
    parser.add_argument("--package")
    parser.add_argument("--batch-file")
    parser.add_argument("--batch-id")
    parser.add_argument("--target", choices=SIMULATORS + HARDWARE, default="tianyan_sw")
    parser.add_argument("--mode", choices=("login", "devices", "quota", "config"), default="devices")
    args = parser.parse_args()
    try:
        if args.command == "describe":
            result = sdk_identity()
        else:
            require(args.campaign and args.package, "CAMPAIGN_AND_PACKAGE_REQUIRED")
            app = CloudPackage(args.campaign, args.package)
            if args.command == "prepare":
                require(args.batch_file, "BATCH_FILE_REQUIRED")
                result = app.prepare(read_json(args.batch_file))
            elif args.command == "observe":
                result = app.observe(args.mode, args.target)
            elif args.command == "inventory":
                result = app.inventory()
            else:
                require(args.batch_id, "BATCH_ID_REQUIRED")
                result = getattr(app, args.command)(args.batch_id)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as error:
        print(json.dumps({"state": "STOPPED", "code": error.code if isinstance(error, ContractError) else type(error).__name__,
                          "automatic_retry": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

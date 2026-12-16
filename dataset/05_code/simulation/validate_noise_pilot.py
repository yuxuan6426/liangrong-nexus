"""Independently validate saved noise-pilot records, without importing the engine.

This replays numerical multinomial sampling only; it never submits or reruns a
quantum experiment.  The output is created exclusively after every check passes.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import re
import sys

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
TOL = 1e-10
PROFILES = ["ideal", "bit_flip", "phase_flip", "bit_phase_flip", "pauli",
            "depolarizing", "amplitude_damping", "phase_damping", "readout",
            "depolarizing_two_qubit", "gate_plus_readout"]
EXACT_KEYS = "schemaVersion configId circuitId profile strength rules qcisSha256 inputManifestSha256 bitOrderMSBFirst labels probabilities metrics checks"
SAMPLE_KEYS = "schemaVersion sampleId configId parentExactRowSha256 shots baseSeed rngSeed rng counts tvdToExactNoisy tvdToIdeal meanAbsoluteZSamplingError"
METRIC_KEYS = "tvdToIdeal classicalFidelityToIdeal quantumFidelityToIdealBeforeReadout purityBeforeReadout meanZ meanAbsoluteZBias"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def finite_tree(value, where):
    if isinstance(value, float):
        require(math.isfinite(value), f"nonfinite numeric value in {where}")
    elif isinstance(value, list):
        for entry in value:
            finite_tree(entry, where)
    elif isinstance(value, dict):
        for entry in value.values():
            finite_tree(entry, where)


def decode(raw, where):
    value = json.loads(raw, object_pairs_hook=unique_object)
    finite_tree(value, where)
    return value


def fields(value, names, where, optional=""):
    require(isinstance(value, dict), f"{where} must be an object")
    mandatory = set(names.split())
    require(mandatory <= value.keys() <= mandatory | set(optional.split()),
            f"unexpected or missing fields in {where}: {sorted(value)}")


def integer(value, where, minimum=0):
    require(type(value) is int and value >= minimum, f"invalid integer {where}")
    return value


def number(value, where, low=None, high=None):
    require(type(value) in (int, float) and math.isfinite(value), f"invalid number {where}")
    require(low is None or value >= low, f"{where} below lower bound")
    require(high is None or value <= high, f"{where} above upper bound")
    return value


def vector(value, length, where):
    require(isinstance(value, list) and len(value) == length, f"{where} vector length")
    for item in value:
        number(item, where)
    return np.asarray(value, dtype=float)


def close(actual, expected, where, tolerance=TOL):
    actual = number(actual, where)
    require(abs(actual - expected) <= tolerance, f"{where}: {actual} != {expected}")


def bounded_file(base, relative):
    require(isinstance(relative, str) and relative and not Path(relative).is_absolute(),
            "file references must be relative")
    parts = Path(relative).parts
    require(not any(p in {"..", ".env", ".runtime"} for p in parts), "forbidden file reference")
    path = (base / relative).resolve()
    require(path.is_relative_to(base.resolve()) and path.is_file(), f"invalid file reference: {relative}")
    require(not any(p in {".env", ".runtime"} for p in path.relative_to(base.resolve()).parts), "forbidden resolved file reference")
    return path


def check_hash(base, relative, expected):
    require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected), "invalid SHA256")
    raw = bounded_file(base, relative).read_bytes()
    require(digest(raw) == expected, f"SHA256 mismatch: {relative}")
    return raw


def expected_rules(profile, p):
    def rule(channel, *, gates=None, params=None, position="after_gate"):
        return dict(channel=channel, p=p, qubits=None, gates=gates, position=position, params=params)
    if profile == "ideal":
        return []
    if profile == "pauli":
        return [rule("pauli", params=dict(px=p / 2, py=p / 3, pz=p / 6))]
    if profile == "depolarizing_two_qubit":
        return [rule("depolarizing", gates=["CX", "CZ", "SWAP"])]
    if profile == "gate_plus_readout":
        return [rule("depolarizing"), rule("readout", position="readout")]
    return [rule(profile, position="readout" if profile == "readout" else "after_gate")]


def inspect_qcis(raw, circuit):
    first_seen, measured, gates = [], [], []
    for raw_line in raw.decode("utf-8").splitlines():
        tokens = raw_line.split("#", 1)[0].split()
        if not tokens:
            continue
        name = tokens[0]
        require(name in {"I", "H", "X", "Y", "Z", "S", "S+", "T", "T+", "RX", "RY", "RZ", "CX", "CZ", "SWAP", "M"}, "unsupported saved QCIS")
        arity = 2 if name in {"CX", "CZ", "SWAP"} else 1
        rotation = name in {"RX", "RY", "RZ"}
        require(len(tokens) == 1 + arity + rotation, "QCIS arity")
        require(all(re.fullmatch(r"Q[0-9]+", q) for q in tokens[1:1 + arity]), "QCIS target")
        targets = [int(q[1:]) for q in tokens[1:1 + arity]]
        require(len(set(targets)) == len(targets), "QCIS repeated target")
        if rotation:
            require(math.isfinite(float(tokens[-1])), "QCIS angle")
        for q in targets:
            if q not in first_seen:
                first_seen.append(q)
        if name == "M":
            require(targets[0] not in measured, "QCIS duplicate measurement")
            measured.extend(targets)
        else:
            require(not measured, "QCIS operation after measurement")
            gates.append((name, targets))
    require(1 <= len(first_seen) <= 6 and measured, "pilot width or measurement")
    require(first_seen == circuit["qubitsInternalLSBFirst"] and measured == circuit["measuredQubitsLSBFirst"], "QCIS bit mapping drift")
    require(circuit["bitOrderMSBFirst"] == measured[::-1], "output label order drift")
    require(circuit["qubits"] == len(first_seen) and circuit["gateCount"] == len(gates)
            and circuit["twoQubitGateCount"] == sum(len(q) == 2 for _, q in gates), "QCIS dimensions drift")


def rows(path):
    with path.open("rb") as stream:
        for line_no, raw in enumerate(stream, 1):
            require(raw.endswith(b"\n") and raw.strip(), f"incomplete/empty row {path.name}:{line_no}")
            yield decode(raw, f"{path.name}:{line_no}"), digest(raw)


def validate(run):
    identity_path = bounded_file(run, "run_identity.json")
    identity = decode(identity_path.read_bytes(), "identity")
    require(identity["runId"] == run.name and identity["providerCalls"] == 0
            and identity["queryIds"] == [] and identity["executionMode"] == "LOCAL_EXPLICIT_NOISE_SIMULATION", "run identity boundary")
    frozen_path = bounded_file(run, "inputs/manifest.json")
    frozen_hash = digest(frozen_path.read_bytes())
    frozen = decode(frozen_path.read_bytes(), "manifest")
    fields(frozen, "schemaVersion circuits strengths shots seeds profiles insertion measurement statisticalUnit selectionPolicy stopRules implementationHashes sourceInputHashes runtime", "manifest", "preflightChange preflightParentSha256")
    require(frozen["schemaVersion"] == "qf.noise-pilot-freeze.v1", "manifest schema")
    require(frozen["profiles"] == PROFILES and frozen["strengths"] == [0.001, 0.005, 0.01, 0.02, 0.05, 0.1]
            and frozen["shots"] == [256, 1024, 5000] and frozen["seeds"] == list(range(2026090501, 2026090506)), "frozen pilot grid contract")
    for value in frozen["strengths"]:
        number(value, "frozen strength", 0, 1)
    for value in frozen["shots"] + frozen["seeds"]:
        integer(value, "frozen integer", 1)
    require(frozen["runtime"]["numpy"] == np.__version__
            and frozen["runtime"]["cqlib"] == importlib.metadata.version("cqlib")
            and frozen["runtime"]["python"] == sys.version.split()[0], "validation runtime mismatch")
    hash_checks = 0
    for mapping in [frozen["implementationHashes"], frozen["sourceInputHashes"], identity["inputHashes"], identity["parentArtifacts"]]:
        require(isinstance(mapping, dict) and mapping, "empty input hash map")
        for path, expected in mapping.items():
            check_hash(ROOT, path, expected)
            hash_checks += 1
    if "preflightParentSha256" in frozen:
        check_hash(run, "inputs/manifest.preflight_v1.json", frozen["preflightParentSha256"])
        hash_checks += 1

    resolutions, resolved_used, resolution_hashes = {}, set(), {}
    resolution_path = run / "inputs/parent_resolution.json"
    if resolution_path.exists():
        resolution = decode(bounded_file(run, "inputs/parent_resolution.json").read_bytes(), "parent resolution")
        fields(resolution, "schemaVersion records", "parent resolution")
        require(resolution["schemaVersion"] == "qf.noise-parent-resolution.v1"
                and isinstance(resolution["records"], list), "parent resolution schema")
        preflight = decode(check_hash(run, "inputs/manifest.preflight_v1.json", frozen["preflightParentSha256"]), "preflight")
        resolution_hashes["inputs/parent_resolution.json"] = digest(resolution_path.read_bytes())
        for record in resolution["records"]:
            fields(record, "parentPath parentSha256 resolvedPath resolution", "parent resolution record")
            key = (record["parentPath"], record["parentSha256"])
            require(key not in resolutions and isinstance(record["resolution"], str) and record["resolution"], "parent resolution unique/explained")
            require(preflight["implementationHashes"].get(record["parentPath"]) == record["parentSha256"], "parent resolution not bound by preflight")
            require(record["resolvedPath"].startswith("inputs/"), "parent snapshot location")
            resolutions[key] = check_hash(run, record["resolvedPath"], record["parentSha256"])
            resolution_hashes[record["resolvedPath"]] = record["parentSha256"]
            hash_checks += 1

    source_logical = decode(bounded_file(ROOT, "99_archive/runs/r0013/inputs/logical_circuit_manifest.json").read_bytes(), "source logical manifest")
    source_catalog = decode(bounded_file(ROOT, "99_archive/runs/r0013/inputs/production_candidate_bundle.json").read_bytes(), "source catalog")["candidateCatalog"]
    logical_by_id = {c["candidateId"]: c for c in source_logical}
    catalog_by_id = {c["candidateId"]: c for c in source_catalog}
    require(len(logical_by_id) == len(source_logical) == 30 and len(catalog_by_id) == len(source_catalog) == 30, "source circuit census")
    circuits, costs, qubo_errors = {}, {}, []
    for c in frozen["circuits"]:
        extra = {"QAS30_FROZEN_CANDIDATE": "candidateSpec readoutContract",
                 "QAOA_FROZEN_HISTORICAL_INSTANCE": "objectiveByOutputIndex objectiveScope variant",
                 "ANALYTIC_CONTROL": ""}.get(c.get("family"))
        require(extra is not None, "unknown circuit family")
        fields(c, "circuitId family qcisPath qcisSha256 parentPath parentSha256 qubitsInternalLSBFirst measuredQubitsLSBFirst bitOrderMSBFirst qubits gateCount twoQubitGateCount " + extra, "circuit")
        cid = c["circuitId"]
        require(isinstance(cid, str) and re.fullmatch(r"[A-Za-z0-9_]+", cid) and cid not in circuits, "circuit ID duplicate/invalid")
        for name in ["qubits", "gateCount", "twoQubitGateCount"]:
            integer(c[name], name)
        for name in ["qubitsInternalLSBFirst", "measuredQubitsLSBFirst", "bitOrderMSBFirst"]:
            require(isinstance(c[name], list), "circuit bit mapping must be an array")
            for value in c[name]:
                integer(value, name)
        inspect_qcis(check_hash(run, c["qcisPath"], c["qcisSha256"]), c)
        parent_key = (c["parentPath"], c["parentSha256"])
        if parent_key in resolutions:
            require(c["family"] == "ANALYTIC_CONTROL", "parent resolution only supports frozen analytic-control source")
            parent = resolutions[parent_key]
            resolved_used.add(parent_key)
        else:
            parent = check_hash(ROOT, c["parentPath"], c["parentSha256"])
        hash_checks += 2
        circuits[cid] = c
        if c["family"] == "QAS30_FROZEN_CANDIDATE":
            require(cid in logical_by_id and cid in catalog_by_id, "unknown QAS source candidate")
            require(c["readoutContract"] == logical_by_id[cid]["readoutContract"]
                    and c["candidateSpec"] == catalog_by_id[cid]
                    and c["qcisSha256"] == logical_by_id[cid]["qcisSha256"], "QAS source binding/parameters drift")
        if c["family"] == "QAOA_FROZEN_HISTORICAL_INSTANCE":
            require(c["measuredQubitsLSBFirst"] == list(range(6)), "QAOA cost index bit mapping")
            public = decode(parent, "QAOA parent")
            variants = [v for v in public["variants"] if v["variant"] == c["variant"]]
            require(len(variants) == 1, "QAOA variant selection")
            poly = variants[0]["qubo"]["quboPolynomial"]
            expected = []
            for index in range(64):
                x = [int(bool(index & (1 << q))) for q in range(6)]
                expected.append(poly["offset"] + sum(poly["linear"][i] * x[i] for i in range(6))
                                + sum(poly["quadraticUpperTriangular"][i][j] * x[i] * x[j]
                                      for i in range(6) for j in range(i + 1, 6)))
            stored = vector(c["objectiveByOutputIndex"], 64, "QAOA costs")
            error = float(np.max(np.abs(stored - expected)))
            require(error < TOL, "QAOA cost polynomial mismatch")
            qubo_errors.append(error)
            costs[cid] = np.asarray(expected)
    require(Counter(c["family"] for c in circuits.values()) == {
        "QAS30_FROZEN_CANDIDATE": 30, "QAOA_FROZEN_HISTORICAL_INSTANCE": 3, "ANALYTIC_CONTROL": 5}, "pilot circuit census")
    require(resolved_used == set(resolutions), "unused parent resolution record")

    expected_configs = {}
    for cid in circuits:
        for profile in frozen["profiles"]:
            for p in ([0.0] if profile == "ideal" else frozen["strengths"]):
                key = f"{cid}__{profile}__{p:.3f}"
                require(key not in expected_configs, "grid ID collision")
                expected_configs[key] = (cid, profile, p)
    results = run / "results"
    summary_path = bounded_file(results, "summary.json")
    summary = decode(summary_path.read_bytes(), "summary")
    fields(summary, "schemaVersion completedAt circuits exactConfigurations sampleRecords numericalShots maxCqlibIdealError wallSeconds peakRssKiB providerCalls scientificStatus scope resultHashes", "summary")
    require(summary["schemaVersion"] == "qf.local-noise-summary.v1" and summary["providerCalls"] == 0
            and summary["scientificStatus"] == "LOCAL_VERIFIED", "summary schema/status")
    require(set(summary["resultHashes"]) == {"probabilities.jsonl", "samples.jsonl", "oracle_checks.json"}, "summary result hash coverage")
    for path, expected in summary["resultHashes"].items():
        check_hash(results, path, expected)
        hash_checks += 1
    number(summary["wallSeconds"], "wallSeconds", 0)
    integer(summary["peakRssKiB"], "peakRssKiB", 1)

    exact, exact_hashes, distributions, z_tables = {}, {}, {}, {}
    for row, row_hash in rows(results / "probabilities.jsonl"):
        fields(row, EXACT_KEYS, "exact row")
        key = row["configId"]
        require(row["schemaVersion"] == "qf.local-noise-exact.v1" and key in expected_configs and key not in exact, "exact schema/ID/grid")
        cid, profile, strength = expected_configs[key]
        c = circuits[cid]
        number(row["strength"], "exact strength", 0, 1)
        require((row["circuitId"], row["profile"], row["strength"]) == (cid, profile, strength), "exact configuration metadata")
        require(row["rules"] == expected_rules(profile, strength), "saved noise rule drift")
        require(row["qcisSha256"] == c["qcisSha256"] and row["inputManifestSha256"] == frozen_hash
                and row["bitOrderMSBFirst"] == c["bitOrderMSBFirst"], "exact input binding")
        width = len(c["measuredQubitsLSBFirst"])
        labels = [format(i, f"0{width}b") for i in range(2 ** width)]
        require(row["labels"] == labels, "exact label ordering")
        p = vector(row["probabilities"], len(labels), "exact probability")
        require(np.all((p >= 0) & (p <= 1)), "exact probability bounds")
        close(float(p.sum()), 1, "exact probability sum")
        fields(row["checks"], "traceError hermitianError minimumEigenvalue probabilitySum", "exact checks")
        number(row["checks"]["traceError"], "traceError", 0, 1e-9)
        number(row["checks"]["hermitianError"], "hermitianError", 0, 1e-9)
        number(row["checks"]["minimumEigenvalue"], "minimumEigenvalue", -1e-9, 1)
        close(row["checks"]["probabilitySum"], float(p.sum()), "saved probability sum")
        extra = "frozenReadoutMeanAbsoluteDrift" if c["family"] == "QAS30_FROZEN_CANDIDATE" else ""
        if c["family"] == "QAOA_FROZEN_HISTORICAL_INSTANCE":
            extra = "sixChooseThreeFeasibleProbability ownQuboExpectedCost"
        fields(row["metrics"], METRIC_KEYS + " " + extra, "exact metrics")
        number(row["metrics"]["quantumFidelityToIdealBeforeReadout"], "quantum fidelity", -1e-9, 1 + 1e-9)
        number(row["metrics"]["purityBeforeReadout"], "purity", 1 / 2 ** c["qubits"] - 1e-9, 1 + 1e-9)
        exact[key], exact_hashes[key], distributions[key] = row, row_hash, p
        # Independently derive Z signs from the displayed labels, rather than shifts.
        z_tables[cid] = np.asarray([[1 if bit == "0" else -1 for bit in label[::-1]] for label in labels])
    require(set(exact) == set(expected_configs), "incomplete exact configuration grid")

    for key, row in exact.items():
        cid = row["circuitId"]
        c, metrics, p = circuits[cid], row["metrics"], distributions[key]
        ideal_key = f"{cid}__ideal__0.000"
        ideal, z = distributions[ideal_key], z_tables[cid]
        mean, ideal_mean = p @ z, ideal @ z
        close(metrics["tvdToIdeal"], float(sum(abs(a - b) for a, b in zip(p, ideal)) / 2), "exact TVD")
        close(metrics["classicalFidelityToIdeal"], float(sum(math.sqrt(a * b) for a, b in zip(p, ideal)) ** 2), "classical fidelity")
        require(np.max(np.abs(vector(metrics["meanZ"], z.shape[1], "meanZ") - mean)) < TOL, "meanZ mismatch")
        close(metrics["meanAbsoluteZBias"], float(np.mean(np.abs(mean - ideal_mean))), "mean Z bias")
        if c["family"] == "QAS30_FROZEN_CANDIDATE":
            params = c["readoutContract"]["frozenParentParameters"]
            expected_drift = sum(abs(max(0, params["scale"] * a + params["bias"])
                                     - max(0, params["scale"] * b + params["bias"]))
                                 for a, b in zip(mean, ideal_mean)) / len(mean)
            close(metrics["frozenReadoutMeanAbsoluteDrift"], expected_drift, "frozen readout drift")
        if cid in costs:
            close(metrics["sixChooseThreeFeasibleProbability"], float(sum(prob for label, prob in zip(row["labels"], p) if label.count("1") == 3)), "QAOA feasibility")
            close(metrics["ownQuboExpectedCost"], float(p @ costs[cid]), "QAOA expected cost")
        if row["profile"] == "readout":
            strength = row["strength"]
            expected_readout = np.zeros_like(p)
            for true_index, true_probability in enumerate(ideal):
                for observed_index in range(len(p)):
                    distance = (true_index ^ observed_index).bit_count()
                    expected_readout[observed_index] += true_probability * strength ** distance * (1 - strength) ** (z.shape[1] - distance)
            require(np.max(np.abs(expected_readout - p)) < TOL, "independent readout convolution mismatch")
            for name in ["purityBeforeReadout", "quantumFidelityToIdealBeforeReadout"]:
                close(metrics[name], exact[ideal_key]["metrics"][name], "readout quantum-state invariant")

    expected_samples = {f"{key}__shots{shots}__seed{seed}": (key, shots, seed)
                        for key in expected_configs for shots in frozen["shots"] for seed in frozen["seeds"]}
    seen, total_shots = set(), 0
    for row, _ in rows(results / "samples.jsonl"):
        fields(row, SAMPLE_KEYS, "sample row")
        sid = row["sampleId"]
        require(row["schemaVersion"] == "qf.local-noise-sample.v1" and sid in expected_samples and sid not in seen, "sample schema/ID/grid")
        key, shots, seed = expected_samples[sid]
        require((row["configId"], row["shots"], row["baseSeed"]) == (key, shots, seed), "sample configuration metadata")
        integer(row["shots"], "shots", 1)
        integer(row["baseSeed"], "baseSeed")
        require(row["parentExactRowSha256"] == exact_hashes[key], "parent exact row SHA mismatch")
        derived_seed = int(digest(f"{key}/{shots}/{seed}".encode())[:16], 16)
        integer(row["rngSeed"], "rngSeed")
        require(row["rngSeed"] == derived_seed and row["rng"] == "numpy.PCG64.multinomial", "RNG seed/algorithm")
        labels = exact[key]["labels"]
        require(isinstance(row["counts"], dict) and set(row["counts"]) == set(labels), "sample count label coverage")
        counts = [integer(row["counts"][label], "count") for label in labels]
        require(sum(counts) == shots, "shots conservation")
        p = distributions[key]
        replay = np.random.Generator(np.random.PCG64(derived_seed)).multinomial(shots, p)
        require(np.array_equal(counts, replay), "full numerical seed replay mismatch")
        empirical = np.asarray(counts) / shots
        cid = exact[key]["circuitId"]
        ideal = distributions[f"{cid}__ideal__0.000"]
        close(row["tvdToExactNoisy"], float(np.abs(empirical - p).sum() / 2), "sample noisy TVD")
        close(row["tvdToIdeal"], float(np.abs(empirical - ideal).sum() / 2), "sample ideal TVD")
        close(row["meanAbsoluteZSamplingError"], float(np.abs((empirical - p) @ z_tables[cid]).mean()), "sample Z error")
        seen.add(sid)
        total_shots += shots
    require(seen == set(expected_samples), "incomplete sample grid")

    oracles = decode(bounded_file(results, "oracle_checks.json").read_bytes(), "oracle checks")
    require(isinstance(oracles, list) and len(oracles) == len(circuits), "oracle row count")
    oracle_ids, oracle_max = set(), 0
    for row in oracles:
        fields(row, "circuitId cqlibMaxAbsError qcisRoundtripLoadable oracleNormalization", "oracle row")
        require(row["circuitId"] in circuits and row["circuitId"] not in oracle_ids
                and row["qcisRoundtripLoadable"] is True, "oracle ID/roundtrip")
        oracle_ids.add(row["circuitId"])
        oracle_max = max(oracle_max, number(row["cqlibMaxAbsError"], "oracle error", 0, 1e-9))
    for field, expected in {"circuits": len(circuits), "exactConfigurations": len(exact), "sampleRecords": len(seen), "numericalShots": total_shots}.items():
        require(integer(summary[field], field) == expected, f"summary {field} mismatch")
    close(summary["maxCqlibIdealError"], oracle_max, "summary oracle max")
    require(len(exact) == 2318 and len(seen) == 34770 and total_shots == 72785200, "full-grid census")
    return {"schemaVersion": "qf.local-noise-independent-validation.v1", "status": "PASS",
            "validatedAt": datetime.now(timezone.utc).isoformat(), "runId": run.name,
            "validatorSha256": digest(Path(__file__).read_bytes()), "inputManifestSha256": frozen_hash,
            "summarySha256": digest(summary_path.read_bytes()), "resultHashes": summary["resultHashes"],
            "parentResolutionHashes": resolution_hashes,
            "runtime": {"python": sys.version.split()[0], "numpy": np.__version__},
            "counts": {"circuits": len(circuits), "exactConfigurations": len(exact), "sampleRecords": len(seen),
                       "seedReplays": len(seen), "parentRowHashes": len(seen), "numericalShots": total_shots,
                       "fileHashChecks": hash_checks, "independentQuboCosts": 64 * len(costs)},
            "maxIndependentQuboCostError": max(qubo_errors), "maxRecordedCqlibIdealError": oracle_max,
            "checks": ["strict JSON schemas and finite values", "unique IDs and complete frozen grid",
                       "input, implementation, output and parent row SHA256", "probability, label and count conservation",
                       "every PCG64 seed and multinomial count vector replayed", "exact and sampled TVD, Z and readout drift recomputed",
                       "192 QUBO costs and all saved expected costs/feasibilities recomputed", "readout convolution independently recomputed",
                       "oracle coverage and summary census match"],
            "limitations": ["Saved output does not contain density matrices; positivity, purity and quantum fidelity checks are recorded bounds plus independent unit-test evidence, not a fresh density-matrix rerun.",
                            "Recorded cqlib oracle errors are integrity-checked; this validator does not rerun cqlib.",
                            "Numerical seed replay is reproducibility evidence, not a new physical or market replicate."],
            "providerCalls": 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    run = (ROOT / args.run).resolve()
    require(run.is_relative_to(ROOT / "04_experiments/runs") and run != ROOT / "04_experiments/runs", "active run path required")
    output = run / "results/independent_validation.json"
    require(not output.exists(), "independent validation already exists; refusing overwrite")
    report = validate(run)
    with output.open("xb") as stream:
        stream.write((json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n").encode())
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()

"""Freeze and run a local noise pilot over existing, hash-bound project circuits."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import resource
import sys
import time

import numpy as np
from cqlib import Circuit
from cqlib.simulator import StatevectorSimulator

from local_noise import NoiseRule, parse_qcis, sample_counts, simulate

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "99_archive/runs/r0013/inputs/logical_circuit_manifest.json"
CATALOG = "99_archive/runs/r0013/inputs/production_candidate_bundle.json"
PUBLIC_RESULT = "99_archive/evidence/00_shared_source_copies/local_algorithm_matrix/run_local_algorithm_matrix_20260831_001500/e01_local_science_rerun.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def write_new(path, value):
    with path.open("xb") as f:
        f.write(encoded(value))


def prepare(run):
    from qf_quantum_worker.v53_qaoa import compile_public_result
    inputs = run / "inputs"
    inputs.mkdir(exist_ok=False)
    (inputs / "qcis").mkdir()
    circuits = []
    manifest = json.loads((ROOT / MANIFEST).read_text())
    catalog = {c["candidateId"]: c for c in json.loads((ROOT / CATALOG).read_text())["candidateCatalog"]}

    def add(cid, qcis, family, parent_path, parent_sha, extra=None):
        spec = parse_qcis(qcis)
        path = inputs / "qcis" / (cid + ".qcis")
        with path.open("xb") as f:
            f.write(qcis.encode())
        circuits.append({"circuitId": cid, "family": family, "qcisPath": path.relative_to(run).as_posix(),
                         "qcisSha256": sha(path.read_bytes()), "parentPath": parent_path, "parentSha256": parent_sha,
                         "qubitsInternalLSBFirst": spec.qubits, "measuredQubitsLSBFirst": spec.measured_qubits,
                         "bitOrderMSBFirst": list(reversed(spec.measured_qubits)),
                         "qubits": len(spec.qubits), "gateCount": len(spec.operations),
                         "twoQubitGateCount": sum(len(g.qubits) == 2 for g in spec.operations), **(extra or {})})

    for c in manifest:
        parent = f"99_archive/runs/r0013/inputs/qcis/{c['candidateId']}.qcis"
        original = (ROOT / parent).read_bytes()
        if sha(original) != c["qcisSha256"] or original.decode() != c["qcis"]:
            raise ValueError("frozen circuit hash mismatch")
        add(c["candidateId"], original.decode(), "QAS30_FROZEN_CANDIDATE", parent, sha(original),
            {"candidateSpec": catalog[c["candidateId"]], "readoutContract": c["readoutContract"]})

    public = json.loads((ROOT / PUBLIC_RESULT).read_text())
    compiled = compile_public_result(public)
    write_new(inputs / "qaoa_compile.json", compiled)
    for c in compiled["variants"]:
        variant = next(v for v in public["variants"] if v["variant"] == c["variant"])
        polynomial = variant["qubo"]["quboPolynomial"]
        linear = np.asarray(polynomial["linear"])
        quadratic = np.asarray(polynomial["quadraticUpperTriangular"])
        vectors = np.array([[(state >> q) & 1 for q in range(6)] for state in range(64)])
        costs = polynomial["offset"] + vectors @ linear + np.einsum("bi,ij,bj->b", vectors, quadratic, vectors)
        add("QAOA_" + c["variant"], c["qcis"], "QAOA_FROZEN_HISTORICAL_INSTANCE", PUBLIC_RESULT,
            sha((ROOT / PUBLIC_RESULT).read_bytes()), {"objectiveByOutputIndex": costs.tolist(),
            "objectiveScope": "Own frozen variant QUBO; no cross-variant financial objective comparison",
            "variant": c["variant"]})
    controls = {
        "CAL_ZERO": "I Q1\nM Q1",
        "CAL_ONE": "X Q1\nI Q1\nM Q1",
        "CAL_PHASE": "H Q1\nI Q1\nH Q1\nM Q1",
        "CAL_BELL": "H Q1\nCX Q1 Q2\nM Q1\nM Q2",
        "CAL_GHZ6": "\n".join(["H Q0", *[f"CX Q{q} Q{q+1}" for q in range(5)], *[f"M Q{q}" for q in range(6)]])}
    for cid, qcis in controls.items():
        add(cid, qcis, "ANALYTIC_CONTROL", "05_code/simulation/run_noise_pilot.py", sha(Path(__file__).read_bytes()))
    freeze = {"schemaVersion": "qf.noise-pilot-freeze.v1", "circuits": circuits,
              "strengths": [0.001, 0.005, 0.01, 0.02, 0.05, 0.1], "shots": [256, 1024, 5000],
              "seeds": [2026090501, 2026090502, 2026090503, 2026090504, 2026090505],
              "profiles": ["ideal", "bit_flip", "phase_flip", "bit_phase_flip", "pauli", "depolarizing",
                           "amplitude_damping", "phase_damping", "readout", "depolarizing_two_qubit", "gate_plus_readout"],
              "insertion": "After each matching gate, independently on each participating selected qubit; rules in listed order",
              "measurement": "Only terminal measurements; readout after quantum evolution; rows=true, columns=observed",
              "statisticalUnit": "Fixed circuit x explicit channel configuration. Shot seeds are numerical resampling, not new dates or devices.",
              "selectionPolicy": "Full predetermined grid; no test-label selection or retuning",
              "stopRules": {"traceTolerance": 1e-9, "hermitianTolerance": 1e-9, "negativeEigenvalueTolerance": 1e-9,
                            "idealCqlibMaxAbsTolerance": 1e-9, "shotsConservation": "exact", "resume": "new run required after failure"},
              "implementationHashes": {p: sha((ROOT / p).read_bytes()) for p in
                                       ["05_code/simulation/local_noise.py", "05_code/simulation/run_noise_pilot.py",
                                        "05_code/source/workers/quantum/src/qf_quantum_worker/v53_qaoa.py"]},
              "sourceInputHashes": {p: sha((ROOT / p).read_bytes()) for p in [MANIFEST, CATALOG, PUBLIC_RESULT]},
              "runtime": {"python": sys.version.split()[0], "numpy": np.__version__, "cqlib": importlib.metadata.version("cqlib"),
                          "ompThreads": 1, "blasThreads": 1, "localWorkers": 1, "maxPilotQubits": 6}}
    write_new(inputs / "manifest.json", freeze)
    print(json.dumps({"preparedCircuits": len(circuits), "manifestSha256": sha((inputs / "manifest.json").read_bytes())}), flush=True)


def profile_rules(profile, p):
    if profile == "ideal":
        return ()
    if profile == "pauli":
        return (NoiseRule("pauli", p, params={"px": p / 2, "py": p / 3, "pz": p / 6}),)
    if profile == "depolarizing_two_qubit":
        return (NoiseRule("depolarizing", p, gates=("CX", "CZ", "SWAP")),)
    if profile == "gate_plus_readout":
        return (NoiseRule("depolarizing", p), NoiseRule("readout", p, position="readout"))
    return (NoiseRule(profile, p, position="readout" if profile == "readout" else "after_gate"),)


def oracle(spec, qcis):
    circuit = Circuit.load(sdk_qcis(qcis))
    ideal = StatevectorSimulator(circuit, omp_threads=1).probs()
    # cqlib dictionary keys reverse first-seen internal qubits, not physical Q labels.
    output = np.zeros(2 ** len(spec.measured_qubits))
    for label, value in ideal.items():
        index = int(label, 2)
        measured = sum(((index >> spec.qubits.index(q)) & 1) << i for i, q in enumerate(spec.measured_qubits))
        output[measured] += value
    return output


def sdk_qcis(qcis):
    """cqlib 1.3.11 requires an I duration; zero preserves this ideal oracle."""
    return "\n".join(line + " 0" if line.split()[:1] == ["I"] and len(line.split()) == 2 else line
                     for line in qcis.splitlines())


def execute(run):
    start = time.monotonic()
    frozen_path = run / "inputs/manifest.json"
    frozen = json.loads(frozen_path.read_text())
    for path, digest in frozen["implementationHashes"].items():
        if sha((ROOT / path).read_bytes()) != digest:
            raise ValueError("implementation changed after freeze")
    for path, digest in frozen["sourceInputHashes"].items():
        if sha((ROOT / path).read_bytes()) != digest:
            raise ValueError("source input changed after freeze")
    results = run / "results"
    results.mkdir(exist_ok=False)
    config_count = sample_count = total_shots = 0
    checks = []
    with (results / "probabilities.jsonl").open("xb") as exact_file, (results / "samples.jsonl").open("xb") as sampled_file:
        for circuit in frozen["circuits"]:
            raw = (run / circuit["qcisPath"]).read_bytes()
            if sha(raw) != circuit["qcisSha256"]:
                raise ValueError("QCIS input changed")
            spec = parse_qcis(raw.decode())
            ideal = simulate(spec)
            expected = oracle(spec, raw.decode())
            error = float(np.max(np.abs(ideal.probabilities - expected)))
            if error > 1e-9:
                raise ArithmeticError("cqlib ideal oracle mismatch")
            checks.append({"circuitId": circuit["circuitId"], "cqlibMaxAbsError": error,
                           "qcisRoundtripLoadable": len(Circuit.load(Circuit.load(sdk_qcis(raw.decode())).qcis).qubits) == len(spec.qubits),
                           "oracleNormalization": "I without duration receives duration 0; identity unitary only"})
            z = 1 - 2 * ((np.arange(len(ideal.probabilities))[:, None] >> np.arange(len(spec.measured_qubits))) & 1)
            ideal_z = ideal.probabilities @ z
            for profile in frozen["profiles"]:
                for strength in ([0.0] if profile == "ideal" else frozen["strengths"]):
                    rules = profile_rules(profile, strength)
                    result = ideal if not rules else simulate(spec, rules)
                    trace_error = float(abs(np.trace(result.rho) - 1))
                    hermitian_error = float(np.max(np.abs(result.rho - result.rho.conj().T)))
                    minimum_eigenvalue = float(np.linalg.eigvalsh(result.rho).min())
                    if trace_error > 1e-9 or hermitian_error > 1e-9 or minimum_eigenvalue < -1e-9:
                        raise ArithmeticError("density matrix invariant failed")
                    p = result.probabilities
                    config_id = f"{circuit['circuitId']}__{profile}__{strength:.3f}"
                    z_mean = p @ z
                    metrics = {"tvdToIdeal": float(np.abs(p - ideal.probabilities).sum() / 2),
                               "classicalFidelityToIdeal": float(np.sqrt(p * ideal.probabilities).sum() ** 2),
                               "quantumFidelityToIdealBeforeReadout": float(np.trace(ideal.rho @ result.rho).real),
                               "purityBeforeReadout": float(np.trace(result.rho @ result.rho).real),
                               "meanZ": z_mean.tolist(), "meanAbsoluteZBias": float(np.abs(z_mean - ideal_z).mean())}
                    if circuit["family"] == "QAS30_FROZEN_CANDIDATE":
                        params = circuit["readoutContract"]["frozenParentParameters"]
                        prediction = np.maximum(0, params["scale"] * z_mean + params["bias"])
                        ideal_prediction = np.maximum(0, params["scale"] * ideal_z + params["bias"])
                        metrics["frozenReadoutMeanAbsoluteDrift"] = float(np.abs(prediction - ideal_prediction).mean())
                    if circuit["family"] == "QAOA_FROZEN_HISTORICAL_INSTANCE":
                        mask = np.array([int(label.count("1") == 3) for label in result.bit_labels])
                        metrics["sixChooseThreeFeasibleProbability"] = float(p @ mask)
                        metrics["ownQuboExpectedCost"] = float(p @ circuit["objectiveByOutputIndex"])
                    row = {"schemaVersion": "qf.local-noise-exact.v1", "configId": config_id,
                           "circuitId": circuit["circuitId"], "profile": profile, "strength": strength,
                           "rules": [asdict(rule) for rule in rules], "qcisSha256": circuit["qcisSha256"],
                           "inputManifestSha256": sha(frozen_path.read_bytes()), "bitOrderMSBFirst": circuit["bitOrderMSBFirst"],
                           "labels": result.bit_labels, "probabilities": p.tolist(), "metrics": metrics,
                           "checks": {"traceError": trace_error, "hermitianError": hermitian_error,
                                      "minimumEigenvalue": minimum_eigenvalue, "probabilitySum": float(p.sum())}}
                    exact_bytes = encoded(row)
                    exact_file.write(exact_bytes)
                    config_count += 1
                    for shots in frozen["shots"]:
                        for base_seed in frozen["seeds"]:
                            # Explicit unique reproducible streams. Seeds are not physical replicates.
                            seed = int(sha(f"{config_id}/{shots}/{base_seed}".encode())[:16], 16)
                            counts = sample_counts(result, shots, seed)
                            if sum(counts.values()) != shots:
                                raise ArithmeticError("shot conservation failed")
                            sampled = np.array([counts[label] / shots for label in result.bit_labels])
                            sample_row = {"schemaVersion": "qf.local-noise-sample.v1",
                                          "sampleId": f"{config_id}__shots{shots}__seed{base_seed}",
                                          "configId": config_id, "parentExactRowSha256": sha(exact_bytes),
                                          "shots": shots, "baseSeed": base_seed, "rngSeed": seed, "rng": "numpy.PCG64.multinomial",
                                          "counts": counts, "tvdToExactNoisy": float(np.abs(sampled - p).sum() / 2),
                                          "tvdToIdeal": float(np.abs(sampled - ideal.probabilities).sum() / 2),
                                          "meanAbsoluteZSamplingError": float(np.abs(sampled @ z - z_mean).mean())}
                            sampled_file.write(encoded(sample_row))
                            sample_count += 1
                            total_shots += shots
            print(json.dumps({"completedCircuit": circuit["circuitId"], "configurations": config_count,
                              "sampleRecords": sample_count, "elapsedSeconds": round(time.monotonic() - start, 2)}), flush=True)
    write_new(results / "oracle_checks.json", checks)
    summary = {"schemaVersion": "qf.local-noise-summary.v1", "completedAt": datetime.now(timezone.utc).isoformat(),
               "circuits": len(frozen["circuits"]), "exactConfigurations": config_count, "sampleRecords": sample_count,
               "numericalShots": total_shots, "maxCqlibIdealError": max(row["cqlibMaxAbsError"] for row in checks),
               "wallSeconds": time.monotonic() - start, "peakRssKiB": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               "providerCalls": 0, "scientificStatus": "LOCAL_VERIFIED",
               "scope": "Existing fixed circuit pilot; no new independent market dates, cloud results or hardware runs",
               "resultHashes": {p.name: sha(p.read_bytes()) for p in sorted(results.iterdir()) if p.is_file()}}
    write_new(results / "summary.json", summary)
    print(json.dumps(summary), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "execute"])
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    run = (ROOT / args.run).resolve()
    if not run.is_relative_to(ROOT / "04_experiments/runs") or not (run / "run_identity.json").is_file():
        raise ValueError("run must be an initialized active workspace run")
    (prepare if args.action == "prepare" else execute)(run)


if __name__ == "__main__":
    main()

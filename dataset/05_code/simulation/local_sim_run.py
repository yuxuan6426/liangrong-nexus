"""Local file-based simulator: config.json + data.qcis -> result/{run,data}.json."""
from __future__ import annotations

import argparse
from dataclasses import fields
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

from local_noise import NoiseRule, parse_qcis, sample_counts, simulate


def run_directory(directory: Path):
    root = Path(__file__).resolve().parents[2]
    directory = directory.resolve()
    if not directory.is_relative_to(root / "04_experiments/runs"):
        raise ValueError("input/output directory must be inside an active workspace run")
    config_bytes = (directory / "config.json").read_bytes()
    qcis_bytes = (directory / "data.qcis").read_bytes()
    config = json.loads(config_bytes)
    allowed = {"schemaVersion", "shots", "seed", "rules"}
    if (not isinstance(config, dict) or set(config) - allowed
            or config.get("schemaVersion") != "qf.local-noise-config.v1"):
        raise ValueError("use the versioned local config schema, not an unverified cloud payload")
    if not isinstance(config.get("rules", []), list):
        raise ValueError("rules must be a list")
    if type(config.get("seed")) is not int or config["seed"] < 0:
        raise ValueError("seed must be a nonnegative integer")
    if type(config.get("shots")) is not int or not 1 <= config["shots"] <= 5000:
        raise ValueError("shots must be an integer in [1,5000]")
    rule_fields = {f.name for f in fields(NoiseRule)}
    rules = []
    for item in config.get("rules", []):
        if not isinstance(item, dict) or set(item) - rule_fields:
            raise ValueError("invalid rule structure")
        rule = dict(item)
        for key in ["qubits", "gates"]:
            if rule.get(key) is not None:
                if not isinstance(rule[key], list):
                    raise ValueError("selectors must be arrays")
                rule[key] = tuple(rule[key])
        rules.append(NoiseRule(**rule))
    started = time.monotonic()
    spec = parse_qcis(qcis_bytes.decode())
    result = simulate(spec, tuple(rules))
    counts = sample_counts(result, config["shots"], config["seed"])
    target = directory / "result"
    target.mkdir(exist_ok=False)
    data = {"schemaVersion": "qf.local-noise-file-result.v1", "bitOrderMSBFirst": list(reversed(spec.measured_qubits)),
            "probabilities": dict(zip(result.bit_labels, result.probabilities.tolist())), "counts": counts,
            "shots": config["shots"], "seed": config["seed"],
            "densityMatrixBeforeReadout": {"real": result.rho.real.tolist(), "imaginary": result.rho.imag.tolist()}}
    payload = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    (target / "data.json").write_bytes(payload)
    metadata = {"schemaVersion": "qf.local-noise-file-run.v1", "completedAt": datetime.now(timezone.utc).isoformat(),
                "executionMode": "LOCAL_EXPLICIT_NOISE_SIMULATION", "scientificStatus": "LOCAL_VERIFIED",
                "providerCalls": 0, "queryIds": [], "engine": "local_noise.py", "elapsedSeconds": time.monotonic() - started,
                "configSha256": hashlib.sha256(config_bytes).hexdigest(), "qcisSha256": hashlib.sha256(qcis_bytes).hexdigest(),
                "engineSha256": hashlib.sha256(Path(__file__).with_name("local_noise.py").read_bytes()).hexdigest(),
                "resultSha256": hashlib.sha256(payload).hexdigest(), "shotsConserved": sum(counts.values()) == config["shots"]}
    (target / "run.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(run_directory(args.directory), ensure_ascii=False))

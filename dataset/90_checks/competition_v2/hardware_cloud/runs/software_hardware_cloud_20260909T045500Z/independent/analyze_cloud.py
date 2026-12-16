#!/usr/bin/env python3
"""Freeze and recompute conditional circuit-paired cloud descriptive statistics.

All inputs are local archives. New products remain beside this script.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv
import hashlib
import json
import math
from pathlib import Path
import platform
import subprocess

import numpy as np

OUT = Path(__file__).resolve().parent
WS = OUT.parents[4]
RUN = "cloud_matched_completion_20260909_v1"
EPOCH = "hardware-matched-cloud-completion-20260909-v1"
BASE = "04_experiments/runs/hardware_matched_reference_20260908_v1/"
ARCHIVE = "04_experiments/runs/remote_retirement_20260909/local_cloud_archive_v3/archive.json"
MANIFEST = BASE + "local_reference/manifest.json"
LOCAL_SUMMARY = BASE + "local_reference/summary.json"
PRIOR = BASE + "hardware_local_comparison/analysis.json"
FAMILIES = ("message", "qaoa")
PAIRS = (
    "cloud_vs_ideal", "cloud_vs_local_noise", "cloud_vs_finite", "cloud_vs_hardware",
    "hardware_vs_ideal", "hardware_vs_local_noise", "finite_vs_ideal", "local_noise_vs_ideal",
)
SEED = 2026090907
RESAMPLES = 2000


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rel(path):
    return str(Path(path).resolve().relative_to(WS))


def safe(path):
    p = WS / path
    assert not Path(path).is_absolute() and ".." not in Path(path).parts
    assert p.resolve().is_relative_to(WS) and p.is_file() and not p.is_symlink(), path
    assert p.name != ".env", path
    return p


def put(path, obj):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def family(record):
    return {"PORTFOLIO_QAOA": "qaoa", "QUANTUM_LOCAL_MESSAGE": "message"}[record["family"]]


def freeze():
    """Persist the identity, estimands and every directly consumed parent first."""
    assert not (OUT / "analysis_plan.json").exists(), "Analysis identity already frozen"
    parents = {}

    def add(path, expected=None, role="SOURCE_DATA"):
        p = safe(path)
        digest = sha(p)
        assert expected is None or digest == expected, (path, "SHA")
        if path in parents:
            assert parents[path]["sha256"] == digest
        else:
            parents[path] = {"path": path, "sha256": digest, "bytes": p.stat().st_size, "role": role}
        return load(p)

    a = add(ARCHIVE, role="LOCAL_CLOUD_TERMINAL_ARCHIVE")
    m = add(MANIFEST, a["local_reference_manifest_sha256"], "FROZEN_LOCAL_REFERENCE_MANIFEST")
    s = add(LOCAL_SUMMARY, role="LOCAL_REFERENCE_RESULT_INDEX")
    previous = add(PRIOR, role="FULL_1000_HARDWARE_LOCAL_DESCRIPTIVE_BASELINE")
    add(BASE + "analysis_plan.json", previous["analysis_plan_sha256"], "ORIGINAL_HARDWARE_ANALYSIS_PLAN")
    add(BASE + "cloud/production_v2/production_manifest.json", role="ACCEPTED_CLOUD_PRODUCTION_IDENTITY")
    add(BASE + "cloud/production_v2/production_budget_freeze.json", role="ORIGINAL_CLOUD_NOISE_AND_BUDGET")
    # Executable provenance is registered as bytes, not imported or executed.
    for path in (m["implementation"]["path"],
                 "05_code/experiments/remote_20260908/hardware_matched_analysis.py",
                 "05_code/experiments/remote_20260908/cloud_matched_audit.py"):
        p = safe(path)
        parents[path] = {"path": path, "sha256": sha(p), "bytes": p.stat().st_size,
                         "role": "REFERENCE_IMPLEMENTATION"}
    assert parents[m["implementation"]["path"]]["sha256"] == m["implementation"]["sha256"]
    assert a["source_commit"] == m["source_commit"] == s["source_commit"] == previous["source_commit"]
    assert a["original_query_ids"] == len(a["records"]) + len(a["failures"]) == 1000
    assert len(m["inputs"]) == m["input_count"] == len(s["results"]) == previous["circuit_count"] == 1000
    assert a["successful_circuits"] == len(a["records"]) == 999
    assert a["failed_circuits"] == len(a["failures"]) == 1 and a["pending_circuits"] == 0
    ix = {x["circuit_id"]: x for x in s["results"]}
    assert len(ix) == 1000
    for binding in m["inputs"]:
        x = add(BASE + "local_reference/" + binding["path"], binding["sha256"], "FROZEN_CIRCUIT_INPUT")
        rr = ix[x["circuit_id"]]
        add(BASE + "local_reference/" + rr["result_path"], rr["result_sha256"], "LOCAL_REFERENCE_RESULT")
        add(x["hardware_result_path"], x["hardware_result_sha256"], "TIANYAN287_RESULT")
        add(x["hardware_freeze_path"], x["hardware_freeze_sha256"], "ORIGINAL_HARDWARE_BATCH")
    for record in a["records"] + a["failures"]:
        batch_path = BASE + "cloud/production_v2/" + record["shard"] + "/batches/" + record["batch_id"] + ".json"
        add(batch_path, record["batch_sha256"], "ORIGINAL_FIVE_CIRCUIT_CLOUD_BATCH")
        if "result_path" in record:
            add(record["result_path"], record["result_sha256"], "VALID_CLOUD_RESULT")
        else:
            add(record["failure_path"], record["failure_sha256"], "TERMINAL_CLOUD_FAILURE")
    put(OUT / "source_manifest.json", {
        "schema_version": "qf.cloud-completion-analysis.sources.v1",
        "run_id": RUN, "data_epoch": EPOCH, "source_commit": m["source_commit"],
        "parent_count": len(parents), "files": sorted(parents.values(), key=lambda x: x["path"]),
    })
    plan = {
        "schema_version": "qf.cloud-completion-analysis.plan.v1",
        "experiment_id": "E07", "run_id": RUN, "data_epoch": EPOCH,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "source_commit": m["source_commit"],
        "workspace_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=WS, text=True).strip(),
        "execution_mode": "OFFLINE_LOCAL_PAIRED_DESCRIPTIVE_ANALYSIS",
        "scientific_status": "DESIGN_READY", "archive_status": "ANALYSIS_INPUTS_FROZEN",
        "release_status": "NOT_RELEASED", "external_calls": 0,
        "accepted_population": 1000, "valid_population": 999, "terminal_failed_population": 1,
        "scope": "The observed 999 successful circuits, conditional on the frozen inputs, the archived cloud run and the single hardware calibration snapshot.",
        "timing": "AFTER_CLOUD_TERMINAL_ARCHIVE_BEFORE_COMPLETION_ANALYSIS",
        "comparison_pairs": list(PAIRS),
        "effect_contrasts": {
            "cloud_noise_minus_ideal_tv": "TV(cloud, local_noise) - TV(cloud, ideal)",
            "cloud_excess_over_finite_tv": "TV(cloud, ideal) - TV(finite, ideal)",
            "hardware_cloud_minus_ideal_tv": "TV(hardware, cloud) - TV(hardware, ideal)",
        },
        "metrics": {
            "tv": "0.5 * sum(abs(p - q))",
            "hellinger": "sqrt(0.5 * sum((sqrt(p) - sqrt(q))**2))",
            "h2": "0.5 * sum((sqrt(p) - sqrt(q))**2); squared Hellinger",
            "feasible_k3": "Sum of probabilities of 6-bit outcomes with exactly three set bits, for QAOA only",
        },
        "axis": {"counts_left_to_right": [0, 1, 2, 3, 4, 5],
                 "probability_vector_numeric_index": "q0 is the least significant bit",
                 "hardware_physical_counts_left_to_right": [1, 2, 8, 9, 15, 16]},
        "statistics": {
            "family_order": list(FAMILIES), "seed": SEED, "resamples": RESAMPLES,
            "rng": "numpy.random.Generator(PCG64)",
            "block": "Original five-circuit cloud submission batch; the 999 observed members remain in their original batches",
            "point_estimate": "Equal weight per observed circuit within family",
            "bootstrap": "Within each family draw B original batches with replacement; divide all selected observed circuit sums by their selected observed circuit count",
            "incomplete_block": "The batch containing the single terminal failure contributes its four valid circuits whenever selected",
            "interval": "2.5th and 97.5th percentiles with linear interpolation",
            "confidence_scope": "Conditional descriptive interval for this circuit collection and one observed hardware calibration; batches are submission groups, not independent hardware calibrations",
            "paired_draws": "Identical block indices across all metrics and contrasts within family",
        },
        "source_manifest_sha256": sha(OUT / "source_manifest.json"),
        "implementation_sha256": sha(Path(__file__)),
        "validation_implementation_sha256": sha(OUT / "verify_independently.py"),
        "stop_rules": ["PARENT_SHA_CHANGED", "CIRCUIT_OR_QUERY_ID_DUPLICATE", "QCIS_OR_AXIS_MISMATCH", "SHOTS_NOT_CONSERVED", "POPULATION_COVERAGE_MISMATCH"],
        "production_specification": "Persist identity and parent lineage; compute actual paired metrics and signed contrasts; present counts, effect directions, controls, and conditional intervals for scientific reviewers. Products: JSON, CSV, Python, Markdown, PNG in this directory.",
    }
    put(OUT / "analysis_plan.json", plan)
    print(json.dumps({"state": "FROZEN", "run_id": RUN, "parents": len(parents)}))


def verify_parents():
    plan = load(OUT / "analysis_plan.json")
    assert sha(OUT / "source_manifest.json") == plan["source_manifest_sha256"]
    assert sha(Path(__file__)) == plan["implementation_sha256"]
    assert sha(OUT / "verify_independently.py") == plan["validation_implementation_sha256"]
    for row in load(OUT / "source_manifest.json")["files"]:
        p = safe(row["path"])
        assert sha(p) == row["sha256"] and p.stat().st_size == row["bytes"], row["path"]
    return plan


def vector(counts, shots):
    assert shots == 1024 and sum(counts.values()) == shots
    assert all(len(k) == 6 and set(k) <= {"0", "1"} and type(v) is int and v >= 0 for k, v in counts.items())
    v = np.zeros(64)
    for k, value in counts.items():
        v[int(k[::-1], 2)] = value / shots
    return v


def probability(values):
    a = np.array(values, dtype=float)
    assert a.shape == (64,) and np.isfinite(a).all() and a.min() >= 0
    assert abs(a.sum() - 1) < 1e-9
    return a


def metric_pair(a, b):
    h2 = float(np.square(np.sqrt(a) - np.sqrt(b)).sum() / 2)
    return {"tv": float(np.abs(a - b).sum() / 2), "hellinger": math.sqrt(h2), "h2": h2}


def load_rows():
    a, m, s, prior = (load(WS / x) for x in (ARCHIVE, MANIFEST, LOCAL_SUMMARY, PRIOR))
    budget = load(WS / BASE / "cloud/production_v2/production_budget_freeze.json")
    expected_noise = [{"id": 0, "noise_type": "depolarizing", "data": {"prob": 0.002, "num_qubits": 1}},
                      {"id": 1, "noise_type": "depolarizing", "data": {"prob": 0.02, "num_qubits": 2}}]
    expected_rules = [{"noise_id": 0, "add_type": 1, "gates": ["h", "ry", "rz", "x"]},
                      {"noise_id": 1, "add_type": 1, "gates": ["cz"]}]
    assert budget["noise"] == expected_noise and budget["rules"] == expected_rules
    noise_digest = hashlib.sha256((json.dumps({"noise": expected_noise, "rules": expected_rules},
                                            ensure_ascii=False, allow_nan=False, sort_keys=True,
                                            separators=(",", ":")) + "\n").encode()).hexdigest()
    assert m["noise_model"]["single_qubit_reset_probability"] == 0.002
    assert m["noise_model"]["two_qubit_joint_reset_probability"] == 0.02
    assert m["noise_model"]["channel"] == "(1-p)*rho + p*(I_target/d_target tensor Tr_target(rho))"
    inputs = {x["circuit_id"]: x for x in m["inputs"]}
    results = {x["circuit_id"]: x for x in s["results"]}
    prior_rows = {x["circuit_id"]: x for x in prior["records"]}
    combined = a["records"] + a["failures"]
    assert len({x["circuit_id"] for x in combined}) == len({x["query_id"] for x in combined}) == 1000
    assert {x["circuit_id"] for x in combined} == set(inputs)
    assert s["manifest_sha256"] == prior["manifest_sha256"] == sha(WS / MANIFEST)
    assert s["state"] == prior["state"] == "COMPLETED"
    rows, failures, batch_members = [], [], defaultdict(set)
    calibration = set()
    raw = {}
    for rec in sorted(combined, key=lambda x: x["circuit_id"]):
        cid = rec["circuit_id"]
        binding = inputs[cid]
        x = load(WS / BASE / "local_reference" / binding["path"])
        local_path = WS / BASE / "local_reference" / results[cid]["result_path"]
        r = load(local_path)
        h = load(WS / x["hardware_result_path"])
        freeze_obj = load(WS / x["hardware_freeze_path"])
        batch = load(WS / BASE / "cloud/production_v2" / rec["shard"] / "batches" / (rec["batch_id"] + ".json"))
        assert batch["batch_id"] == rec["batch_id"] and len(batch["circuits"]) == 5
        assert batch["target"] == "tianyan_swn" and batch["shots"] == 1024
        assert batch["noise"] == expected_noise and batch["rules"] == expected_rules
        assert rec["noise_rules_sha256"] == noise_digest
        q = [c for c in batch["circuits"] if c["circuit_id"] == cid]
        assert len(q) == 1 and q[0]["qcis"] == x["qcis_no_terminal_newline"]
        assert hashlib.sha256(q[0]["qcis"].encode()).hexdigest() == rec["canonical_qcis_sha256"] == x["canonical_qcis_sha256"]
        assert rec["input_sha256"] == binding["sha256"] == r["input_sha256"]
        assert x["circuit_id"] == r["circuit_id"] == h["circuit_id"] == cid
        assert rec["hardware_query_id"] == x["hardware_query_id"] == h["query_id"] == r["hardware_query_id"]
        assert rec["hardware_result_sha256"] == x["hardware_result_sha256"] == r["hardware_result_sha256"]
        assert x["hardware_request_sha256"] == h["request_sha256"]
        assert x["hardware_freeze_sha256"] == h["parent_freeze_sha256"]
        assert x["hardware_calibration_sha256"] == h["calibration_sha256"]
        calibration.add(h["calibration_sha256"])
        actual = freeze_obj["batch"]["circuits"][x["hardware_batch_ordinal"]]
        assert actual["circuit_id"] == cid
        assert hashlib.sha256(actual["qcis"].encode()).hexdigest() == x["hardware_actual_qcis_sha256"]
        assert h["scientific_status"] == "REAL_TIANYAN287_RESULT" and r["state"] == "COMPLETED"
        assert h["measurement_order"] == h["bitstring_columns_left_to_right"] == [1, 2, 8, 9, 15, 16]
        assert r["counts_columns_left_to_right"] == x["measurement_order"] == q[0]["measurement_order"] == list(range(6))
        assert r["probability_columns_left_to_right"] == list(reversed(range(6)))
        batch_members[rec["batch_id"]].add(cid)
        fam = family(binding)
        dist = {"hardware": vector(h["counts"], h["shots"]),
                "finite": vector(r["finite_shot_counts"], r["finite_shots"]),
                "ideal": probability(r["ideal_probabilities"]),
                "local_noise": probability(r["noisy_probabilities"])}
        if rec["state"] == "PROVIDER_FAILED":
            assert rec["shots"] == 0
            failures.append({"circuit_id": cid, "family": fam, "query_id": rec["query_id"],
                             "cloud_batch_id": rec["batch_id"], "hardware_batch_id": x["hardware_batch_id"],
                             "state": rec["state"], "shots": 0,
                             "failure_path": rec["failure_path"], "failure_sha256": rec["failure_sha256"]})
            continue
        c = load(WS / rec["result_path"])
        assert c["circuit_id"] == cid and c["query_id"] == rec["query_id"]
        assert c["request_sha256"] == rec["request_sha256"]
        assert c["scientific_status"] == rec["state"] == "REAL_CLOUD_SIMULATOR_RESULT"
        assert c["target"] == "tianyan_swn" and c["shots"] == rec["shots"] == 1024
        assert c["measurement_order"] == c["bitstring_columns_left_to_right"] == list(range(6))
        assert c["provider_probability_columns_left_to_right"] == list(reversed(range(6)))
        assert set(c["probabilities"]) == set(c["counts"])
        assert all(c["probabilities"][k] == v / c["shots"] for k, v in c["counts"].items())
        dist["cloud"] = vector(c["counts"], c["shots"])
        row = {"circuit_id": cid, "family": fam, "cloud_query_id": c["query_id"],
               "hardware_query_id": h["query_id"], "cloud_batch_id": rec["batch_id"],
               "hardware_batch_id": x["hardware_batch_id"], "cloud_shots": c["shots"],
               "hardware_shots": h["shots"], "finite_shots": r["finite_shots"],
               "canonical_qcis_sha256": x["canonical_qcis_sha256"],
               "input_sha256": binding["sha256"], "cloud_result_sha256": rec["result_sha256"],
               "local_result_sha256": results[cid]["result_sha256"],
               "hardware_result_sha256": x["hardware_result_sha256"],
               "noise_rules_sha256": rec["noise_rules_sha256"],
               "counts_axis_valid": True, "shots_conserved": True}
        for pair in PAIRS:
            first, second = pair.split("_vs_")
            row.update({pair + "_" + key: value for key, value in metric_pair(dist[first], dist[second]).items()})
        row["cloud_noise_minus_ideal_tv"] = row["cloud_vs_local_noise_tv"] - row["cloud_vs_ideal_tv"]
        row["cloud_excess_over_finite_tv"] = row["cloud_vs_ideal_tv"] - row["finite_vs_ideal_tv"]
        row["hardware_cloud_minus_ideal_tv"] = row["cloud_vs_hardware_tv"] - row["hardware_vs_ideal_tv"]
        if fam == "qaoa":
            mask = [i.bit_count() == 3 for i in range(64)]
            row.update({name + "_feasible_k3": float(p[mask].sum()) for name, p in dist.items()})
            for name in ("ideal", "local_noise", "finite", "hardware"):
                row["cloud_minus_" + name + "_feasible_k3"] = row["cloud_feasible_k3"] - row[name + "_feasible_k3"]
        for key, value in prior_rows[cid].items():
            if key in row and type(value) is float:
                assert abs(row[key] - value) < 1e-12, (cid, key, "PRIOR_CONTROL_RECOMPUTATION")
        rows.append(row)
        raw[cid] = {"cloud": c, "local": r, "hardware": h}
    assert len(calibration) == 1 and calibration == set(m["hardware_calibration_shas"])
    assert len(batch_members) == 200 and all(len(x) == 5 for x in batch_members.values())
    assert len(rows) == 999 and len(failures) == 1
    assert sum(row["cloud_shots"] for row in rows) == a["valid_shots"] == 1022976
    assert len({row["cloud_query_id"] for row in rows}) == len({row["hardware_query_id"] for row in rows}) == 999
    return rows, failures, raw, sorted(calibration)


def summarize(rows):
    rng = np.random.default_rng(SEED)
    summaries = {}
    for fam in FAMILIES:
        group = [r for r in rows if r["family"] == fam]
        keys = [k for k, v in group[0].items() if type(v) is float]
        blocks = defaultdict(list)
        for r in group:
            blocks[r["cloud_batch_id"]].append(r)
        block_ids = sorted(blocks)
        sums = np.array([[sum(r[k] for r in blocks[b]) for k in keys] for b in block_ids])
        sizes = np.array([len(blocks[b]) for b in block_ids])
        idx = rng.integers(0, len(block_ids), size=(RESAMPLES, len(block_ids)))
        draws = sums[idx].sum(axis=1) / sizes[idx].sum(axis=1)[:, None]
        intervals = np.quantile(draws, [0.025, 0.975], axis=0)
        metrics = {}
        for i, key in enumerate(keys):
            values = np.array([r[key] for r in group])
            metrics[key] = {"mean": float(values.mean()), "median": float(np.median(values)),
                            "minimum": float(values.min()), "maximum": float(values.max()),
                            "conditional_ci95": [float(intervals[0, i]), float(intervals[1, i])]}
        summaries[fam] = {"accepted_circuits": 500, "valid_circuits": len(group),
                          "paired_circuits": {"ideal": len(group), "local_noise": len(group), "finite": len(group), "hardware": len(group)},
                          "cloud_shots": sum(r["cloud_shots"] for r in group),
                          "submission_blocks": len(block_ids), "observed_block_sizes": dict(Counter(map(str, sizes))),
                          "metrics": metrics}
    return summaries


def analyze():
    plan = verify_parents()
    rows, failures, _, calibration = load_rows()
    family_results = summarize(rows)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (OUT / "per_circuit.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    with (OUT / "terminal_failures.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(failures[0]))
        writer.writeheader()
        writer.writerows(failures)
    put(OUT / "summary.json", {
        "schema_version": "qf.cloud-completion-analysis.summary.v1", "state": "COMPLETED",
        "experiment_id": "E07", "run_id": RUN, "data_epoch": EPOCH,
        "source_commit": plan["source_commit"], "workspace_commit": plan["workspace_commit"],
        "execution_mode": plan["execution_mode"], "scientific_status": "LOCAL_VERIFIED",
        "evidence_role": "DESCRIPTIVE_PAIRED_ANALYSIS_OF_ARCHIVED_REAL_CLOUD_SIMULATOR_AND_TIANYAN287_RESULTS",
        "archive_status": "DERIVED_LOCAL_ANALYSIS", "release_status": "NOT_RELEASED", "external_calls": 0,
        "runtime": {"python": platform.python_version(), "numpy": np.__version__},
        "accepted_circuits": 1000, "valid_circuits": len(rows), "terminal_failed_circuits": len(failures),
        "pending_circuits": 0, "valid_cloud_shots": sum(r["cloud_shots"] for r in rows),
        "retained_full_reference_circuits": 1000, "matched_reference_circuits": 999,
        "matched_hardware_shots": sum(r["hardware_shots"] for r in rows),
        "matched_local_finite_shots": sum(r["finite_shots"] for r in rows),
        "observed_calibration_snapshots": len(calibration), "calibration_sha256": calibration,
        "archive_sha256": sha(WS / ARCHIVE), "local_reference_manifest_sha256": sha(WS / MANIFEST),
        "full_hardware_reference_analysis_sha256": sha(WS / PRIOR),
        "analysis_plan_sha256": sha(OUT / "analysis_plan.json"),
        "source_manifest_sha256": sha(OUT / "source_manifest.json"),
        "implementation_sha256": sha(Path(__file__)), "per_circuit_sha256": sha(OUT / "per_circuit.csv"),
        "terminal_failures_sha256": sha(OUT / "terminal_failures.csv"),
        "statistics": plan["statistics"], "family_results": family_results,
        "terminal_failures": failures,
    })
    print(json.dumps({"state": "COMPLETED", "counts": {f: r["valid_circuits"] for f, r in family_results.items()},
                      "valid_cloud_shots": sum(r["cloud_shots"] for r in rows)}))


def figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    summary = load(OUT / "summary.json")
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.0), sharey=True, layout="constrained")
    labels = ["Ideal", "Local noise", "Finite shots", "Hardware 287"]
    for ax, fam in zip(axes, FAMILIES):
        values = summary["family_results"][fam]
        for i, ref in enumerate(("ideal", "local_noise", "finite", "hardware")):
            m = values["metrics"]["cloud_vs_" + ref + "_tv"]
            lo, hi = m["conditional_ci95"]
            ax.errorbar(i, m["mean"], yerr=[[m["mean"] - lo], [hi - m["mean"]]], fmt="o", color="#176B87", capsize=4)
        ax.set_xticks(range(4), labels, rotation=20)
        ax.set_title(f"{fam.title()}: {values['valid_circuits']} paired circuits")
        ax.set_ylim(0, 1)
        ax.grid(axis="y", alpha=0.2)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Mean total variation distance from cloud")
    fig.suptitle("Cloud matched completion: 999 valid / 1,000 accepted")
    fig.supxlabel("95% conditional intervals; original submission blocks; 2,000 bootstrap draws", fontsize=9)
    fig.savefig(OUT / "cloud_paired_tv.png", dpi=180, metadata={"Title": "Cloud matched completion paired total variation"})
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "analyze", "figure", "check-parents"))
    action = parser.parse_args().action
    {"freeze": freeze, "analyze": analyze, "figure": figure, "check-parents": verify_parents}[action]()

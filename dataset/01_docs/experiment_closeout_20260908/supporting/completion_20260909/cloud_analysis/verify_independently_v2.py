#!/usr/bin/env python3
"""Read-only independent recomputation using bitstring dictionaries and math.fsum.

Does not import the production analyzer. Bootstrap is recomputed using sampled
batch multiplicities and dot products, with a separate percentile implementation.
"""
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

import numpy as np

OUT = Path(__file__).resolve().parent
WS = OUT.parents[4]
BASE = "04_experiments/runs/hardware_matched_reference_20260908_v1/"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def quantile(values, p):
    values = sorted(values)
    at = p * (len(values) - 1)
    lo, hi = math.floor(at), math.ceil(at)
    return values[lo] + (values[hi] - values[lo]) * (at - lo)


def verify():
    plan = load(OUT / "analysis_plan.json")
    sources = load(OUT / "source_manifest.json")
    summary = load(OUT / "summary.json")
    assert sha(OUT / "source_manifest.json") == plan["source_manifest_sha256"] == summary["source_manifest_sha256"]
    assert sha(OUT / "analysis_plan.json") == summary["analysis_plan_sha256"]
    assert sha(OUT / "analyze_cloud.py") == plan["implementation_sha256"] == summary["implementation_sha256"]
    assert sha(OUT / "verify_independently.py") == plan["validation_implementation_sha256"]
    validation_plan = load(OUT / "validation_plan_v2.json")
    assert sha(Path(__file__)) == validation_plan["implementation_sha256"]
    assert sha(OUT / "analysis_plan.json") == validation_plan["analysis_plan_sha256"]
    assert sha(OUT / "per_circuit.csv") == summary["per_circuit_sha256"]
    assert sha(OUT / "terminal_failures.csv") == summary["terminal_failures_sha256"]
    for source in sources["files"]:
        p = WS / source["path"]
        assert p.resolve().is_relative_to(WS) and p.is_file() and p.name != ".env"
        assert sha(p) == source["sha256"] and p.stat().st_size == source["bytes"], source["path"]
    archive = load(WS / "04_experiments/runs/remote_retirement_20260909/local_cloud_archive_v3/archive.json")
    m = load(WS / BASE / "local_reference/manifest.json")
    s = load(WS / BASE / "local_reference/summary.json")
    reference = {r["circuit_id"]: r for r in s["results"]}
    bindings = {r["circuit_id"]: r for r in m["inputs"]}
    with (OUT / "per_circuit.csv").open(newline="", encoding="utf-8") as f:
        actual = {r["circuit_id"]: r for r in csv.DictReader(f)}
    assert len(actual) == len(archive["records"]) == summary["valid_circuits"] == 999
    assert summary["accepted_circuits"] == len(archive["records"]) + len(archive["failures"]) == 1000
    assert set(actual) == {r["circuit_id"] for r in archive["records"]}
    assert len({r["query_id"] for r in archive["records"] + archive["failures"]}) == 1000
    bitstrings = [format(i, "06b") for i in range(64)]
    numeric_index = {key: sum(int(bit) * 2 ** q for q, bit in enumerate(key)) for key in bitstrings}
    all_rows = []
    errors = {"per_circuit": 0.0, "summary_point_estimates": 0.0, "bootstrap_interval": 0.0}
    checked_metrics = 0
    conserved_shots = Counter()
    for rec in archive["records"]:
        cid = rec["circuit_id"]
        bind = bindings[cid]
        x = load(WS / BASE / "local_reference" / bind["path"])
        r = load(WS / BASE / "local_reference" / reference[cid]["result_path"])
        h = load(WS / x["hardware_result_path"])
        c = load(WS / rec["result_path"])
        assert sha(WS / rec["result_path"]) == rec["result_sha256"]
        assert sha(WS / x["hardware_result_path"]) == rec["hardware_result_sha256"]
        assert sha(WS / BASE / "local_reference" / bind["path"]) == rec["input_sha256"]
        assert hashlib.sha256(x["qcis_no_terminal_newline"].encode()).hexdigest() == rec["canonical_qcis_sha256"]
        assert c["query_id"] == rec["query_id"] == actual[cid]["cloud_query_id"]
        assert h["query_id"] == rec["hardware_query_id"] == actual[cid]["hardware_query_id"]
        assert c["measurement_order"] == c["bitstring_columns_left_to_right"] == list(range(6))
        assert c["provider_probability_columns_left_to_right"] == [5, 4, 3, 2, 1, 0]
        assert h["measurement_order"] == h["bitstring_columns_left_to_right"] == [1, 2, 8, 9, 15, 16]
        assert r["counts_columns_left_to_right"] == [0, 1, 2, 3, 4, 5]
        assert r["probability_columns_left_to_right"] == [5, 4, 3, 2, 1, 0]
        dist = {}
        for name, counts, shots in (("cloud", c["counts"], c["shots"]),
                                   ("hardware", h["counts"], h["shots"]),
                                   ("finite", r["finite_shot_counts"], r["finite_shots"])):
            assert shots == sum(counts.values()) == 1024
            assert all(key in bitstrings and type(value) is int and value >= 0 for key, value in counts.items())
            dist[name] = {key: counts.get(key, 0) / shots for key in bitstrings}
            conserved_shots[name] += shots
        for name, field in (("ideal", "ideal_probabilities"), ("local_noise", "noisy_probabilities")):
            values = r[field]
            assert len(values) == 64 and all(math.isfinite(v) and v >= 0 for v in values)
            assert abs(math.fsum(values) - 1) < 1e-9
            dist[name] = {key: values[numeric_index[key]] for key in bitstrings}
        metrics = {}
        for pair in plan["comparison_pairs"]:
            p, q = (dist[name] for name in pair.split("_vs_"))
            tv = math.fsum(abs(p[k] - q[k]) for k in bitstrings) / 2
            # Scalar fsum and bitstring lookup retain precision for near-identical distributions.
            h2 = math.fsum((math.sqrt(p[k]) - math.sqrt(q[k])) ** 2 for k in bitstrings) / 2
            assert h2 >= -1e-14
            metrics[pair + "_tv"] = tv
            metrics[pair + "_h2"] = max(0.0, h2)
            metrics[pair + "_hellinger"] = math.sqrt(max(0.0, h2))
        metrics["cloud_noise_minus_ideal_tv"] = metrics["cloud_vs_local_noise_tv"] - metrics["cloud_vs_ideal_tv"]
        metrics["cloud_excess_over_finite_tv"] = metrics["cloud_vs_ideal_tv"] - metrics["finite_vs_ideal_tv"]
        metrics["hardware_cloud_minus_ideal_tv"] = metrics["cloud_vs_hardware_tv"] - metrics["hardware_vs_ideal_tv"]
        fam = "qaoa" if bind["family"] == "PORTFOLIO_QAOA" else "message"
        if fam == "qaoa":
            for name, p in dist.items():
                metrics[name + "_feasible_k3"] = math.fsum(v for k, v in p.items() if k.count("1") == 3)
            for name in ("ideal", "local_noise", "finite", "hardware"):
                metrics["cloud_minus_" + name + "_feasible_k3"] = metrics["cloud_feasible_k3"] - metrics[name + "_feasible_k3"]
        for key, value in metrics.items():
            delta = abs(value - float(actual[cid][key]))
            errors["per_circuit"] = max(errors["per_circuit"], delta)
            assert delta < 1e-11, (cid, key, delta)
            checked_metrics += 1
        all_rows.append({"family": fam, "batch": rec["batch_id"], "metrics": metrics})
    assert dict(conserved_shots) == {"cloud": 1022976, "hardware": 1022976, "finite": 1022976}
    assert summary["valid_cloud_shots"] == 1022976
    rng = np.random.default_rng(plan["statistics"]["seed"])
    blocks_checked = {}
    for fam in ("message", "qaoa"):
        selected = [r for r in all_rows if r["family"] == fam]
        report = summary["family_results"][fam]
        blocks = defaultdict(list)
        for row in selected:
            blocks[row["batch"]].append(row["metrics"])
        names = sorted(blocks)
        keys = list(report["metrics"])
        totals = np.array([[math.fsum(r[k] for r in blocks[name]) for k in keys] for name in names])
        sizes = np.array([len(blocks[name]) for name in names])
        assert len(names) == report["submission_blocks"] == 100
        assert len(selected) == report["valid_circuits"] == (500 if fam == "message" else 499)
        assert dict(Counter(map(str, sizes))) == report["observed_block_sizes"]
        multiplicities = np.zeros((plan["statistics"]["resamples"], len(names)), dtype=int)
        for iteration in range(len(multiplicities)):
            draws = rng.integers(0, len(names), size=len(names))
            multiplicities[iteration] = np.bincount(draws, minlength=len(names))
        boot = (multiplicities @ totals) / (multiplicities @ sizes)[:, None]
        for i, key in enumerate(keys):
            values = [r["metrics"][key] for r in selected]
            expected = {"mean": math.fsum(values) / len(values), "median": statistics.median(values),
                        "minimum": min(values), "maximum": max(values)}
            for field, value in expected.items():
                delta = abs(value - report["metrics"][key][field])
                errors["summary_point_estimates"] = max(errors["summary_point_estimates"], delta)
                assert delta < 1e-11, (fam, key, field, delta)
            ci = [quantile(boot[:, i], p) for p in (0.025, 0.975)]
            for value, known in zip(ci, report["metrics"][key]["conditional_ci95"]):
                delta = abs(value - known)
                errors["bootstrap_interval"] = max(errors["bootstrap_interval"], delta)
                assert delta < 1e-11, (fam, key, "CI", delta)
        blocks_checked[fam] = {"blocks": len(names), "valid_members": len(selected),
                               "block_sizes": dict(Counter(map(str, sizes)))}
    result = {
        "schema_version": "qf.cloud-completion-analysis.independent-validation.v1", "state": "PASS",
        "experiment_id": plan["experiment_id"], "run_id": plan["run_id"], "data_epoch": plan["data_epoch"],
        "source_commit": plan["source_commit"], "workspace_commit": plan["workspace_commit"],
        "execution_mode": "OFFLINE_INDEPENDENT_NUMERICAL_RECOMPUTATION", "external_calls": 0,
        "scientific_status": "LOCAL_VERIFIED", "archive_status": "DERIVED_LOCAL_VALIDATION", "release_status": "NOT_RELEASED",
        "source_files_sha_checked": len(sources["files"]), "per_circuit_metrics_recomputed": checked_metrics,
        "counts_axes_checked": 999, "shots_conserved": dict(conserved_shots),
        "calculation": "Bitstring dictionary probabilities; scalar math.fsum; stable scalar Hellinger norm; bootstrap multiplicity matrix; independent linear percentile interpolation",
        "scope": "Independent numerical implementation, executed in the same local analysis task",
        "family_blocks": blocks_checked, "maximum_absolute_discrepancy": errors, "tolerance": 1e-11,
        "analysis_summary_sha256": sha(OUT / "summary.json"), "source_manifest_sha256": sha(OUT / "source_manifest.json"),
        "analysis_plan_sha256": sha(OUT / "analysis_plan.json"), "validation_plan_sha256": sha(OUT / "validation_plan_v2.json"), "implementation_sha256": sha(Path(__file__)),
    }
    with (OUT / "independent_validation.json").open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    verify()

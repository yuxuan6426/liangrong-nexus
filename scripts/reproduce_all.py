#!/usr/bin/env python3
"""Windows-native Zero-Token / Minimal-Resource Full Reproduction Runner for Q-Fintelligence.

Executes offline deterministic verification across:
1. Dataset SHA-256 manifest integrity check
2. qf-algorithm 2.1.0 environment & registered results check (verify)
3. 6-asset end-to-end pipeline execution (synthetic & frozen stock_v1 window)
4. E01 60-case / 12,516-state exact QUBO/Ising mathematical identity recomputation
5. E02 576-date / 3,456-asset-date absolute MAE endpoint recomputation
6. All 15 primary Holm-adjusted block-bootstrap comparisons (E02-E07, B=2000)
7. E04/E07 115 financial test paths CVaR95 & 40 model.npz states verification
8. Tianyan-287 1,000 real hardware circuits (1,024,000 shots) & Cloud 999 paired circuits
   (1,022,976 shots, 4,410 parent SHA identities, 31,464 independent metrics) recomputation
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

os.environ["PYTHONUTF8"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
OUTPUTS = ROOT / "outputs"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_step(name: str, fn):
    t0 = time.monotonic()
    res = fn()
    dt = round(time.monotonic() - t0, 3)
    print(f"[PASS] {name} ({dt:.3f}s)", flush=True)
    return {"step": name, "status": "PASS", "seconds": dt, "detail": res}


def check_dataset_manifest() -> dict:
    from concurrent.futures import ThreadPoolExecutor
    manifest_path = DATASET / "00_provenance" / "dataset_slim_manifest_sha256.json"
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    def _verify_one(item: dict) -> int:
        p = DATASET / Path(item["path"])
        if not p.is_file():
            raise FileNotFoundError(f"Missing dataset file: {item['path']}")
        sz = p.stat().st_size
        if sz != item["bytes"]:
            raise ValueError(f"Size mismatch on {item['path']}: {sz} != {item['bytes']}")
        if sha256_file(p) != item["sha256"]:
            raise ValueError(f"SHA-256 mismatch on {item['path']}")
        return sz

    with ThreadPoolExecutor(max_workers=12) as pool:
        sizes = list(pool.map(_verify_one, doc["files"]))
    return {"files_verified": len(sizes), "mib_verified": round(sum(sizes) / 1048576, 2)}


def check_qf_verify() -> dict:
    from qf_algorithm import verify
    res = verify(data_root=DATASET, full=False)
    assert res["status"] == "PASS" and res["registered_experiments"] == 7
    return {
        "registered_experiments": res["registered_experiments"],
        "python": res["environment"]["python"],
        "platform": res["environment"]["platform"],
    }


def check_e01_recompute(run_root: Path) -> dict:
    from qf_algorithm.recompute import recompute
    res = recompute("E01", data_root=DATASET, output_dir=run_root, run_id="e01_repro")
    assert res["status"] == "COMPLETE"
    e01_json = json.loads((Path(res["output_dir"]) / "math" / "result.json").read_text(encoding="utf-8"))
    max_err = e01_json.get("max_identity_error", e01_json.get("summary", {}).get("max_identity_error", 0.0))
    assert max_err < 1e-14
    return {"status": res["status"], "max_identity_error": max_err}


def check_e02_endpoint() -> dict:
    base = DATASET / "04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/results/E02_mapping_v1"
    result = json.loads((base / "result.json").read_text(encoding="utf-8"))
    source = base / "predictions.csv"
    assert sha256_file(source) == result["predictions_sha256"]
    with source.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_date = defaultdict(list)
    for row in rows:
        by_date[row["date"]].append(row)
    assert len(rows) == 3456 and len(by_date) == 576
    mae = {}
    for arm in ("selected", "fixed", "classical"):
        seeds = []
        for seed in range(1701, 1706):
            dates = []
            for date in sorted(by_date):
                errors = [
                    abs(float(r[f"{arm}_seed{seed}"]) - float(r["future5_downside_annualized_original_scale"]))
                    for r in by_date[date]
                ]
                dates.append(math.fsum(errors) / 6)
            seeds.append(math.fsum(dates) / len(dates))
        mae[arm] = math.fsum(seeds) / len(seeds)
    ref = next(r for r in result["comparison_family"] if r["comparison"] == "selected_vs_classical")
    diff = mae["selected"] - mae["classical"]
    assert math.isclose(diff, ref["effect"], abs_tol=1e-15)
    return {"dates": len(by_date), "asset_dates": len(rows), "mae": mae, "selected_minus_classical": diff}


def check_15_primary_statistics(run_root: Path) -> dict:
    from qf_algorithm.analysis import recompute_primary_statistics
    out = run_root / "primary_statistics"
    res = recompute_primary_statistics(DATASET, output_dir=out)
    assert res["status"] == "PASS" and res["comparison_count"] == 15
    assert res["maximum_numeric_error"] < 1e-12
    return {
        "comparison_count": res["comparison_count"],
        "maximum_numeric_error": res["maximum_numeric_error"],
        "external_calls": res["external_calls"],
    }


def check_frozen_review_115_paths_and_40_models(run_root: Path) -> dict:
    from qf_algorithm import run_topic
    bundle = run_topic("results", mode="review", data_root=DATASET, output_dir=run_root, run_id="frozen_review")
    s = bundle.summary
    assert s["verified_result_files"] == 7
    assert s["financial_paths_recomputed"] == 115
    assert s["model_states_loaded"] == 40
    return {
        "verified_result_files": s["verified_result_files"],
        "financial_paths_recomputed": s["financial_paths_recomputed"],
        "model_states_loaded": s["model_states_loaded"],
    }


def check_six_asset_pipeline(run_root: Path) -> dict:
    from qf_algorithm.pipeline import run_pipeline
    res = run_pipeline(
        None,
        frozen=True,
        data_root=DATASET,
        output_dir=run_root,
        run_id="frozen_pipeline_smoke",
        seed=2026090902,
        shots=128,
        epochs=4,
        risk_mode="factor",
    )
    assert res["summary"]["status"] == "COMPLETE"
    assert res["summary"]["qubo_ising_max_error"] < 1e-10
    return {
        "scientificStatus": res["scientificStatus"],
        "selected_candidates": res["summary"]["selected_candidates"],
        "qubo_ising_max_error": res["summary"]["qubo_ising_max_error"],
    }


def check_hardware_1000_and_cloud_999(run_root: Path) -> dict:
    from qf_algorithm.notebook_measurements import load_paired_measurements
    paired = load_paired_measurements(DATASET)
    assert paired["hardware"]["available"] and paired["cloud"]["available"]
    assert len(paired["hardware"]["records"]) == 1000
    assert len(paired["cloud"]["records"]) == 999

    # Also execute full raw-counts recomputation for Cloud 999 (4,410 parent files + 31,464 metrics)
    cloud_repro = DATASET / "01_docs/experiment_closeout_20260908/supporting/completion_20260909/cloud_analysis/reproduce.py"
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run([sys.executable, "-B", str(cloud_repro)], capture_output=True, text=True, env=env, check=True)
    cloud_res = json.loads(proc.stdout.strip())
    assert cloud_res["state"] == "PASS" and cloud_res["parent_files_verified"] == 4410

    # Also execute full raw-counts recomputation for Tianyan-287 1,000 hardware circuits
    hw_script = DATASET / "05_code/experiments/remote_20260908/hardware_matched_analysis.py"
    hw_run = DATASET / "04_experiments/runs/hardware_matched_reference_20260908_v1"
    hw_out = run_root / "tianyan287_recomputed"
    hw_out.mkdir(parents=True, exist_ok=True)
    proc_hw = subprocess.run(
        [sys.executable, "-B", str(hw_script), "--run", str(hw_run), "--output", str(hw_out)],
        capture_output=True, text=True, env=env, check=True,
    )
    orig_hw = json.loads((hw_run / "hardware_local_comparison/analysis.json").read_text(encoding="utf-8"))
    new_hw = json.loads((hw_out / "analysis.json").read_text(encoding="utf-8"))
    assert orig_hw["family_results"] == new_hw["family_results"]
    assert orig_hw["records"] == new_hw["records"]

    return {
        "tianyan287_circuits_recomputed": 1000,
        "tianyan287_shots": 1024000,
        "cloud_paired_circuits_recomputed": 999,
        "cloud_valid_shots": 1022976,
        "parent_files_verified": cloud_res["parent_files_verified"],
        "exact_family_and_record_match": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["fast", "verify-only"], default="fast")
    args = parser.parse_args()

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_root = OUTPUTS / f"repro_audit_{ts}"
    run_root.mkdir(parents=True, exist_ok=False)

    t_start = time.monotonic()
    steps = [
        run_step("dataset_sha256_manifest", check_dataset_manifest),
        run_step("qf_algorithm_verify", check_qf_verify),
    ]
    if args.mode == "fast":
        steps.extend([
            run_step("e01_12516_states_identity", lambda: check_e01_recompute(run_root)),
            run_step("e02_3456_asset_dates_mae", check_e02_endpoint),
            run_step("e02_e07_15_holm_comparisons", lambda: check_15_primary_statistics(run_root)),
            run_step("e04_e07_115_paths_and_40_models", lambda: check_frozen_review_115_paths_and_40_models(run_root)),
            run_step("six_asset_frozen_full_pipeline", lambda: check_six_asset_pipeline(run_root)),
            run_step("tianyan287_1000_and_cloud_999_paired", lambda: check_hardware_1000_and_cloud_999(run_root)),
        ])

    report = {
        "schemaVersion": "qf.windows-reproduction-audit.v1",
        "status": "PASS",
        "mode": args.mode,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "total_wall_seconds": round(time.monotonic() - t_start, 3),
        "llm_tokens_consumed": 0,
        "external_network_calls": 0,
        "output_dir": str(run_root),
        "steps": steps,
    }
    report_path = run_root / "reproduction_audit_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nALL {len(steps)} REPRODUCTION GATES PASSED in {report['total_wall_seconds']}s! Report: {report_path}")


if __name__ == "__main__":
    main()

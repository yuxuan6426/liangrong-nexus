import os, sys
from pathlib import Path
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

def resolve_workspace() -> Path:
    if os.environ.get("QF_WORKSPACE_ROOT"):
        return Path(os.environ["QF_WORKSPACE_ROOT"]).resolve()
    p = Path(__file__).resolve()
    for parent in p.parents:
        if (parent / "dataset").is_dir() and (parent / "engine" / "qf_algorithm").is_dir():
            return parent
    return Path(__file__).resolve().parents[3]

WS_ROOT = resolve_workspace()
ENGINE_SRC = WS_ROOT / "engine" / "qf_algorithm"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))
os.environ.setdefault("QF_DATA_ROOT", str(WS_ROOT / "dataset"))

import argparse, json
import numpy as np
from qf_algorithm.quantum import (
    candidate_catalog, noisy_probabilities, noise_catalog,
    energies, count_metrics, circuit_resources, FEASIBLE, evaluate_candidate,
)
from qf_algorithm.selection import LearningProxy
from qf_algorithm.api import load_json, write_json

def main():
    parser = argparse.ArgumentParser(description="QF XY-QAOA & Noise-Aware QAS Compiler")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_comp = sub.add_parser("compile", help="Compile QAS candidates to QCIS, simulate noise, and rank")
    p_comp.add_argument("--instance", type=Path, default=None)
    p_comp.add_argument("--frozen-index", type=int, default=0)
    p_comp.add_argument("--qaoa-mode", choices=["fixed", "optimize"], default="optimize")
    p_comp.add_argument("--gamma", type=float, default=0.6)
    p_comp.add_argument("--beta", type=float, default=0.25)
    p_comp.add_argument("--noise", choices=["ideal", "low", "medium", "high"], default="low")
    p_comp.add_argument("--shots", type=int, default=1024)
    p_comp.add_argument("--seed", type=int, default=2026090902)
    p_comp.add_argument("--output-dir", type=Path, required=True)

    p_ins = sub.add_parser("inspect-qcis", help="Count gates, 2Q CZs, and logical depth of a QCIS file")
    p_ins.add_argument("--qcis", type=Path, required=True)

    args = parser.parse_args()
    if args.cmd == "inspect-qcis":
        qcis_text = args.qcis.read_text(encoding="utf-8")
        res = circuit_resources(qcis_text)
        lines = [ln.strip() for ln in qcis_text.splitlines() if ln.strip()]
        meas = [ln for ln in lines if ln.startswith("M ")]
        print(json.dumps({
            "status": "PASS",
            "qcis_path": str(args.qcis),
            "instruction_lines": len(lines),
            "measurement_instructions": len(meas),
            "resources": res,
        }, ensure_ascii=False, indent=2))
        return

    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.instance is not None:
        inst = load_json(args.instance)
    else:
        frz = load_json(WS_ROOT / "dataset/04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/quantum_freeze.json")
        inst = dict(frz["instances"][args.frozen_index])

    _, values, penalized, optimum, _ = energies(inst)
    profile = next(p for p in noise_catalog() if p["id"] == args.noise)
    candidates = candidate_catalog()[:6]

    rows = []
    feature_rows = []
    observed_targets = []
    for c in candidates:
        qcis, exact, trace = evaluate_candidate(inst, c, penalized, args.gamma, args.beta, args.qaoa_mode)
        qcis_file = args.output_dir / f"{c['candidate_id']}.qcis"
        qcis_file.write_text(qcis, encoding="utf-8")
        probs = exact if profile["id"] == "ideal" else noisy_probabilities(qcis, profile)
        rng = np.random.default_rng(args.seed + int(c["candidate_id"].split("_")[1]))
        counts = rng.multinomial(args.shots, probs)
        measured = count_metrics({f"{i:06b}": int(n) for i, n in enumerate(counts)}, values, penalized, optimum)
        res_info = circuit_resources(qcis)
        pen_gap = float(probs @ penalized - optimum)
        ideal_gap = float(exact @ penalized - optimum)
        single_q = int(res_info["gate_count"]) - int(res_info["two_qubit_gates"])
        feat = {
            "localValidationLoss": pen_gap,
            "quboObjectiveDegradation": max(0.0, pen_gap - ideal_gap),
            "compiledDepth": float(res_info["logical_depth"]),
            "twoQubitGates": float(res_info["two_qubit_gates"]),
            "swapCount": float(res_info.get("swap_count", 0)),
            "calibrationNoiseProxy": float(res_info["two_qubit_gates"]) * 0.02 + float(single_q) * 0.002,
        }
        feature_rows.append(feat)
        observed_targets.append(pen_gap)
        rows.append({
            "candidate_id": c["candidate_id"],
            "qcis_file": str(qcis_file),
            "depth": res_info["logical_depth"],
            "two_qubit_gates": res_info["two_qubit_gates"],
            "total_gates": res_info["gate_count"],
            "feasible_probability": round(float(probs[FEASIBLE].sum()), 6),
            "penalized_gap": round(pen_gap, 8),
            "best_sampled_gap": round(float(measured["best_sample_gap"]), 8),
            "optimizer_nfev": trace["nfev"],
        })

    proxy = LearningProxy().fit(feature_rows[:4], observed_targets[:4])
    preds = proxy.predict(feature_rows)
    for row, pred in zip(rows, preds):
        row["proxy_predicted_gap"] = round(float(pred), 8)
    ranked = sorted(rows, key=lambda r: r["proxy_predicted_gap"])

    report = {
        "status": "PASS",
        "instance_id": inst.get("instance_id", "CUSTOM"),
        "noise_profile": args.noise,
        "qaoa_mode": args.qaoa_mode,
        "shots_per_candidate": args.shots,
        "exact_optimum": float(optimum),
        "recommended_top_candidate": ranked[0]["candidate_id"],
        "ranked_candidates": ranked,
    }
    write_json(args.output_dir / "qas_compilation_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

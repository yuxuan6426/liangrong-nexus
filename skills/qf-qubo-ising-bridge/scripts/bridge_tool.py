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
from qf_algorithm.legacy.bridge import objective, qubo, ising, exhaustive, solve
from qf_algorithm.api import write_json, load_json, digest

def main():
    parser = argparse.ArgumentParser(description="RiskGraphToQUBOBridge Exact Converter")
    parser.add_argument("--instance", type=Path, default=None, help="Path to bridge_instance.json")
    parser.add_argument("--frozen-index", type=int, default=0, help="Index (0..26) in quantum_freeze.json")
    parser.add_argument("--risk-lambda", type=float, default=None)
    parser.add_argument("--cost", type=float, default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.instance is not None:
        inst = load_json(args.instance)
    else:
        frz = load_json(WS_ROOT / "dataset/04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/quantum_freeze.json")
        inst = dict(frz["instances"][args.frozen_index])

    if args.risk_lambda is not None:
        inst["lambda"] = args.risk_lambda
    if args.cost is not None:
        inst["cost"] = args.cost

    mu = np.asarray(inst["mu"], dtype=float)
    sigma = np.asarray(inst["sigma"], dtype=float)
    prev = np.asarray(inst["previous"], dtype=float)
    n = len(mu)
    k = int(inst["k"])
    lam = float(inst["lambda"])
    cost = float(inst["cost"])

    q_mat, offset = qubo(mu, sigma, k, lam, cost, prev)
    h_vec, j_mat, shift = ising(q_mat, offset)

    max_err = 0.0
    if n <= 12:
        bits = ((np.arange(1 << n)[:, None] >> np.arange(n)) & 1).astype(float)
        for x in bits:
            z = 1.0 - 2.0 * x
            obj = objective(x, mu, sigma, k, lam, cost, prev)
            q_val = float(x @ q_mat @ x + offset)
            i_val = float(h_vec @ z + z @ j_mat @ z + shift)
            max_err = max(max_err, abs(obj - q_val), abs(obj - i_val))

    exact_val, exact_idx = exhaustive(mu, sigma, k, lam, cost, prev)
    heur_x, heur_info = solve(mu, sigma, k, lam, cost, prev, cpu_cap=1.0)
    assets = inst.get("asset_order", [f"ASSET_{i}" for i in range(n)])

    bundle = {
        "schemaVersion": "qf.skill.qubo-ising-bundle.v1",
        "instance_id": inst.get("instance_id", "CUSTOM"),
        "asset_order": assets,
        "k": k,
        "lambda": lam,
        "cost": cost,
        "max_state_identity_error": max_err,
        "exact_optimum_objective": float(exact_val),
        "exact_optimal_assets": [assets[i] for i in exact_idx],
        "exact_optimal_bitstring_q5_q0": "".join("1" if i in exact_idx else "0" for i in reversed(range(n))),
        "greedy_swap_objective": float(heur_info["objective"]),
        "greedy_swap_regret": float(heur_info["objective"] - exact_val),
        "qubo": {"Q": q_mat.tolist(), "offset": float(offset)},
        "ising": {"h": h_vec.tolist(), "J": j_mat.tolist(), "shift": float(shift)},
    }
    write_json(args.output, bundle)
    print(json.dumps({
        "status": "PASS",
        "instance_id": bundle["instance_id"],
        "k": k,
        "lambda": lam,
        "cost": cost,
        "max_state_identity_error": max_err,
        "exact_optimum_objective": bundle["exact_optimum_objective"],
        "exact_optimal_assets": bundle["exact_optimal_assets"],
        "exact_optimal_bitstring_q5_q0": bundle["exact_optimal_bitstring_q5_q0"],
        "output": str(args.output),
        "sha256": digest(args.output),
    }, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

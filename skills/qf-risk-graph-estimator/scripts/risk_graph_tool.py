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

import argparse, json, shutil
import numpy as np
from qf_algorithm.pipeline import run_pipeline
from qf_algorithm.api import load_json

def main():
    parser = argparse.ArgumentParser(description="QF Risk Graph & Quantum Feature Estimator")
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--frozen", action="store_true")
    parser.add_argument("--risk-mode", choices=["factor", "shrinkage", "quantum_specific"], default="factor")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--seed", type=int, default=2026090902)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    parent_out = args.output_dir.resolve().parent
    run_id = args.output_dir.resolve().name
    if (parent_out / run_id).exists():
        shutil.rmtree(parent_out / run_id)

    res = run_pipeline(
        args.input,
        frozen=args.frozen,
        data_root=WS_ROOT / "dataset",
        output_dir=parent_out,
        run_id=run_id,
        seed=args.seed,
        shots=128,
        epochs=args.epochs,
        risk_mode=args.risk_mode,
    )
    run_dir = Path(res["output_dir"])
    risk_art = load_json(run_dir / "risk_artifact.json")
    bridge_inst = load_json(run_dir / "bridge_instance.json")
    sigma = np.asarray(bridge_inst["sigma"], dtype=float)
    eigvals = np.linalg.eigvalsh(sigma)

    summary = {
        "status": "PASS",
        "risk_mode": args.risk_mode,
        "assets": bridge_inst["asset_order"],
        "mu": [round(float(x), 8) for x in bridge_inst["mu"]],
        "sigma_min_eigenvalue": float(eigvals.min()),
        "sigma_max_eigenvalue": float(eigvals.max()),
        "sdk_state_evolutions": res["summary"].get("sdk_evolutions"),
        "bridge_instance_path": str(run_dir / "bridge_instance.json"),
        "risk_artifact_path": str(run_dir / "risk_artifact.json"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

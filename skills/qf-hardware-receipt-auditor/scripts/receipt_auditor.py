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

import argparse, json, math
import numpy as np
from qf_algorithm.notebook_measurements import load_paired_measurements

def main():
    parser = argparse.ArgumentParser(description="QF Quantum Hardware & Cloud Receipt Auditor")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_arc = sub.add_parser("archived", help="Verify and summarize archived Tianyan-287 & Cloud-999 paired measurements")
    p_arc.add_argument("--family", choices=["all", "message", "qaoa"], default="all")

    p_cid = sub.add_parser("inspect-circuit", help="Inspect a specific circuit_id in the archived paired dataset")
    p_cid.add_argument("--circuit-id", required=True)

    p_cus = sub.add_parser("custom", help="Audit a custom measurement counts JSON")
    p_cus.add_argument("--receipt", type=Path, required=True, help="JSON with {'shots': int, 'counts': {'010101': n, ...}, optional 'ideal_probabilities': [64 floats]}")
    p_cus.add_argument("--k-hot", type=int, default=3)

    args = parser.parse_args()
    if args.cmd == "archived":
        m = load_paired_measurements(WS_ROOT / "dataset")
        hw = m["hardware"]
        cl = m["cloud"]
        fams = ["message", "qaoa"] if args.family == "all" else [args.family]
        out = {
            "status": "PASS",
            "hardware_available": hw["available"],
            "cloud_available": cl["available"],
            "hardware_total_circuits": len(hw["records"]),
            "cloud_valid_circuits": len(cl["records"]),
            "cross_table_checks_passed": int((m["paired_checks"]["status"] == "PASS").sum()),
            "families": {},
        }
        for f in fams:
            hm = hw["summary"]["family_results"][f]["metrics"]
            cm = cl["summary"]["family_results"][f]["metrics"]
            out["families"][f] = {
                "hardware_vs_ideal_tv": hm["hardware_vs_ideal_tv"],
                "hardware_vs_local_noise_tv": hm["hardware_vs_local_noise_tv"],
                "cloud_vs_local_noise_tv": cm["cloud_vs_local_noise_tv"],
                "hardware_feasible_k3": hm.get("hardware_feasible_k3"),
                "cloud_feasible_k3": cm.get("cloud_feasible_k3"),
            }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif args.cmd == "inspect-circuit":
        m = load_paired_measurements(WS_ROOT / "dataset")
        df = m["hardware"]["records"]
        hit = df[df["circuit_id"] == args.circuit_id]
        if hit.empty:
            sample_ids = df["circuit_id"].head(5).tolist()
            raise ValueError(f"circuit_id '{args.circuit_id}' not found; examples: {sample_ids}")
        row = hit.iloc[0].to_dict()
        print(json.dumps({"status": "PASS", "record": row}, ensure_ascii=False, indent=2))
    else:
        doc = json.loads(args.receipt.read_text(encoding="utf-8"))
        shots = int(doc["shots"])
        counts = doc["counts"]
        total = sum(int(v) for v in counts.values())
        if total != shots:
            raise ValueError(f"Shots conservation failed: sum(counts)={total} != shots={shots}")
        nbits = len(next(iter(counts)))
        vec = np.zeros(1 << nbits, dtype=float)
        for k_str, c_val in counts.items():
            if len(k_str) != nbits or set(k_str) - {"0", "1"}:
                raise ValueError(f"Invalid bitstring key: {k_str}")
            vec[int(k_str[::-1], 2)] = int(c_val) / shots
        feasible_mask = np.array([i.bit_count() == args.k_hot for i in range(1 << nbits)])
        res = {
            "status": "PASS",
            "n_qubits": nbits,
            "shots_conserved": shots,
            "unique_bitstrings_observed": len(counts),
            "k_hot_target": args.k_hot,
            "feasible_probability": float(vec[feasible_mask].sum()),
        }
        if "ideal_probabilities" in doc:
            ideal = np.asarray(doc["ideal_probabilities"], dtype=float)
            tv = float(np.abs(vec - ideal).sum() / 2.0)
            h2 = float(np.square(np.sqrt(vec) - np.sqrt(ideal)).sum() / 2.0)
            res["tv_vs_ideal"] = tv
            res["h2_vs_ideal"] = h2
            res["hellinger_vs_ideal"] = math.sqrt(max(0.0, h2))
        print(json.dumps(res, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

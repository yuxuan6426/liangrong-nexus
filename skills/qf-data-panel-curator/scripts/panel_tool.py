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

import argparse, hashlib, json
import numpy as np
import pandas as pd
from qf_algorithm.data import load_panel, validate_panel, from_returns
from qf_algorithm.api import write_json, digest

def main():
    parser = argparse.ArgumentParser(description="QF Financial Panel Curator CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export", help="Export frozen or synthetic 6-asset panel")
    p_exp.add_argument("--mode", choices=["frozen", "synthetic"], default="frozen")
    p_exp.add_argument("--seed", type=int, default=2026090902)
    p_exp.add_argument("--output", type=Path, required=True)

    p_val = sub.add_parser("validate", help="Validate existing normalized panel JSON")
    p_val.add_argument("--input", type=Path, required=True)

    p_csv = sub.add_parser("from-csv", help="Convert 6-asset return CSV to qf.normalized-panel.v2")
    p_csv.add_argument("--csv", type=Path, required=True)
    p_csv.add_argument("--data-epoch", default="custom-csv-panel-v1")
    p_csv.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()
    if args.cmd == "export":
        doc = load_panel(frozen=(args.mode == "frozen"), data_root=WS_ROOT / "dataset", seed=args.seed)
        write_json(args.output, doc)
        out = {
            "status": "PASS",
            "mode": args.mode,
            "data_epoch": doc["data_epoch"],
            "assets": doc["asset_order"],
            "dates": len(doc["dates"]),
            "date_range": [doc["dates"][0], doc["dates"][-1]],
            "output": str(args.output),
            "sha256": digest(args.output),
        }
    elif args.cmd == "validate":
        doc = json.loads(args.input.read_text(encoding="utf-8"))
        arrays = validate_panel(doc)
        out = {
            "status": "PASS",
            "data_epoch": doc["data_epoch"],
            "assets": doc["asset_order"],
            "dates": len(doc["dates"]),
            "feature_tensor_shape": list(arrays["features"].shape),
            "valid_label_rows": int(arrays["label_valid"].all(axis=1).sum()),
            "sha256": digest(args.input),
        }
    else:
        df = pd.read_csv(args.csv)
        if "date" not in df.columns:
            raise ValueError("CSV must contain a 'date' column plus 6 asset return columns")
        df = df.sort_values("date").reset_index(drop=True)
        asset_cols = [c for c in df.columns if c != "date"][:6]
        if len(asset_cols) != 6:
            raise ValueError(f"Expected 6 asset columns, got {len(asset_cols)}")
        close_r = df[asset_cols].to_numpy(dtype=float)
        doc = from_returns(
            df["date"].astype(str).tolist(),
            asset_cols,
            close_r,
            close_r,
            data_epoch=args.data_epoch,
            provenance={"source_csv": str(args.csv.resolve()), "source_sha256": digest(args.csv)},
        )
        write_json(args.output, doc)
        out = {
            "status": "PASS",
            "data_epoch": doc["data_epoch"],
            "assets": asset_cols,
            "dates": len(doc["dates"]),
            "output": str(args.output),
            "sha256": digest(args.output),
        }
    print(json.dumps(out, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

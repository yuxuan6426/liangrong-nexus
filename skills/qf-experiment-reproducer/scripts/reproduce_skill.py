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

import argparse, json, subprocess
from datetime import datetime, timezone
from qf_algorithm.analysis import recompute_primary_statistics
from qf_algorithm.recompute import recompute

def main():
    parser = argparse.ArgumentParser(description="QF Zero-Token Experiment Reproducer Skill")
    parser.add_argument("--target", choices=["statistics", "E01", "full-audit"], default="statistics")
    args = parser.parse_args()

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_base = WS_ROOT / "outputs" / f"skill_repro_{args.target}_{ts}"

    if args.target == "statistics":
        res = recompute_primary_statistics(WS_ROOT / "dataset", output_dir=out_base)
        md_lines = [
            "| 实验 | 对比项 | 效应量 (Effect) | 95% 置信区间 | 原始 p | Holm p | 最大复算误差 |",
            "|---|---|---:|---|---:|---:|---:|",
        ]
        for r in res["comparisons"]:
            ci = f"[{r['ci95'][0]:.6g}, {r['ci95'][1]:.6g}]"
            md_lines.append(
                f"| {r['experiment']} | `{r['comparison']}` | {r['effect']:.6g} | {ci} | {r['p_raw']:.4g} | {r['p_holm']:.4g} | {r['maximum_numeric_error']:.2e} |"
            )
        md_path = out_base / "primary_15_comparisons.md"
        md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
        print(json.dumps({
            "status": "PASS",
            "comparison_count": res["comparison_count"],
            "maximum_numeric_error": res["maximum_numeric_error"],
            "markdown_table_path": str(md_path),
            "json_report_path": str(out_base / "primary_statistics.json"),
        }, ensure_ascii=False, indent=2))
    elif args.target == "E01":
        res = recompute("E01", data_root=WS_ROOT / "dataset", output_dir=out_base, run_id=f"e01_{ts}")
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        proc = subprocess.run(
            [sys.executable, "-B", str(WS_ROOT / "scripts" / "reproduce_all.py"), "--mode", "fast"],
            capture_output=True, text=True, check=True,
        )
        print(proc.stdout)

if __name__ == "__main__":
    main()

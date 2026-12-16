"""End-to-end automated verification for all Q-Fintelligence Agent Skills on Windows."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills"
EXPECTED_SKILLS = [
    "qf-data-panel-curator",
    "qf-risk-graph-estimator",
    "qf-qubo-ising-bridge",
    "qf-qaoa-qas-compiler",
    "qf-hardware-receipt-auditor",
    "qf-experiment-reproducer",
    "bocha-web-search",
]


def run_cli(script_rel: str, *args: str) -> dict:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["QF_WORKSPACE_ROOT"] = str(ROOT)
    env["QF_DATA_ROOT"] = str(ROOT / "dataset")
    proc = subprocess.run(
        [sys.executable, "-B", str(SKILLS_DIR / script_rel), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=90,
        check=True,
    )
    return json.loads(proc.stdout)


def test_all_skill_frontmatters_valid():
    for slug in EXPECTED_SKILLS:
        md_path = SKILLS_DIR / slug / "SKILL.md"
        assert md_path.is_file(), f"Missing SKILL.md for {slug}"
        text = md_path.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
        assert m is not None, f"Invalid YAML frontmatter in {slug}/SKILL.md"
        fm = m.group(1)
        assert f"name: {slug}" in fm
        assert "description:" in fm


def test_skill_1_panel_curator(tmp_path: Path):
    out_panel = tmp_path / "frozen_panel.json"
    res = run_cli("qf-data-panel-curator/scripts/panel_tool.py", "export", "--mode", "frozen", "--output", str(out_panel))
    assert res["status"] == "PASS"
    assert res["dates"] == 164 and len(res["assets"]) == 6

    val = run_cli("qf-data-panel-curator/scripts/panel_tool.py", "validate", "--input", str(out_panel))
    assert val["status"] == "PASS" and val["sha256"] == res["sha256"]


def test_skill_2_and_3_risk_graph_and_bridge(tmp_path: Path):
    risk_dir = tmp_path / "risk_run"
    r_res = run_cli(
        "qf-risk-graph-estimator/scripts/risk_graph_tool.py",
        "--frozen", "--risk-mode", "quantum_specific", "--epochs", "4", "--output-dir", str(risk_dir),
    )
    assert r_res["status"] == "PASS"
    assert r_res["sigma_min_eigenvalue"] > 0

    qubo_out = tmp_path / "qubo_bundle.json"
    b_res = run_cli(
        "qf-qubo-ising-bridge/scripts/bridge_tool.py",
        "--instance", r_res["bridge_instance_path"], "--risk-lambda", "5.0", "--output", str(qubo_out),
    )
    assert b_res["status"] == "PASS"
    assert b_res["max_state_identity_error"] < 1e-14
    assert len(b_res["exact_optimal_assets"]) == 3


def test_skill_4_qaoa_qas_compiler(tmp_path: Path):
    qas_dir = tmp_path / "qas_out"
    q_res = run_cli(
        "qf-qaoa-qas-compiler/scripts/qaoa_qas_tool.py",
        "compile", "--frozen-index", "0", "--qaoa-mode", "fixed", "--noise", "low", "--shots", "256", "--output-dir", str(qas_dir),
    )
    assert q_res["status"] == "PASS"
    assert len(q_res["ranked_candidates"]) == 6
    qcis_path = q_res["ranked_candidates"][0]["qcis_file"]

    ins_res = run_cli("qf-qaoa-qas-compiler/scripts/qaoa_qas_tool.py", "inspect-qcis", "--qcis", qcis_path)
    assert ins_res["status"] == "PASS"
    assert ins_res["resources"]["two_qubit_gates"] > 0


def test_skill_5_hardware_receipt_auditor(tmp_path: Path):
    arc = run_cli("qf-hardware-receipt-auditor/scripts/receipt_auditor.py", "archived", "--family", "qaoa")
    assert arc["status"] == "PASS"
    assert arc["hardware_total_circuits"] == 1000 and arc["cloud_valid_circuits"] == 999

    sample_receipt = tmp_path / "sample_counts.json"
    sample_receipt.write_text(json.dumps({
        "shots": 100,
        "counts": {"111000": 60, "011100": 30, "110000": 10},
    }), encoding="utf-8")
    cus = run_cli("qf-hardware-receipt-auditor/scripts/receipt_auditor.py", "custom", "--receipt", str(sample_receipt))
    assert cus["status"] == "PASS"
    assert abs(cus["feasible_probability"] - 0.9) < 1e-12


def test_skill_6_experiment_reproducer():
    rep = run_cli("qf-experiment-reproducer/scripts/reproduce_skill.py", "--target", "statistics")
    assert rep["status"] == "PASS"
    assert rep["comparison_count"] == 15
    assert rep["maximum_numeric_error"] < 1e-12
    assert Path(rep["markdown_table_path"]).is_file()

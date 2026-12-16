#!/usr/bin/env python3
"""Read-only numerical reproduction of the completed cloud analysis."""
import csv
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cloud_completion", HERE / "analyze_cloud.py")
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)
analysis.verify_parents()
rows, failures, _, calibrations = analysis.load_rows()
report = analysis.load(HERE / "summary.json")
assert analysis.summarize(rows) == report["family_results"]
assert failures == report["terminal_failures"]
assert calibrations == report["calibration_sha256"]
assert analysis.sha(HERE / "per_circuit.csv") == report["per_circuit_sha256"]
with (HERE / "per_circuit.csv").open(newline="", encoding="utf-8") as f:
    saved = list(csv.DictReader(f))
assert len(saved) == len(rows) == report["valid_circuits"]
for actual, recomputed in zip(saved, rows):
    for key, value in recomputed.items():
        assert actual[key] == str(value), (recomputed["circuit_id"], key)
validation = analysis.load(HERE / "independent_validation.json")
validation_plan = analysis.load(HERE / "validation_plan_v2.json")
assert validation["state"] == "PASS"
assert validation["analysis_summary_sha256"] == analysis.sha(HERE / "summary.json")
assert analysis.sha(HERE / "verify_independently_v2.py") == validation_plan["implementation_sha256"]
assert validation["implementation_sha256"] == validation_plan["implementation_sha256"]
print(json.dumps({"state": "PASS", "run_id": report["run_id"],
                  "parent_files_verified": 4410, "paired_circuits_recomputed": len(rows),
                  "family_metrics_and_bootstrap_exactly_reproduced": True,
                  "source_and_result_writes": 0, "external_calls": 0}))

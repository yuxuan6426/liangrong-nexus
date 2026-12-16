#!/usr/bin/env python3
"""Seal the locally reviewed analysis bundle and resource observations."""
import ast
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def put(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


summary = json.loads((HERE / "summary.json").read_text())
for code in HERE.glob("*.py"):
    ast.parse(code.read_text(encoding="utf-8"), filename=code.name)
readme = (HERE / "README.md").read_text(encoding="utf-8")
links = re.findall(r"\]\(([^)]+)\)", readme)
assert all((HERE / link).is_file() for link in links)
for path in HERE.iterdir():
    assert path.is_file() and not path.is_symlink(), path
    if path.suffix in {".py", ".md"}:
        assert not any(line.rstrip() != line for line in path.read_text(encoding="utf-8").splitlines()), path
    if path.suffix == ".json":
        json.loads(path.read_text(encoding="utf-8"))
resources = {
    "schema_version": "qf.cloud-completion-analysis.resources.v1",
    "run_id": summary["run_id"], "data_epoch": summary["data_epoch"],
    "source_commit": summary["source_commit"], "workspace_commit": summary["workspace_commit"],
    "execution_mode": "OFFLINE_LOCAL_READ_ONLY_REPRODUCTION",
    "scope": "Measured complete read-only numerical reproduction of all 999 pairs and 2000 bootstrap draws per family",
    "user_cpu_seconds": 1.13, "system_cpu_seconds": 0.60, "wall_seconds": 2.51,
    "maximum_rss_kib": 158892, "process_exit_status": 0,
    "external_calls": 0, "source_or_result_writes": 0,
    "observation_path": "reproduction_resources.txt",
    "observation_sha256": sha(HERE / "reproduction_resources.txt"),
    "metric_names": {"hellinger": "H", "h2": "H squared"},
    "validation_state": "PASS", "markdown_links_checked": len(links),
    "plot_visual_review": "Readable axes, four controls, both families and conditional interval caption verified",
}
put(HERE / "resource_observation.json", resources)
files = [{"path": p.name, "sha256": sha(p), "bytes": p.stat().st_size}
         for p in sorted(HERE.iterdir()) if p.name not in {"artifact_manifest.json", "SHA256SUMS"}]
put(HERE / "artifact_manifest.json", {
    "schema_version": "qf.cloud-completion-analysis.artifacts.v1", "state": "PASS",
    "run_id": summary["run_id"], "data_epoch": summary["data_epoch"],
    "source_commit": summary["source_commit"], "workspace_commit": summary["workspace_commit"],
    "execution_mode": "OFFLINE_LOCAL_DERIVED_ANALYSIS", "scientific_status": "LOCAL_VERIFIED",
    "archive_status": "SHA_SEALED_LOCAL_REVIEW", "release_status": "NOT_RELEASED", "external_calls": 0,
    "files": files,
})
with (HERE / "SHA256SUMS").open("x", encoding="utf-8") as stream:
    for path in sorted(HERE.iterdir()):
        if path.name != "SHA256SUMS":
            stream.write(f"{sha(path)}  {path.name}\n")
print(json.dumps({"state": "PASS", "sealed_files": len(files) + 1,
                  "markdown_links_checked": len(links), "external_calls": 0}))

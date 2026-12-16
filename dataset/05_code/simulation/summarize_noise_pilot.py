"""Deterministic CSV projections of frozen noise results; never rerun physics."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from collections import defaultdict
from statistics import mean, median


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    run = args.run.resolve()
    results = run / "results"
    exact = [json.loads(line) for line in (results / "probabilities.jsonl").read_text().splitlines()]
    output = run / "analysis"
    output.mkdir(exist_ok=False)

    def csv_new(name, rows):
        with (output / name).open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    flat = []
    candidate_groups = defaultdict(list)
    qaoa = []
    for row in exact:
        m = row["metrics"]
        item = {k: row[k] for k in ["configId", "circuitId", "profile", "strength"]}
        item.update({k: m.get(k, "") for k in ["tvdToIdeal", "classicalFidelityToIdeal", "quantumFidelityToIdealBeforeReadout",
                    "purityBeforeReadout", "meanAbsoluteZBias", "frozenReadoutMeanAbsoluteDrift",
                    "sixChooseThreeFeasibleProbability", "ownQuboExpectedCost"]})
        flat.append(item)
        if row["circuitId"].startswith("C") and not row["circuitId"].startswith("CAL"):
            candidate_groups[(row["profile"], row["strength"])].append(row)
        if row["circuitId"].startswith("QAOA"):
            qaoa.append(item)
    csv_new("circuit_noise_metrics.csv", flat)
    csv_new("qaoa_noise_metrics.csv", qaoa)
    aggregates = []
    for (profile, strength), rows in sorted(candidate_groups.items()):
        aggregates.append({"profile": profile, "strength": strength, "fixedCandidateCount": len(rows),
                           "medianTvdToIdeal": median(r["metrics"]["tvdToIdeal"] for r in rows),
                           "meanTvdToIdeal": mean(r["metrics"]["tvdToIdeal"] for r in rows),
                           "meanAbsoluteZBias": mean(r["metrics"]["meanAbsoluteZBias"] for r in rows),
                           "meanFrozenReadoutAbsoluteDrift": mean(r["metrics"]["frozenReadoutMeanAbsoluteDrift"] for r in rows)})
    csv_new("candidate_noise_summary.csv", aggregates)
    shot_groups = defaultdict(list)
    with (results / "samples.jsonl").open() as f:
        for line in f:
            row = json.loads(line)
            if row["configId"].startswith("C") and not row["configId"].startswith("CAL"):
                shot_groups[row["shots"]].append(row)
    shots = [{"shots": budget, "numericalReplicateCount": len(rows),
              "meanTvdSamplingError": mean(r["tvdToExactNoisy"] for r in rows),
              "meanAbsoluteZSamplingError": mean(r["meanAbsoluteZSamplingError"] for r in rows)}
             for budget, rows in sorted(shot_groups.items())]
    csv_new("shots_sensitivity.csv", shots)
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    metadata = {"schemaVersion": "qf.local-noise-analysis.v1", "scope": "Descriptive fixed-circuit summaries; no significance or generalization claim",
                "parentHashes": {p.name: sha(p) for p in [results / "probabilities.jsonl", results / "samples.jsonl"]},
                "implementationSha256": sha(Path(__file__)), "outputHashes": {p.name: sha(p) for p in sorted(output.glob("*.csv"))}}
    (output / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps({"shotsSensitivity": shots, "candidateDepolarizing": [r for r in aggregates if r["profile"] == "depolarizing"],
                      "qaoaFull": [r for r in qaoa if r["circuitId"] == "QAOA_full" and r["profile"] in ["ideal", "depolarizing"]]}, indent=2))


if __name__ == "__main__":
    main()

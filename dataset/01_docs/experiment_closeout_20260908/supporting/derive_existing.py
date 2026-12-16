"""Read-only derivations of already completed E01/E04/E05/E06 evidence.

Writes new supporting artifacts only. No optimizer, training, provider call, or
new significance test; all newly summarized effects are post-result diagnostics.
"""
from pathlib import Path
from collections import defaultdict
import hashlib
import json
import math
import os
import resource
import sys
import time
from datetime import datetime, timezone
import numpy as np

ROOT=Path(__file__).resolve().parents[3]
DATA=ROOT/"04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results"
OUT=Path(__file__).resolve().parent
SOURCES={}
START_CPU=time.process_time()
BUDGET={"cpu_slots":1,"cpu_seconds_max":1200,"memory_mib_max":1024,"external_calls":0,"new_model_fits":0,"new_solver_calls":0}
METHODS=("classical_factor","selected_factor","selected_shrinkage","selected_readout_risk")
def canonical(d): return (json.dumps(d,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
def sha(raw): return hashlib.sha256(raw).hexdigest()
def require(c,e):
    if not c: raise ValueError(e)
def check_resource():
    require(time.process_time()-START_CPU<BUDGET["cpu_seconds_max"],"CPU_BUDGET")
    require(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024<BUDGET["memory_mib_max"],"MEMORY_BUDGET")
def bytes_of(path,expected=None):
    path=Path(path);raw=path.read_bytes();digest=sha(raw)
    require(expected is None or digest==expected,"SOURCE_SHA_"+str(path))
    SOURCES[str(path.relative_to(ROOT))]={"sha256":digest,"bytes":len(raw)}
    return raw
def read(path,expected=None): return json.loads(bytes_of(path,expected))
def write_once(name,d):
    with (OUT/name).open("xb") as f: f.write(canonical(d))
    return sha((OUT/name).read_bytes())
def mean(values): return float(np.mean(values))
def exact_and_resources():
    r=read(DATA/"results/E01_math_v1/result.json")
    spaces=math.comb(300,5)
    return {"E04_small_common_objective":{"evidence_group":"E01","cases":len(r["cases"]),
       "maximum_identity_error":r["maximum_identity_error"],"maximum_exact_heuristic_regret":max(c["heuristic_gap"] for c in r["cases"]),
       "total_binary_states":r["total_binary_states"],"all_perturbation_bounds_hold":r["all_perturbation_bounds_hold"],
       "scope":"SYNTHETIC_2_TO_10_ASSET_EXHAUSTIVE_CASES"},
       "E05_300_choose_5_resource_estimate":{"scope":"THEORETICAL_ENCODING_AND_DENSE_SIMULATION_STORAGE_ONLY","feasible_states":spaces,
       "encoding_minimum_qubits":math.ceil(math.log2(spaces)),
       "five_index_register_qubits":5*math.ceil(math.log2(300)),"binary_occupancy_qubits":300,
       "dense_complex128_statevector_bytes":{"35_qubits":16*2**35,"45_qubits":16*2**45,"300_qubits":16*2**300},
       "caveat":"35 is only an information lower bound; preparation, objective oracle, constraint, routing and ancilla costs are excluded.",
       "actual_E05":{"qubits":6,"cardinality":3,"feasible_states":math.comb(6,3),"amplitudes":64,"statevector_bytes":1024}}}
def quantum_secondary():
    s5=read(DATA/"e05_summary.json");s6=read(DATA/"e06_summary.json");selection=read(DATA/"e06_selection.json")
    units5=defaultdict(list);units6=defaultdict(list);train5=train6=0;resources6=defaultdict(list)
    for experiment,summary in (("E05",s5),("E06",s6)):
      for jid,expected in summary["result_shas"].items():
        r=read(DATA/"quantum_units"/jid/"result.json",expected);check_resource()
        require(r["status"]=="COMPLETE","UNIT_STATUS")
        at_cap=r["optimization"]["analytic_evolutions"]>=r["optimization"]["max_evaluations"]
        if experiment=="E05":
          train5+=at_cap
          for rec in r["records"]:
            require(sum(rec["quantum_counts"].values())==sum(rec["uniform_counts"].values())==rec["shots"],"E05_SHOTS")
            units5[(r["candidate"]["depth"],rec["shots"])].append(rec)
        else:
          train6+=at_cap
          if r["job"]["role"]!="evaluation":continue
          strategy=r["job"]["strategy"];resources6[strategy].append(r["circuit_resources"])
          for rec in r["records"]:
            require(sum(rec["counts"].values())==rec["metrics"]["shots"]==1024,"E06_SHOTS")
            units6[(strategy,rec["profile_id"])].append(rec)
    e5=[]
    for (depth,shots),rows in sorted(units5.items()):
      metrics={method:{key:mean([r[method][key] for r in rows]) for key in
          ["conditional_feasible_gap","feasible_probability","best_sample_gap","optimal_state_probability","unique_states"]} for method in ["quantum","uniform"]}
      e5.append({"depth":depth,"shots":shots,"unit_count":len(rows),"metrics":metrics})
    e6=[]
    for (strategy,profile),rows in sorted(units6.items()):
      metrics={k:mean([r["metrics"][k] for r in rows]) for k in
          ["penalized_expected_gap","conditional_feasible_gap","feasible_probability","best_sample_gap","optimal_state_probability","unique_states"]}
      metrics.update(analytic_penalized_gap=mean([r["analytic_penalized_gap"] for r in rows]),
                     total_variation_from_ideal=mean([r["tv_from_ideal"] for r in rows]),
                     distribution_retention_one_minus_tv=1-mean([r["tv_from_ideal"] for r in rows]))
      e6.append({"strategy":strategy,"noise_profile":profile,"unit_count":len(rows),"metrics":metrics})
    pareto=[]
    for strategy,rows in sorted(resources6.items()):
      means={k:mean([r[k] for r in rows]) for k in ["gate_count","two_qubit_gates","logical_depth","swap_count"]}
      means["mean_penalized_expected_gap"]=mean([r["metrics"]["penalized_expected_gap"] for (s,p),vs in units6.items() if s==strategy for r in vs])
      pareto.append({"strategy":strategy,"candidate_ids":selection["selected"][strategy],"evaluated_parameter_units":len(rows),**means})
    objectives=["mean_penalized_expected_gap","two_qubit_gates","logical_depth"]
    for row in pareto:
      row["nondominated_among_three_frozen_strategies"]=not any(other is not row and all(other[k]<=row[k] for k in objectives) and any(other[k]<row[k] for k in objectives) for other in pareto)
    return {"E05":{"primary_depth":3,"primary_shots":4096,"secondary_table":e5,"optimizer_evaluation_cap_count":train5,"unit_count":len(s5["result_shas"])},
            "E06":{"strategy_profile_table":e6,"quality_resource_table":pareto,"optimizer_evaluation_cap_count":train6,
              "unit_count":len(s6["result_shas"]),"resource_scope":"LOGICAL_NATIVE_QCIS_BEFORE_DEVICE_ROUTING",
              "distribution_retention_definition":"1-TV(P_noisy,P_ideal); descriptive distribution retention, not optimizer approximation ratio",
              "inference":"DESCRIPTIVE_POST_RESULT_SUMMARY_NO_NEW_P_VALUES"}}
def objective(selected,mu,sigma,previous,outside,cost=.001,lam=10,k=5):
    w=np.zeros(len(mu));w[list(selected)]=1/k
    return float(-mu@w+lam*w@sigma@w+cost*np.abs(w-previous).sum()+cost*outside)
def common_objective():
    report=read(DATA/"finance_actions_v2/report_E04.json")
    freeze=read(DATA/"finance_actions_v2/freeze.json")
    require(report["lambda"]==10 and freeze["primary_cost"]==.001,"COMMON_OBJECTIVE_SETTINGS")
    graphs=read(DATA/"stock_v1/graph_manifest.json")
    graphmap={r["index"]:r for r in graphs["records"]}
    partitions=DATA/"finance_v1/prediction_partitions"
    pm=read(partitions/"manifest.json",freeze["reused_prediction_partition"]["sha256"])
    ledgers={};predictions={};indices=None
    for seed in range(1701,1706):
      for method in METHODS:
        jid=f"ca_v2__E04_test_{method}_s{seed}_lselected_c001000"
        p=DATA/"finance_actions_v2/paths"/jid
        r=read(p/"result.json",report["result_shas"][jid])
        ledger=read(p/"ledger.json",r["ledger_sha256"])
        records=ledger["signal_records"]
        ledgers[(seed,method)]={x["signal_index"]:x for x in records}
        seq=[x["signal_index"] for x in records]
        require(indices is None or seq==indices,"SIGNAL_AXES")
        indices=seq
        if method=="classical_factor":
          binding=r["common_prediction_source"];path=partitions/binding["path"]
          require(any(x["path"]==binding["path"] and x["sha256"]==binding["sha256"] for x in pm["records"]),"PREDICTION_MANIFEST")
          bytes_of(path,binding["sha256"])
          with np.load(path,allow_pickle=False) as z: predictions[seed]={k:z[k] for k in ("assets","mu","date_indices")}
          require(predictions[seed]["date_indices"].tolist()==indices,"PREDICTION_DATES")
    values=[];max_original_error=0
    for position,index in enumerate(indices):
      check_resource();record=graphmap[index];path=DATA/"stock_v1"/record["path"];bytes_of(path,record["sha256"])
      with np.load(path,allow_pickle=False) as z: axis=z["asset_indices"];assets=z["assets"];sigma=z["Sigma"]
      local={int(a):i for i,a in enumerate(axis)}
      for seed in range(1701,1706):
        require(np.array_equal(predictions[seed]["assets"][position],assets),"ASSET_AXIS")
        mu=predictions[seed]["mu"][position]
        reference=ledgers[(seed,"classical_factor")][index]
        require(sha(canonical(mu.tolist()))==reference["mu_sha256"] and sha(canonical(sigma.tolist()))==reference["Sigma_sha256"],"COEFFICIENT_BINDING")
        previous_map={r["asset_index"]:r["weight"] for r in reference["previous_weights_signal"]}
        previous=np.array([previous_map.get(int(a),0.) for a in axis])
        outside=reference["outside_active_axis_weight"]
        scores={}
        for method in METHODS:
          signal=ledgers[(seed,method)][index]
          require(signal["day_sha256"]==record["sha256"],"SIGNAL_DAY_BINDING")
          picks=[local[a] for a in signal["priority_global"]]
          require(len(picks)==len(set(picks))<=5,"TARGET_BASKET")
          old={r["asset_index"]:r["weight"] for r in signal["previous_weights_signal"]}
          ownprevious=np.array([old.get(int(a),0.) for a in axis])
          recomputed=objective(picks,mu,sigma,ownprevious,signal["outside_active_axis_weight"])
          error=abs(recomputed-signal["common_coefficient_objective"])
          max_original_error=max(max_original_error,error);require(error<1e-10,"ORIGINAL_COMMON_SCORE_REPRODUCTION")
          scores[method]=objective(picks,mu,sigma,previous,outside)
        values.append({"signal_index":index,"signal_date":reference["signal_date"],"seed":seed,"common_objectives":scores,
                       "reference_relative_gap":{method:scores[method]-scores["classical_factor"] for method in METHODS}})
    rows=[{"method":method,"mean_reference_relative_gap":mean([r["reference_relative_gap"][method] for r in values]),
           "per_seed_mean":[mean([r["reference_relative_gap"][method] for r in values if r["seed"]==seed]) for seed in range(1701,1706)]} for method in METHODS]
    return {"name":"E04_COMMON_COEFFICIENT_REFERENCE_RELATIVE_GAP","scope":"EXISTING_TARGET_BASKETS_REEVALUATED_WITH_SAME_CLASSICAL_MU_FACTOR_SIGMA_AND_CLASSICAL_PREVIOUS_WEIGHTS",
            "stage":"POST_RESULT_SECONDARY_DIAGNOSTIC","dates":len(indices),"seeds":5,"target_basket_evaluations":len(values)*len(METHODS),
            "lambda":10,"cost":.001,"cardinality":5,"oracle_regret":False,"new_solver_calls":0,
            "comparability_limit":"Existing baskets can originate in different pending-holding constraint sets; this evaluates one common coefficient functional and does not establish jointly feasible optimization regret.",
            "maximum_original_common_score_reproduction_error":max_original_error,"method_summary":rows,"paired_rows":values}
def main():
    require(all(os.environ.get(k)=="1" for k in ["OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"]),"BLAS_THREADS")
    implementation=sha(Path(__file__).read_bytes())
    plan={"schema_version":"qf.experiment-closeout-diagnostics.v1","run_id":"experiment_closeout_20260908/supporting/v2",
          "data_epoch":"post-result-closeout-diagnostics-20260908-v2","created_at":datetime.now(timezone.utc).isoformat(),
          "execution_mode":"READ_ONLY_OFFLINE_DERIVATION","scientific_status":"POST_RESULT_SECONDARY_DIAGNOSTIC",
          "implementation_sha256":implementation,"budget":BUDGET,
          "scope":["E01_EXACT_SMALL_REGRET","E04_COMMON_REFERENCE_OBJECTIVE","E05_RESOURCE_ESTIMATE_AND_SECONDARY","E06_QUALITY_RESOURCE_SECONDARY"],
          "new_statistical_tests":False}
    write_once("derivation_plan_v2.json",plan)
    result={**plan,**exact_and_resources(),**quantum_secondary(),"E04_stock_common_objective":common_objective()}
    check_resource()
    result.update(completed_at=datetime.now(timezone.utc).isoformat(),state="COMPLETED",
                  cpu_seconds=time.process_time()-START_CPU,max_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                  source_files=[{"path":p,**r} for p,r in sorted(SOURCES.items())])
    outputsha=write_once("diagnostics.json",result)
    print(json.dumps({"state":"COMPLETED","sha256":outputsha,"cpu_seconds":result["cpu_seconds"],
                      "E04":result["E04_stock_common_objective"]["method_summary"],
                      "E06":result["E06"]["quality_resource_table"]}),flush=True)
if __name__=="__main__":main()

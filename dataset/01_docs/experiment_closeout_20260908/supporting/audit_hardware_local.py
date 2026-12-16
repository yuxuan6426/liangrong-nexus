"""Independent read-only validation of the hardware/local comparison."""
from pathlib import Path
import hashlib,json,re
from datetime import datetime,timezone
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/"04_experiments/runs/hardware_matched_reference_20260908_v1"
OUT=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p,expected=None):
 if expected is not None:assert sha(p)==expected,(str(p),"SHA")
 return json.loads(p.read_bytes())
def main():
 ap=RUN/"hardware_local_comparison/analysis.json";a=read(ap)
 manifest=read(RUN/"local_reference/manifest.json",a["manifest_sha256"])
 summary=read(RUN/"local_reference/summary.json",a["local_summary_sha256"])
 plan=read(RUN/"analysis_plan.json",a["analysis_plan_sha256"])
 analysis_impl=RUN/"implementation_snapshots/hardware_matched_analysis.py"
 assert a["implementation_sha256"]==sha(analysis_impl)
 assert summary["implementation_sha256"]==manifest["implementation"]["sha256"]==sha(ROOT/manifest["implementation"]["path"])
 sm={r["circuit_id"]:r for r in summary["results"]};expected={r["circuit_id"]:r for r in a["records"]}
 assert len(sm)==len(expected)==len(manifest["inputs"])==1000
 for p in a["parent_artifacts"]:assert sha(ROOT/p["path"])==p["sha256"]
 recalculated=[];seen=set();freezes={};maximum_error=0.;hardware_shots=finite_shots=0;ideal_equivalence=0.
 numeric_keys=["".join(str((i>>q)&1) for q in range(6)) for i in range(64)]
 feasible=np.array([i.bit_count()==3 for i in range(64)])
 for binding in manifest["inputs"]:
  ip=RUN/"local_reference"/binding["path"];x=read(ip,binding["sha256"]);cid=x["circuit_id"]
  r=read(RUN/"local_reference"/sm[cid]["result_path"],sm[cid]["result_sha256"])
  h=read(ROOT/x["hardware_result_path"],x["hardware_result_sha256"])
  fp=ROOT/x["hardware_freeze_path"]
  if str(fp) not in freezes:freezes[str(fp)]=read(fp,x["hardware_freeze_sha256"])
  f=freezes[str(fp)];b=f["batch"];original=b["circuits"][x["hardware_batch_ordinal"]]
  assert original["circuit_id"]==cid and hashlib.sha256(original["qcis"].encode()).hexdigest()==x["hardware_actual_qcis_sha256"]
  assert f["request"]["circuit"][x["hardware_batch_ordinal"]]==original["qcis"]
  assert h["query_id"]==x["hardware_query_id"]==r["hardware_query_id"] and h["query_id"] not in seen
  seen.add(h["query_id"])
  assert h["measurement_order"]==h["bitstring_columns_left_to_right"]==x["hardware_measurement_order"]==[1,2,8,9,15,16]
  assert r["counts_columns_left_to_right"]==x["measurement_order"]==[0,1,2,3,4,5]
  assert r["probability_columns_left_to_right"]==[5,4,3,2,1,0]
  assert r["manifest_sha256"]==a["manifest_sha256"] and r["input_sha256"]==binding["sha256"]
  assert r["canonical_qcis_sha256"]==x["canonical_qcis_sha256"]==hashlib.sha256(x["qcis_no_terminal_newline"].encode()).hexdigest()
  assert sum(h["counts"].values())==sum(r["finite_shot_counts"].values())==h["shots"]==r["finite_shots"]==1024
  hardware_shots+=h["shots"];finite_shots+=r["finite_shots"]
  distributions={"hardware":np.array([h["counts"].get(k,0)/1024 for k in numeric_keys]),
   "finite":np.array([r["finite_shot_counts"].get(k,0)/1024 for k in numeric_keys]),
   "ideal":np.array(r["ideal_probabilities"]),"local_noise":np.array(r["noisy_probabilities"])}
  for p in distributions.values():assert np.isfinite(p).all() and p.min()>=0 and abs(p.sum()-1)<1e-9
  equiv=np.abs(distributions["ideal"]-np.array(x["cached_ideal_probabilities"])).sum()/2
  ideal_equivalence=max(ideal_equivalence,float(equiv));assert abs(equiv-r["ideal_equivalence_total_variation"])<1e-13 and equiv<1e-9
  row={"circuit_id":cid,"hardware_batch_id":x["hardware_batch_id"],"family":"qaoa" if x["family"]=="PORTFOLIO_QAOA" else "message"}
  clocks={q:0 for q in range(6)};gates=twos=0
  for line in x["qcis_no_terminal_newline"].splitlines():
   fields=line.split()
   if fields[0]=="M":continue
   qs=[int(t[1:]) for t in fields[1:] if t.startswith("Q")]
   end=max(clocks[q] for q in qs)+1
   for q in qs:clocks[q]=end
   gates+=1;twos+=len(qs)==2
  row.update(compiled_gate_count=gates,compiled_two_qubit_count=twos,compiled_depth=max(clocks.values()))
  for pair in plan["comparison_pairs"][:-1]:
   left,right=pair.split("_vs_");p=distributions[left];q=distributions[right]
   row[pair+"_tv"]=float(np.linalg.norm(p-q,1)/2)
   row[pair+"_h2"]=float(1-np.sqrt(p*q).sum())
  row["hardware_noise_minus_ideal_tv"]=row["hardware_vs_local_noise_tv"]-row["hardware_vs_ideal_tv"]
  row["hardware_excess_over_finite_tv"]=row["hardware_vs_ideal_tv"]-row["finite_vs_ideal_tv"]
  if row["family"]=="qaoa":
   for name,p in distributions.items():row[name+"_feasible_k3"]=float(sum(p[feasible]))
  for k,v in row.items():
   if isinstance(v,(int,float)):
    error=abs(v-expected[cid][k]);maximum_error=max(maximum_error,error);assert error<1e-12,(cid,k,error)
  recalculated.append(row)
 rng=np.random.default_rng(plan["statistics"]["seed"])
 interval_max=0.
 for family in ["message","qaoa"]:
  group=[r for r in recalculated if r["family"]==family];blocks={}
  for r in group:blocks.setdefault(r["hardware_batch_id"],[]).append(r)
  assert len(group)==500 and len(blocks)==100 and all(len(x)==5 for x in blocks.values())
  keys=list(a["family_results"][family]["metrics"])
  means=np.array([[np.mean([x[k] for x in values]) for k in keys] for values in blocks.values()])
  selections=rng.integers(0,100,(2000,100));draws=np.mean(means[selections],axis=1);limits=np.quantile(draws,[.025,.975],axis=0)
  for j,k in enumerate(keys):
   original=a["family_results"][family]["metrics"][k]
   error=max(abs(original["mean"]-means[:,j].mean()),np.max(abs(np.array(original["conditional_ci95"])-limits[:,j])))
   interval_max=max(interval_max,float(error));assert error<1e-12,(family,k,error)
 assert hardware_shots==finite_shots==1024000 and len(seen)==1000 and len(freezes)==200
 result={"schema_version":"qf.independent-hardware-local-review.v2","state":"PASS","created_at":datetime.now(timezone.utc).isoformat(),
  "analysis_sha256":sha(ap),"analysis_implementation_path":str(analysis_impl.relative_to(ROOT)),"analysis_implementation_sha256":sha(analysis_impl),
  "parent_review_sha256":sha(OUT/"hardware_local_review.json"),"parent_review_implementation_sha256":sha(OUT/"implementation_snapshots/audit_hardware_local_v1.py"),"manifest_sha256":a["manifest_sha256"],"local_summary_sha256":a["local_summary_sha256"],
  "review_implementation_sha256":sha(Path(__file__)),"circuit_count":1000,"unique_hardware_query_ids":len(seen),
  "hardware_shots":hardware_shots,"finite_shots":finite_shots,"actual_freeze_count":len(freezes),
  "maximum_per_circuit_metric_error":maximum_error,"maximum_summary_or_interval_error":interval_max,
  "maximum_ideal_equivalence_total_variation":ideal_equivalence,"parent_artifact_sha_checks":len(a["parent_artifacts"]),
  "scope":"HARDWARE_AND_LOCAL_ONLY","external_calls":0,"model_reexecution":False,
  "calibration_limit":"ONE_OBSERVED_SNAPSHOT; submission-block intervals are conditional descriptions, not independent-calibration inference."}
 with (OUT/"hardware_local_review_v2.json").open("x") as f:json.dump(result,f,ensure_ascii=False,indent=2);f.write("\n")
 print(json.dumps(result),flush=True)
if __name__=="__main__":main()

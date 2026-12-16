"""Offline matched references for 1000 actually submitted Tianyan-287 circuits.

Freeze first; run later using frozen identity and fixed non-fitted noise.
No external calls or credential access.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path("04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results")
OUTPUT = Path("04_experiments/runs/hardware_matched_reference_20260908_v1/local_reference")
RUN_ID = "hardware_matched_reference_20260908_v1/local_reference"
DATA_EPOCH = "hardware-matched-reference-20260908-v1"
SNAPSHOT = Path("delivery_snapshots/tianyan287_20260908_v2_terminal")
LEDGER = Path("E07_hardware_recovery_20260908_v2/ledger")
NQ, SHOTS, BASE_SEED = 6, 1024, 202609080701
SCHEMA = "qf.hardware-matched-local-reference.v1"
IDENTIFIER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\Z")
HALF_ROTATIONS = {"X2P": ("RX", math.pi/2), "X2M": ("RX", -math.pi/2),
                  "Y2P": ("RY", math.pi/2), "Y2M": ("RY", -math.pi/2)}
NOISE_MODEL = {
    "name": "PHYSICAL_NATIVE_GATE_JOINT_RESET_DEPOLARIZING_V1",
    "single_qubit_reset_probability": .002, "two_qubit_joint_reset_probability": .02,
    "channel": "(1-p)*rho + p*(I_target/d_target tensor Tr_target(rho))",
    "single_qubit_gates": ["H", "X", "Y", "Z", "I", "S", "S+", "T", "T+", "RX", "RY", "RZ"],
    "two_qubit_gates": ["CZ"], "application": "AFTER_EACH_NONMEASUREMENT_NATIVE_UNITARY",
    "two_qubit_reset": "JOINT_ON_BOTH_TARGET_QUBITS", "readout_noise": None,
    "hardware_fitting": False, "calibration_derived": False,
    "half_rotation_policy": "ONE_EQUAL_ANGLE_RX_OR_RY_PER_NATIVE_HALF_ROTATION"}

def require(condition, code):
    if not condition: raise ValueError(code)

def canonical(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))+"\n").encode()

def digest(raw): return hashlib.sha256(raw).hexdigest()
def read_json(path): return json.loads(Path(path).read_bytes())
def utc(): return datetime.now(timezone.utc).isoformat()

def write_once(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream: stream.write(canonical(value))
    return digest(path.read_bytes())

def file_record(path, root):
    raw = path.read_bytes()
    return {"path": path.relative_to(root).as_posix(), "sha256": digest(raw), "bytes": len(raw)}

def parse(qcis, qubits=NQ):
    operations, measurements = [], []
    terminal = False
    for line in qcis.splitlines():
        require(bool(line.strip()), "INTERNAL_EMPTY_QCIS_LINE")
        parts = line.split()
        gate = parts[0]
        if gate == "M":
            require(len(parts)==2 and re.fullmatch(r"Q\d+", parts[1]), "MEASUREMENT_SYNTAX")
            q = int(parts[1][1:])
            require(0 <= q < qubits and q not in measurements, "MEASUREMENT_AXIS")
            measurements.append(q); terminal = True
            continue
        require(not terminal, "NONTERMINAL_MEASUREMENT")
        rotation, two = gate in ("RX","RY","RZ"), gate=="CZ"
        require(gate in NOISE_MODEL["single_qubit_gates"] or two, "UNSUPPORTED_GATE_"+gate)
        require(len(parts)==(3 if rotation or two else 2), "GATE_ARITY")
        qtokens = parts[1:3] if two else parts[1:2]
        require(all(re.fullmatch(r"Q\d+",q) for q in qtokens), "QUBIT_SYNTAX")
        targets = tuple(int(q[1:]) for q in qtokens)
        require(len(set(targets))==len(targets) and all(0 <= q < qubits for q in targets), "QUBIT_RANGE")
        angle = float(parts[2]) if rotation else None
        require(angle is None or math.isfinite(angle), "ANGLE_NONFINITE")
        operations.append((gate,targets,angle))
    require(sorted(measurements)==list(range(qubits)), "MEASUREMENT_COVERAGE")
    return operations, measurements

def canonicalize(qcis, physical_order):
    require(len(physical_order)==NQ and len(set(physical_order))==NQ, "PHYSICAL_HEADER")
    mapping = {int(q):i for i,q in enumerate(physical_order)}
    reverse = {v:k for k,v in mapping.items()}
    def relabel(match):
        q=int(match.group(1)); require(q in mapping,"UNMAPPED_PHYSICAL_QUBIT")
        return "Q"+str(mapping[q])
    relabeled = re.sub(r"\bQ(\d+)\b",relabel,qcis)
    roundtrip = re.sub(r"\bQ(\d+)\b",lambda m:"Q"+str(reverse[int(m.group(1))]),relabeled)
    require(roundtrip==qcis,"PHYSICAL_RELABEL_ROUNDTRIP")
    lines, substitutions = [], []
    for index,original in enumerate(relabeled.rstrip("\r\n").splitlines()):
        require(bool(original.strip()),"INTERNAL_EMPTY_QCIS_LINE")
        parts=original.split()
        if parts[0] in HALF_ROTATIONS:
            require(len(parts)==2,"HALF_ROTATION_ARITY")
            gate,angle=HALF_ROTATIONS[parts[0]]
            replacement=f"{gate} {parts[1]} {angle:.17g}"
            substitutions.append({"line_index_zero_based":index,"before":original,"after":replacement})
            lines.append(replacement)
        else: lines.append(original)
    result="\n".join(lines).rstrip("\r\n")
    operations,measurements=parse(result)
    require(measurements==list(range(NQ)),"CANONICAL_MEASUREMENT_ORDER")
    return {"qcis_no_terminal_newline":result,"canonical_qcis_sha256":digest(result.encode()),
            "relabelled_native_qcis_sha256":digest(relabeled.encode()),
            "physical_to_logical":{str(k):v for k,v in mapping.items()},
            "gate_substitutions":substitutions,
            "terminal_crlf_bytes_removed":len(relabeled)-len(relabeled.rstrip("\r\n")),
            "native_unitary_count":len(operations),
            "single_qubit_unitary_count":sum(len(op[1])==1 for op in operations),
            "two_qubit_unitary_count":sum(len(op[1])==2 for op in operations),
            "measurement_order":measurements,"probability_columns_left_to_right":[5,4,3,2,1,0],
            "counts_columns_left_to_right":measurements,
            "transformation":"BIJECTIVE_QUBIT_RELABEL_THEN_ONE_FOR_ONE_EQUAL_ANGLE_HALF_ROTATION_AND_TERMINAL_CRLF_REMOVAL"}

def freeze(source_results,output):
    source_results,output=source_results.resolve(),output.resolve()
    require(output.is_relative_to(ROOT/OUTPUT),"OUTPUT_SCOPE")
    require(not (output/"manifest.json").exists() and not (output/"inputs").exists(),"FREEZE_ALREADY_OR_PARTIALLY_EXISTS")
    snapshot=source_results/SNAPSHOT; ledger_root=snapshot/LEDGER
    snapshot_path=snapshot/"snapshot_manifest.json"; snap=read_json(snapshot_path)
    records={r["path"]:r for r in snap["records"]}
    require(len(records)==len(snap["records"]),"SNAPSHOT_PATH_DUPLICATE")
    verified={}
    def snapshot_read(path):
        rel=path.relative_to(snapshot).as_posix(); require(rel in records,"SNAPSHOT_PATH_MISSING")
        record=records[rel]; raw=path.read_bytes()
        require(len(raw)==record["bytes"] and digest(raw)==record["sha256"]==record["source_sha256"],"SNAPSHOT_SHA_OR_BYTES")
        verified[rel]={k:record[k] for k in ("path","sha256","source_sha256","bytes")}
        return json.loads(raw)
    ledger=snapshot_read(ledger_root/"ledger.json")
    logical_path=source_results/"logical_preproduction.json"; target_path=source_results/"target_freeze.json"
    logical_freeze=read_json(logical_path); target=read_json(target_path)
    target_sha=digest(target_path.read_bytes())
    logical={r["logical_id"]:r for r in logical_freeze["logical_circuits"]}
    require(len(logical)==len(target["references"])==1000,"LOGICAL_REFERENCE_COUNT")
    require(digest(logical_path.read_bytes())==target["logical_sha256"],"TARGET_LOGICAL_FREEZE_SHA")
    rows=[]; queries=set(); gate_counts=Counter(); calibrations=set()
    for bid,entry in sorted(ledger["batches"].items()):
        require(entry["state"]=="COMPLETED" and entry["target"]=="tianyan-287","HARDWARE_BATCH_NOT_COMPLETED")
        path=ledger_root/"batches"/(bid+".json"); frozen=snapshot_read(path); freeze_sha=digest(path.read_bytes())
        require(freeze_sha==entry["freeze_sha256"],"HARDWARE_FREEZE_SHA")
        batch=frozen["batch"]
        require(batch["batch_id"]==bid and batch["target"]=="tianyan-287" and batch["shots"]==SHOTS,"HARDWARE_BATCH_IDENTITY")
        circuits=batch["circuits"]
        require([r["circuit_id"] for r in circuits]==entry["circuit_ids"] and len(circuits)==entry["circuit_count"]==len(entry["query_ids"]),"HARDWARE_BATCH_COVERAGE")
        require(frozen["request"]["circuit"]==[r["qcis"] for r in circuits],"ACTUAL_SUBMIT_QCIS_MISMATCH")
        require(digest(canonical(frozen["request"]))==frozen["request_sha256"]==entry["request_sha256"],"ACTUAL_REQUEST_SHA")
        parents={r["circuit_id"]:r for r in frozen["parents"]}
        for ordinal,circuit in enumerate(circuits):
            cid=circuit["circuit_id"]; require(bool(IDENTIFIER.fullmatch(cid)),"CIRCUIT_ID_INVALID")
            qid=entry["query_ids"][ordinal]
            require(qid not in queries and ledger["query_ids"][qid]=={"batch_id":bid,"ordinal":ordinal},"QUERY_ID_BINDING")
            queries.add(qid)
            result_path=ledger_root/"results"/(qid+".json"); result=snapshot_read(result_path)
            result_sha=digest(result_path.read_bytes())
            require(result_sha==entry["result_sha256"][qid],"HARDWARE_RESULT_SHA")
            require(result["query_id"]==qid and result["circuit_id"]==cid and result["shots"]==SHOTS,"HARDWARE_RESULT_IDENTITY")
            require(result["request_sha256"]==entry["request_sha256"] and result["parent_freeze_sha256"]==freeze_sha,"HARDWARE_RESULT_PARENT")
            require(result["measurement_order"]==circuit["measurement_order"]==result["bitstring_columns_left_to_right"],"HARDWARE_MEASUREMENT_HEADER")
            require(result["scientific_status"]=="REAL_TIANYAN287_RESULT","HARDWARE_RESULT_STATUS")
            parent=parents[cid]
            require(digest(circuit["qcis"].encode())==parent["qcis_sha256"],"ACTUAL_QCIS_SHA")
            logical_id=cid.removeprefix("tianyan-287__"); logical_row=logical[logical_id]
            require(logical_row["qcis_sha256"]==parent["logical_sha256"]==digest(logical_row["qcis"].encode()),"LOGICAL_PARENT_SHA")
            require([parent["logical_to_physical"][str(i)] for i in range(NQ)]==circuit["measurement_order"],"HEADER_LOGICAL_MAPPING")
            transformed=canonicalize(circuit["qcis"],circuit["measurement_order"])
            gate_counts.update(op[0] for op in parse(transformed["qcis_no_terminal_newline"])[0])
            calibrations.add(result["calibration_sha256"])
            reference=target["references"][logical_id]
            require(len(reference)==64 and all(math.isfinite(x) and x>=-1e-12 for x in reference) and abs(sum(reference)-1)<1e-9,"CACHED_IDEAL_PROBABILITY")
            seed=int.from_bytes(hashlib.sha256(f"{BASE_SEED}:{cid}".encode()).digest()[:8],"big")
            item={"schema_version":SCHEMA+".input","experiment_id":"E07","run_id":RUN_ID,"data_epoch":DATA_EPOCH,
                  "circuit_id":cid,"logical_id":logical_id,"family":logical_row["family"],
                  "logical_metadata":{k:v for k,v in logical_row.items() if k!="qcis"},
                  "hardware_query_id":qid,"hardware_batch_id":bid,"hardware_batch_ordinal":ordinal,
                  "hardware_actual_qcis_sha256":parent["qcis_sha256"],"hardware_freeze_sha256":freeze_sha,
                  "hardware_request_sha256":entry["request_sha256"],"hardware_result_sha256":result_sha,
                  "hardware_result_path":result_path.relative_to(ROOT).as_posix(),
                  "hardware_freeze_path":path.relative_to(ROOT).as_posix(),
                  "hardware_measurement_order":circuit["measurement_order"],
                  "hardware_calibration_sha256":result["calibration_sha256"],
                  "hardware_calibration_observed_at":frozen["calibration_observed_at"],
                  "hardware_data_epoch":result["data_epoch"],"cached_ideal_probabilities":reference,
                  "cached_ideal_parent_sha256":target_sha,"finite_shots":SHOTS,"finite_shot_seed_uint64":seed,**transformed}
            item_path=output/"inputs"/(cid+".json"); sha=write_once(item_path,item)
            rows.append({"index":len(rows),"circuit_id":cid,"logical_id":logical_id,"family":item["family"],
                         "path":item_path.relative_to(output).as_posix(),"sha256":sha,
                         "canonical_qcis_sha256":item["canonical_qcis_sha256"],
                         "hardware_actual_qcis_sha256":item["hardware_actual_qcis_sha256"],
                         "hardware_query_id":qid,"hardware_batch_id":bid,"hardware_result_sha256":result_sha})
    require(len(rows)==len(queries)==1000 and len({r["circuit_id"] for r in rows})==1000,"FROZEN_COVERAGE")
    manifest={"schema_version":SCHEMA+".manifest","experiment_id":"E07","run_id":RUN_ID,"data_epoch":DATA_EPOCH,"created_at":utc(),
              "source_commit":logical_freeze["source_commit"],
              "workspace_commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
              "execution_mode":"OFFLINE_NUMPY_STATEVECTOR_AND_DENSITY_MATRIX","scientific_status":"DESIGN_READY",
              "archive_status":"ACTIVE","release_status":"NOT_RELEASED","implementation":file_record(Path(__file__).resolve(),ROOT),
              "parents":[file_record(p,ROOT) for p in (logical_path,target_path,snapshot_path,ledger_root/"ledger.json")],
              "verified_snapshot_inputs":list(verified.values()),"input_count":1000,"hardware_parent_count":1000,
              "family_counts":dict(Counter(r["family"] for r in rows)),"hardware_calibration_shas":sorted(calibrations),
              "noise_model":NOISE_MODEL,
              "ideal_verification":{"reference":"FROZEN_PREPRODUCTION_SDK_IDEAL_PROBABILITIES",
                  "fresh_backend":"NUMPY_STATEVECTOR_ON_ACTUAL_SUBMITTED_PHYSICAL_GATE_SEQUENCE","maximum_total_variation":1e-9},
              "finite_shot_policy":{"distribution":"VERIFIED_IDEAL","shots_per_circuit":SHOTS,"base_seed":BASE_SEED,
                  "generator":"numpy.random.PCG64","per_circuit_seed":"FIRST_8_SHA256_BYTES_BIG_ENDIAN_OF_base_seed:hardware_circuit_id"},
              "probability_columns_left_to_right":[5,4,3,2,1,0],"counts_columns_left_to_right":[0,1,2,3,4,5],
              "resources":{"units":1000,"cpu_slots_max":16,"blas_threads_per_process":1,"memory_mib_per_worker_max":1024,
                  "cpu_seconds_per_unit_max":120,"total_cpu_seconds_reserved":120000,
                  "analytic_statevectors_max":1000,"analytic_density_matrices_max":1000,
                  "local_sampling_shots_max":1024000,"external_requests_max":0,"gate_counts":dict(gate_counts)},
              "stop_rules":["INPUT_OR_IMPLEMENTATION_SHA_MISMATCH","IDEAL_EQUIVALENCE_FAILURE","PROBABILITY_CONSERVATION_FAILURE",
                  "DENSITY_MATRIX_INVALID","RESOURCE_BUDGET_EXCEEDED"],
              "interpretation":"MODEL_BASED_MATCHED_REFERENCE_PREDECLARED_BEFORE_THIS_COMPUTATION; NOT_HARDWARE_CALIBRATION_FIT",
              "inputs":rows}
    sha=write_once(output/"manifest.json",manifest)
    return {"state":"FROZEN","input_count":len(rows),"manifest_sha256":sha,"manifest":str(output/"manifest.json")}

def matrix(gate,angle):
    import numpy as np
    x=np.array([[0,1],[1,0]],complex); y=np.array([[0,-1j],[1j,0]],complex)
    z=np.diag([1.,-1.]).astype(complex); eye=np.eye(2,dtype=complex)
    values={"X":x,"Y":y,"Z":z,"I":eye,"H":np.array([[1,1],[1,-1]],complex)/math.sqrt(2),
            "S":np.diag([1.,1j]),"S+":np.diag([1.,-1j]),
            "T":np.diag([1.,np.exp(1j*math.pi/4)]),"T+":np.diag([1.,np.exp(-1j*math.pi/4)]),
            "CZ":np.diag([1.,1.,1.,-1.]).astype(complex)}
    if gate in ("RX","RY","RZ"):
        return math.cos(angle/2)*eye-1j*math.sin(angle/2)*{"RX":x,"RY":y,"RZ":z}[gate]
    return values[gate]

def apply_axes(tensor,unitary,axes):
    import numpy as np
    moved=np.moveaxis(tensor,axes,tuple(range(len(axes)))); shape=moved.shape
    updated=(unitary @ moved.reshape(unitary.shape[0],-1)).reshape(shape)
    return np.moveaxis(updated,tuple(range(len(axes))),axes)

def reset_channel(rho,targets,probability,qubits=NQ):
    """One reset coin for the joint target subsystem, never separate endpoint coins."""
    import numpy as np
    require(0<=probability<=1,"NOISE_PROBABILITY")
    if probability==0: return rho
    axes=tuple(qubits-1-q for q in targets); rest=tuple(i for i in range(qubits) if i not in axes)
    permutation=axes+rest+tuple(a+qubits for a in axes)+tuple(a+qubits for a in rest)
    d=2**len(targets); r=2**(qubits-len(targets))
    block=rho.reshape((2,)*(2*qubits)).transpose(permutation).reshape(d,r,d,r)
    partial=np.einsum("aras->rs",block)
    reset=np.einsum("ab,rs->arbs",np.eye(d)/d,partial)
    restored=reset.reshape((2,)*(2*qubits)).transpose(np.argsort(permutation)).reshape(rho.shape)
    return (1-probability)*rho+probability*restored

def simulate(qcis,single_probability=.002,two_probability=.02,qubits=NQ):
    import numpy as np
    operations,measurements=parse(qcis,qubits); size=2**qubits
    state=np.zeros(size,complex); state[0]=1
    rho=np.zeros((size,size),complex); rho[0,0]=1
    matrices={}
    for gate,targets,angle in operations:
        key=(gate,angle)
        if key not in matrices: matrices[key]=matrix(gate,angle)
        unitary=matrices[key]; axes=tuple(qubits-1-q for q in targets)
        state=apply_axes(state.reshape((2,)*qubits),unitary,axes).reshape(size)
        tensor=apply_axes(rho.reshape((2,)*(2*qubits)),unitary,axes)
        tensor=apply_axes(tensor,unitary.conj(),tuple(a+qubits for a in axes))
        rho=tensor.reshape(size,size)
        rho=reset_channel(rho,targets,single_probability if len(targets)==1 else two_probability,qubits)
    ideal=np.abs(state)**2; noisy=np.diag(rho).real.copy()
    trace_error=float(abs(np.trace(rho)-1)); hermiticity=float(np.max(abs(rho-rho.conj().T)))
    mineigen=float(np.linalg.eigvalsh(rho).min())
    require(trace_error<1e-9 and hermiticity<1e-10 and mineigen>-1e-10,"DENSITY_MATRIX_INVALID")
    for p in (ideal,noisy):
        require(np.isfinite(p).all() and p.min()>=-1e-12 and abs(p.sum()-1)<1e-9,"PROBABILITY_CONSERVATION_FAILURE")
        p[p<0]=0; p/=p.sum()
    return ideal,noisy,{"trace_error":trace_error,"hermiticity_error":hermiticity,"minimum_eigenvalue":mineigen,"measurement_order":measurements}

def sampled_counts(probabilities,shots,seed,measurement_order):
    import numpy as np
    sample=np.random.Generator(np.random.PCG64(seed)).multinomial(shots,probabilities)
    counts={"".join(str((i>>q)&1) for q in measurement_order):int(n) for i,n in enumerate(sample) if n}
    require(sum(counts.values())==shots,"FINITE_SHOT_CONSERVATION")
    return counts

def verify_manifest(path):
    m=read_json(path)
    require(m["run_id"]==RUN_ID and m["data_epoch"]==DATA_EPOCH,"RUN_IDENTITY")
    require(m["implementation"]["sha256"]==digest(Path(__file__).read_bytes()),"IMPLEMENTATION_SHA_MISMATCH")
    require(m["noise_model"]==NOISE_MODEL,"NOISE_MODEL_MISMATCH")
    require(m["input_count"]==len(m["inputs"])==1000,"INPUT_COUNT")
    require(len({r["circuit_id"] for r in m["inputs"]})==1000 and len({r["hardware_query_id"] for r in m["inputs"]})==1000,"INPUT_ID_DUPLICATE")
    return m

def run(manifest_path,start=0,stop=None):
    import numpy as np
    import resource
    manifest_path=Path(manifest_path).resolve(); m=verify_manifest(manifest_path); directory=manifest_path.parent
    stop=len(m["inputs"]) if stop is None else stop
    require(0<=start<stop<=len(m["inputs"]),"UNIT_RANGE")
    require(all(os.environ.get(n)=="1" for n in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS")),"BLAS_THREAD_LIMIT_REQUIRED")
    manifest_sha=digest(manifest_path.read_bytes()); completed=skipped=0
    for row in m["inputs"][start:stop]:
        path=directory/row["path"]; require(path.resolve().is_relative_to(directory),"INPUT_PATH_SCOPE")
        raw=path.read_bytes(); require(digest(raw)==row["sha256"],"INPUT_SHA_MISMATCH")
        item=json.loads(raw); cid=item["circuit_id"]
        require(cid==row["circuit_id"] and IDENTIFIER.fullmatch(cid),"INPUT_IDENTITY")
        require(item["canonical_qcis_sha256"]==row["canonical_qcis_sha256"]==digest(item["qcis_no_terminal_newline"].encode()),"QCIS_SHA_MISMATCH")
        result_path=directory/"results"/(cid+".json")
        if result_path.exists():
            prior=read_json(result_path)
            require(prior["manifest_sha256"]==manifest_sha and prior["input_sha256"]==row["sha256"] and prior["circuit_id"]==cid and prior["state"]=="COMPLETED","EXISTING_RESULT_BINDING")
            skipped+=1
            continue
        started=time.monotonic(); cpu_start=time.process_time()
        ideal,noisy,diagnostics=simulate(item["qcis_no_terminal_newline"])
        ideal_tv=float(abs(ideal-np.asarray(item["cached_ideal_probabilities"])).sum()/2)
        require(ideal_tv<=m["ideal_verification"]["maximum_total_variation"],"IDEAL_EQUIVALENCE_FAILURE")
        counts=sampled_counts(ideal,item["finite_shots"],item["finite_shot_seed_uint64"],item["measurement_order"])
        cpu=time.process_time()-cpu_start; rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
        require(cpu<=m["resources"]["cpu_seconds_per_unit_max"] and rss<=m["resources"]["memory_mib_per_worker_max"],"RESOURCE_BUDGET_EXCEEDED")
        result={"schema_version":SCHEMA+".result","experiment_id":"E07","run_id":RUN_ID,"data_epoch":DATA_EPOCH,
                "created_at":utc(),"source_commit":m["source_commit"],"workspace_commit":m["workspace_commit"],"state":"COMPLETED",
                "execution_mode":m["execution_mode"],"scientific_status":"LOCAL_VERIFIED","archive_status":"ACTIVE","release_status":"NOT_RELEASED",
                "circuit_id":cid,"logical_id":item["logical_id"],"family":item["family"],
                "hardware_query_id":item["hardware_query_id"],"hardware_result_sha256":item["hardware_result_sha256"],
                "hardware_actual_qcis_sha256":item["hardware_actual_qcis_sha256"],"canonical_qcis_sha256":item["canonical_qcis_sha256"],
                "manifest_sha256":manifest_sha,"input_sha256":row["sha256"],"implementation_sha256":m["implementation"]["sha256"],
                "cached_ideal_parent_sha256":item["cached_ideal_parent_sha256"],"noise_model":NOISE_MODEL,
                "probability_columns_left_to_right":item["probability_columns_left_to_right"],"counts_columns_left_to_right":item["counts_columns_left_to_right"],
                "ideal_probabilities":ideal.tolist(),"noisy_probabilities":noisy.tolist(),"finite_shot_counts":counts,
                "finite_shots":item["finite_shots"],"finite_shot_seed_uint64":item["finite_shot_seed_uint64"],
                "ideal_equivalence_total_variation":ideal_tv,"density_diagnostics":diagnostics,
                "cpu_seconds":cpu,"wall_seconds":time.monotonic()-started,"max_rss_mib":rss,
                "runtime":{"python":sys.version.split()[0],"numpy":np.__version__}}
        sha=write_once(result_path,result); completed+=1
        print(json.dumps({"state":"COMPLETED","index":row["index"],"circuit_id":cid,"result_sha256":sha,"ideal_tv":ideal_tv,"cpu_seconds":cpu}),flush=True)
    return {"state":"SHARD_COMPLETED","start":start,"stop":stop,"computed":completed,"previously_completed":skipped}

def summarize(manifest_path):
    manifest_path=Path(manifest_path).resolve(); m=verify_manifest(manifest_path); directory=manifest_path.parent
    manifest_sha=digest(manifest_path.read_bytes()); rows=[]; cpu=0.
    for row in m["inputs"]:
        path=directory/"results"/(row["circuit_id"]+".json"); r=read_json(path)
        require(r["state"]=="COMPLETED" and r["manifest_sha256"]==manifest_sha and r["input_sha256"]==row["sha256"],"RESULT_BINDING")
        require(r["hardware_query_id"]==row["hardware_query_id"] and r["hardware_result_sha256"]==row["hardware_result_sha256"],"RESULT_HARDWARE_BINDING")
        require(r["finite_shots"]==sum(r["finite_shot_counts"].values())==SHOTS,"RESULT_SHOTS")
        cpu+=r["cpu_seconds"]
        rows.append({"circuit_id":row["circuit_id"],"hardware_query_id":row["hardware_query_id"],
                     "result_path":path.relative_to(directory).as_posix(),"result_sha256":digest(path.read_bytes()),
                     "ideal_equivalence_total_variation":r["ideal_equivalence_total_variation"]})
    require(cpu<=m["resources"]["total_cpu_seconds_reserved"],"TOTAL_CPU_BUDGET")
    result={"schema_version":SCHEMA+".summary","state":"COMPLETED","experiment_id":"E07","run_id":RUN_ID,"data_epoch":DATA_EPOCH,
            "created_at":utc(),"source_commit":m["source_commit"],"workspace_commit":m["workspace_commit"],
            "manifest_sha256":manifest_sha,"implementation_sha256":m["implementation"]["sha256"],
            "execution_mode":m["execution_mode"],"scientific_status":"LOCAL_VERIFIED","archive_status":"ACTIVE","release_status":"NOT_RELEASED",
            "circuit_count":len(rows),"ideal_analytic_count":len(rows),"noisy_analytic_count":len(rows),"finite_shot_count":len(rows)*SHOTS,
            "external_calls":0,"total_cpu_seconds":cpu,"maximum_ideal_equivalence_total_variation":max(r["ideal_equivalence_total_variation"] for r in rows),
            "noise_model":NOISE_MODEL,"results":rows}
    sha=write_once(directory/"summary.json",result)
    return {"state":"COMPLETED","summary_sha256":sha,"circuit_count":len(rows),"finite_shots":len(rows)*SHOTS}

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    f=sub.add_parser("freeze"); f.add_argument("--source-results",type=Path,default=ROOT/SOURCE); f.add_argument("--output",type=Path,default=ROOT/OUTPUT)
    r=sub.add_parser("run"); r.add_argument("--manifest",type=Path,required=True); r.add_argument("--start",type=int,default=0); r.add_argument("--stop",type=int)
    s=sub.add_parser("summarize"); s.add_argument("--manifest",type=Path,required=True)
    a=p.parse_args()
    result=freeze(a.source_results,a.output) if a.command=="freeze" else run(a.manifest,a.start,a.stop) if a.command=="run" else summarize(a.manifest)
    print(json.dumps(result),flush=True)

if __name__=="__main__": main()

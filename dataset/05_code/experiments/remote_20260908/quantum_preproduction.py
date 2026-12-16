"""Snapshot-bound preparation of 1000 logical x two hardware targets; local operations only."""
from __future__ import annotations

import argparse
import base64
from collections import deque
from copy import deepcopy
from contextlib import contextmanager
from decimal import Decimal
import importlib.metadata
import itertools
import json
import os
from pathlib import Path
import re
import time
import zlib

import numpy as np
from cqlib.circuits import Circuit
from cqlib.mapping import transpile_qcis
from research_common import Budget, digest, identity, write_json, utc
from quantum_features import circuit_for
from quantum_search import ROOT, sdk_probabilities, text_sha256, check_memory, phase_budget

TARGETS = ['tianyan176', 'tianyan-287']
LEGACY_COMPILER_SHA256 = '90fc3547fa6ddb4ddc441f2f69a294a477756fa2b9489483b0a1260806bac6e3'


def exact_numeric_export(cls,instructions,qcis_compliant=False,params=None):
    """Export bound numeric SDK instruction objects with round-trip decimal tokens.

    cqlib 1.3.11 Circuit._export_circuit_str strips trailing zero characters
    from exponent strings (circuit.py:844). This project adapter operates on
    instruction objects and retains every float value, including e-10 angles.
    """
    lines=[]
    for item in instructions:
        gate=item.instruction;qubits=item.qubits
        if gate.num_qubits!=len(qubits):raise ValueError('NUMERIC_EXPORT_OPERANDS')
        if qcis_compliant and not gate.is_supported_by_qcis:
            lines.append(exact_numeric_export(cls,gate.to_qcis(qubits),True,params));continue
        tokens=[gate.name]+[str(q) for q in qubits]
        for parameter in gate.params:
            value=float(parameter)
            if not np.isfinite(value):raise ValueError('BOUND_FINITE_GATE_PARAMETER')
            token=format(Decimal(repr(value)),'f')
            if float(token)!=value:raise ValueError('NUMERIC_EXPORT_ROUND_TRIP')
            tokens.append(token)
        lines.append(' '.join(tokens))
    return '\n'.join(lines)


@contextmanager
def exact_sdk_export_scope():
    """Scoped adapter for the isolated compiler process, restored on every exit.

    The real SDK router internally calls Circuit.as_str; this scope covers that
    call as well as the caller's exports. Installed SDK files remain unchanged.
    Compile workers have one task each and do not share this class across jobs.
    """
    original=Circuit.__dict__['_export_circuit_str']
    Circuit._export_circuit_str=classmethod(exact_numeric_export)
    try:yield
    finally:Circuit._export_circuit_str=original


def machine_config(raw):
    """Decode the documented JSON or compressed JSON data envelope without evaluation."""
    value = raw
    for _ in range(5):
        if isinstance(value, dict) and 'overview' in value and 'computerId' in value:
            return value
        if isinstance(value, dict) and 'data' in value:
            value = value['data']; continue
        if isinstance(value, str):
            if len(value)>8*1024*1024:
                raise ValueError('CONFIG_SIZE')
            try:
                value=json.loads(value); continue
            except json.JSONDecodeError:
                pass
            # Tianyan config payloads have appeared as base64 zlib JSON. Restrict
            # both compressed and decompressed sizes; no pickle or executable decoding.
            try:
                encoded=base64.b64decode(value, validate=True)
                decoder=zlib.decompressobj()
                decoded=decoder.decompress(encoded,8*1024*1024+1)
                if len(decoded)>8*1024*1024 or decoder.unconsumed_tail or not decoder.eof:
                    raise ValueError('CONFIG_DECOMPRESSION_BOUND')
                value=json.loads(decoded); continue
            except (ValueError, zlib.error, UnicodeDecodeError) as error:
                raise ValueError('CONFIG_ENCODING_REQUIRES_EXPLICIT_ADAPTER') from error
        raise ValueError('CONFIG_ENVELOPE')
    raise ValueError('CONFIG_NESTING_BOUND')


def topology(config, target):
    if target not in TARGETS or config.get('computerId') != target:
        raise ValueError('TARGET_CONFIG_IDENTITY')
    couplers=config.get('overview',{}).get('coupler_map',{})
    disabled_q={x.strip().upper() for x in config.get('disabledQubits','').split(',')}
    disabled_g={x.strip().upper() for x in config.get('disabledCouplers','').split(',')}
    edges=[]
    for label,pair in couplers.items():
        if not isinstance(pair,list) or len(pair)!=2 or any(not re.fullmatch(r'Q\d+',str(q)) for q in pair) or pair[0]==pair[1]:
            raise ValueError('COUPLER_SCHEMA')
        if str(label).upper() in disabled_g or set(pair)&disabled_q: continue
        edges.append(tuple(sorted(map(lambda q:int(q[1:]),pair))))
    edges=sorted(set(edges)); adjacency={q:[] for edge in edges for q in edge}
    for a,b in edges: adjacency[a].append(b); adjacency[b].append(a)
    # Deterministic topology-only choice; calibration-error optimization is a distinct method.
    selected=None
    for start in sorted(adjacency):
        seen={start}; queue=deque([start]); order=[]
        while queue and len(order)<6:
            q=queue.popleft();order.append(q)
            for neighbor in sorted(adjacency[q]):
                if neighbor not in seen:seen.add(neighbor);queue.append(neighbor)
        if len(order)==6:selected=sorted(order);break
    if selected is None: raise ValueError('CONNECTED_SIX_QUBIT_SUBGRAPH_REQUIRED')
    local={physical:i for i,physical in enumerate(selected)}
    local_edges=[(local[a],local[b]) for a,b in edges if a in local and b in local]
    return {'target':target,'physical_qubits':selected,'local_edges':local_edges,
            'physical_edges':[[selected[a],selected[b]] for a,b in local_edges],
            'selection_rule':'lexical active component BFS first six, sorted physical identities',
            'indexing':'explicit physical numbers relabeled bijectively to local 0..5; no inferred offset'}


class FrozenPlatform:
    def __init__(self, edges):
        self.config={'overview':{'coupler_map':{f'G{i}':[f'Q{a}',f'Q{b}'] for i,(a,b) in enumerate(edges)}},
                     'disabledQubits':'','disabledCouplers':''}
    def download_config(self,*args,**kwargs):
        return deepcopy(self.config)


def restore_swaps(final_mapping, edges):
    if set(final_mapping)!=set(range(6)) or set(final_mapping.values())!=set(range(6)):
        raise ValueError('FINAL_LAYOUT_BIJECTION')
    state=[None]*6
    for logical,physical in final_mapping.items():state[physical]=logical
    start=tuple(state); goal=tuple(range(6)); queue=deque([start]); parent={start:None}
    while queue:
        current=queue.popleft()
        if current==goal:break
        for a,b in sorted(edges):
            neighbor=list(current);neighbor[a],neighbor[b]=neighbor[b],neighbor[a];neighbor=tuple(neighbor)
            if neighbor not in parent:parent[neighbor]=(current,(a,b));queue.append(neighbor)
    if goal not in parent:raise ValueError('MEASUREMENT_RESTORATION_UNREACHABLE')
    output=[]; current=goal
    while parent[current] is not None:
        previous,edge=parent[current];output.append(edge);current=previous
    return list(reversed(output))


def normalize_native_for_metrics(qcis):
    """Expand fixed native rotations to equal-angle rotations for syntax/metric parsing."""
    lookup={'X2P':('RX',np.pi/2),'X2M':('RX',-np.pi/2),
            'Y2P':('RY',np.pi/2),'Y2M':('RY',-np.pi/2), 'SD':('RZ',-np.pi/2),
            'TD':('RZ',-np.pi/4)}
    rows=[]
    for row in qcis.splitlines():
        tokens=row.split()
        if not tokens:continue
        if tokens[0] in lookup:
            gate,angle=lookup[tokens[0]];row=f'{gate} {tokens[1]} {angle:.17g}'
        rows.append(row)
    return '\n'.join(rows)+'\n'


def compile_one(qcis, topology_record, seed, reference=None):
    """Real cqlib routing, exact token restoration, and SDK probability comparison."""
    from quantum_search import circuit_resources
    before=sdk_probabilities(qcis)[1] if reference is None else np.asarray(reference,float)
    if before.shape!=(64,) or not np.isfinite(before).all() or abs(before.sum()-1)>1e-9:
        raise ValueError('CACHED_REFERENCE_PROBABILITY')
    previous=np.random.get_state()
    try:
        np.random.seed(seed)
        # cqlib qcis expands controlled rotations/CX into the mapping language.
        with exact_sdk_export_scope():
            mapping_input=Circuit.load(qcis).qcis
            circuit,initial,swap,final=transpile_qcis(mapping_input,FrozenPlatform(topology_record['local_edges']),
                                                   initial_layout={i:i for i in range(6)},seed=seed)
            mapped=circuit.qcis
    finally:
        np.random.set_state(previous)
    lines=[line for line in mapped.splitlines() if line.strip()]
    measured=[int(row.split()[1][1:]) for row in lines if row.startswith('M ')]
    if measured != [final[i] for i in range(6)] or any(row.startswith('M ') for row in lines[:-6]):
        raise ValueError('MAPPED_TERMINAL_MEASUREMENT_ORDER')
    restoration=restore_swaps(final,topology_record['local_edges'])
    lines=lines[:-6]
    for a,b in restoration:
        with exact_sdk_export_scope():lines.extend(Circuit.load(f'SWAP Q{a} Q{b}').qcis.splitlines())
    lines.extend(f'M Q{i}' for i in range(6))
    restored='\n'.join(lines)+'\n'
    after=sdk_probabilities(restored)[1]
    tv=float(np.abs(before-after).sum()/2)
    if tv>1e-8:raise ValueError('COMPILED_SDK_EQUIVALENCE')
    edges={tuple(sorted(edge)) for edge in topology_record['local_edges']}
    for row in restored.splitlines():
        tokens=row.split();operands=[int(t[1:]) for t in tokens[1:] if re.fullmatch(r'Q\d+',t)]
        if len(operands)==2 and tuple(sorted(operands)) not in edges:raise ValueError('COMPILED_EDGE_OUTSIDE_SNAPSHOT')
    physical=topology_record['physical_qubits']
    physical_qcis=re.sub(r'\bQ(\d+)\b',lambda m:f'Q{physical[int(m[1])]}',restored)
    return {'qcis':physical_qcis,'qcis_sha256':text_sha256(physical_qcis),
            'measurement_physical_order':physical,'measurement_logical_order':list(range(6)),
            'logical_to_physical':{str(i):physical[i] for i in range(6)},
            'compiler_initial_layout':{str(k):v for k,v in initial.items()},
            'compiler_final_layout_before_restoration':{str(k):v for k,v in final.items()},
            'restoration_swaps':restoration,'restoration_swap_count':len(restoration),
            'resources':circuit_resources(normalize_native_for_metrics(restored)),
            'sdk_total_variation':tv,'sdk_validation_backend':'cqlib1.3.11 StatevectorSimulator',
            'numeric_export_policy':'BOUND_FLOAT_ROUND_TRIP_FIXED_DECIMAL_SCOPED_ADAPTER_V2',
            'bitstring_order':'q5...q0 after fixed physical restoration; provider header validation required at future submission'}


def build_logical(e02, data, quantum_freeze, quantum_runs, out):
    """Select fixed input indices and circuit IDs; result-quality values are unused."""
    from run_e02 import load_task, transform
    from quantum_search import load_freeze
    budget=phase_budget(out,4000)
    e02,data,quantum_runs,out=map(Path,[e02,data,quantum_runs,out])
    e02_freeze=json.loads((e02/'freeze.json').read_text()); selection=json.loads((e02/'selection.json').read_text())
    if selection['freeze_sha256']!=digest(e02/'freeze.json'):raise ValueError('E02_SELECTION_PARENT')
    for name,field in [('run_e02.py','implementation_sha256'),('quantum_features.py','quantum_features_sha256')]:
        if digest(Path(__file__).with_name(name))!=e02_freeze[field]:raise ValueError('E02_IMPLEMENTATION_SHA_CHANGED')
    for parent in e02_freeze['source_files']:
        if digest(data/Path(parent['path']).name)!=parent['sha256']:raise ValueError('E02_SOURCE_SHA')
    frame,features,_=load_task(data)
    index=frame.set_index(['date','asset'])
    train=index.loc[[tuple(key) for key in e02_freeze['final_train_keys']]].reset_index()
    test=index.loc[[tuple(key) for key in e02_freeze['final_test_keys']]].reset_index()
    _,inputs,scaler=transform(train,test,features)
    if len(inputs)<500:raise ValueError('MESSAGE_INPUT_COVERAGE')
    rows=[];seen=set()
    # Traverse an evenly spread permutation, with deterministic remainder order for exact-byte duplicates.
    first=np.linspace(0,len(inputs)-1,500,dtype=int).tolist()
    order=first+[i for i in range(len(inputs)) if i not in set(first)]
    for idx in order:
        qcis=circuit_for(inputs[idx],selection['selected'],measured=True).qcis+'\n'
        sha=text_sha256(qcis)
        if sha in seen:continue
        seen.add(sha)
        rows.append({'logical_id':f'message_{len(rows):04d}','family':'QUANTUM_LOCAL_MESSAGE',
                     'qcis':qcis,'qcis_sha256':sha,'input_key':test.iloc[idx][['date','asset']].tolist(),
                     'input_values':inputs[idx].tolist(),'frontend':selection['selected'],
                     'source_role':'independent five-session downside map structural transfer',
                     'source_sha256':digest(e02/'selection.json'),'scaler_sha256':identity(scaler)})
        if len(rows)==500:break
    if len(rows)!=500:raise ValueError('UNIQUE_MESSAGE_CIRCUIT_COVERAGE')
    frozen=load_freeze(quantum_freeze)
    jobs=[j for j in frozen['jobs'] if j['experiment']=='E05']
    jobs+=sorted([j for j in frozen['jobs'] if j['experiment']=='E06' and j['role']=='evaluation'],key=lambda j:j['job_id'])
    used_jobs=[]
    for job in jobs:
        path=quantum_runs/job['job_id']/'optimized_circuit.json'
        receipt_path=path.with_name('result.json')
        if not path.exists() or not receipt_path.exists():raise ValueError('COMPLETED_PARAMETER_CIRCUIT_REQUIRED:'+job['job_id'])
        receipt=json.loads(receipt_path.read_text())
        if receipt['freeze_sha256']!=digest(quantum_freeze) or receipt['status']!='COMPLETE':raise ValueError('QAOA_RESULT_IDENTITY')
        circuit=json.loads(path.read_text()); sha=text_sha256(circuit['qcis'])
        if circuit['qcis_sha256']!=sha or receipt['circuit_sha256']!=sha:raise ValueError('QAOA_CIRCUIT_SHA')
        if sha in seen:continue
        seen.add(sha)
        rows.append({'logical_id':f'qaoa_{len(rows)-500:04d}','family':'PORTFOLIO_QAOA',
                     'qcis':circuit['qcis'],'qcis_sha256':sha,'source_job_id':job['job_id'],
                     'source_sha256':digest(path),'result_receipt_sha256':digest(receipt_path),
                     'parameters':circuit['parameters'],'source_role':'fixed parameter six-asset portfolio mechanism'})
        used_jobs.append(job['job_id'])
        if len(rows)==1000:break
    if len(rows)!=1000:raise ValueError('UNIQUE_QAOA_CIRCUIT_COVERAGE')
    manifest={'schema_version':'qf.hardware-preproduction-logical.v1','created_at':utc(),
              'campaign_id':frozen['campaign_id'],'package_id':'E07_preproduction_package',
              'source_commit':frozen['source_commit'],'workspace_commit':frozen['workspace_commit'],
              'e02_freeze_sha256':digest(e02/'freeze.json'),'e02_selection_sha256':digest(e02/'selection.json'),
              'quantum_freeze_sha256':digest(quantum_freeze),'selected_quantum_jobs':used_jobs,
              'logical_count':1000,'family_counts':{'QUANTUM_LOCAL_MESSAGE':500,'PORTFOLIO_QAOA':500},
              'logical_circuits':rows,'hardware_targets':TARGETS,'hardware_shots':0,'hardware_write_requests':0,
              'budgets':{'target_units':2000,'cpu_seconds_per_target':30,'target_cpu_seconds_reserved':60000,
                         'preparation_and_summary_cpu_reserved':12000,'total_cpu_seconds':72000,
                         'sdk_analytic_equivalence_calls_max':3000},
              'implementation_sha256':digest(__file__),'stage':'LOGICAL_PREPRODUCTION_FROZEN'}
    manifest['implementation']=[{'path':str(p.relative_to(ROOT)),'sha256':digest(p)} for p in
        [Path(__file__),Path(__file__).with_name('quantum_search.py'),Path(__file__).with_name('quantum_features.py'),
         Path(__file__).with_name('research_common.py'),Path(__file__).with_name('run_e02.py')]]
    budget.finish('phase',{})
    manifest['resource_ledger_sha256']=digest(budget.path)
    write_json(out,manifest)
    return {'path':str(out),'sha256':digest(out),'logical_count':len(rows)}


def bind_targets(logical_path, observations, out):
    budget=phase_budget(out,6000,{'sdk_calls':1000})
    logical=json.loads(Path(logical_path).read_text())
    if logical['logical_count']!=1000 or logical['implementation_sha256']!=digest(__file__):raise ValueError('LOGICAL_FREEZE')
    targets={}
    for target,path in observations.items():
        config=machine_config(json.loads(Path(path).read_text()))
        targets[target]={'observation_path':str(path),'observation_sha256':digest(path),
                         'machine_config_sha256':identity(config),'topology':topology(config,target),
                         'provider_calibration_time':config.get('calibrationTime'),
                         'provider_state':config.get('status')}
    if set(targets)!=set(TARGETS):raise ValueError('TWO_HARDWARE_TARGETS_REQUIRED')
    # Compute each logical reference once and share its cached probabilities across the two targets.
    references={}
    for row in logical['logical_circuits']:
        check_memory(2048)
        references[row['logical_id']]=sdk_probabilities(row['qcis'])[1].tolist()
    frozen={'schema_version':'qf.hardware-preproduction-target-freeze.v1','logical_sha256':digest(logical_path),
            'targets':targets,'references':references,'sdk_version':importlib.metadata.version('cqlib'),
            'implementation_sha256':digest(__file__),'created_at':utc(),'stage':'SNAPSHOT_BOUND_PREPRODUCTION',
            'validation_scope':'local SDK semantic equivalence and topology; live regularity and calibration freeze at hardware reopening',
            'hardware_submission': 'UNAVAILABLE', 'jobs':[
                {'job_id':f"{target}__{row['logical_id']}",'target':target,'logical_id':row['logical_id'],
                 'cpu_seconds_cap':30,'sdk_calls_cap':1} for target in TARGETS for row in logical['logical_circuits']]}
    budget.finish('phase',{'sdk_calls':1000})
    frozen['resource_ledger_sha256']=digest(budget.path)
    write_json(out,frozen)
    return {'path':str(out),'sha256':digest(out),'target_count':2000}


def compile_job(logical_path, target_path, runs, job_id):
    cpu_started=time.process_time()
    logical=json.loads(Path(logical_path).read_text()); frozen=json.loads(Path(target_path).read_text())
    if frozen['logical_sha256']!=digest(logical_path) or frozen['implementation_sha256']!=digest(__file__):raise ValueError('TARGET_FREEZE_SHA')
    for item in logical['implementation']:
        if digest(ROOT/item['path'])!=item['sha256']:raise ValueError('PREPRODUCTION_IMPLEMENTATION_SHA')
    if frozen['sdk_version']!=importlib.metadata.version('cqlib'):raise ValueError('COMPILER_VERSION')
    job=next((j for j in frozen['jobs'] if j['job_id']==job_id),None)
    if job is None:raise ValueError('FROZEN_TARGET_JOB')
    circuit=next(r for r in logical['logical_circuits'] if r['logical_id']==job['logical_id'])
    if text_sha256(circuit['qcis'])!=circuit['qcis_sha256']:raise ValueError('LOGICAL_QCIS_SHA')
    out=Path(runs)/job_id;out.mkdir(parents=True,exist_ok=False)
    cap={'cpu_seconds':30,'sdk_calls':1}
    budget=Budget(out,cap,{'compile':cap})
    budget.cpu_start=cpu_started
    remaining=30-(time.process_time()-cpu_started)-.25
    if remaining<=0:raise ValueError('COMPILER_INPUT_CPU_BUDGET')
    budget.admit('compile','compile',dict(cap,cpu_seconds=remaining))
    # Cached input probabilities reduce complete package verification to 1000+2000 SDK evolutions.
    result=compile_one_cached(circuit['qcis'],frozen['targets'][job['target']]['topology'],
                              np.asarray(frozen['references'][job['logical_id']]),seed=2026090807)
    budget.finish('compile',{'sdk_calls':1})
    record=dict(result,schema_version='qf.hardware-target-circuit.v1',job_id=job_id,
                campaign_id=logical['campaign_id'],package_id='E07_preproduction_package',
                run_id=logical['campaign_id']+'/E07_preproduction_package/'+job_id,
                source_commit=logical['source_commit'],workspace_commit=logical['workspace_commit'],
                execution_mode='LOCAL_CQLIB_COMPILATION_AND_IDEAL_EQUIVALENCE',scientific_status='LOCAL_VERIFIED',
                logical_id=job['logical_id'],family=circuit['family'],target=job['target'],
                logical_sha256=digest(logical_path),target_freeze_sha256=digest(target_path),
                machine_config_sha256=frozen['targets'][job['target']]['machine_config_sha256'],
                observation_sha256=frozen['targets'][job['target']]['observation_sha256'],
                resource_ledger_sha256=digest(budget.path),stage='PREPRODUCTION_COMPLETE',
                hardware_shots=0,hardware_write_requests=0,query_id=None,
                next_freeze_conditions=['fresh target calibration and availability snapshot',
                    'live QCIS regularity with actual measurement header',
                    'zero-fee evidence, authorization and complete batch budgets',
                    '15-second resource gate and durable intent for each independent atomic batch'])
    write_json(out/'target_circuit.json',record)
    return {'job_id':job_id,'sha256':digest(out/'target_circuit.json'),'sdk_tv':result['sdk_total_variation']}


def compile_one_cached(qcis, record, reference, seed):
    # One shared logical reference and one SDK call per target artifact.
    return compile_one(qcis,record,seed,reference=reference)


def summarize(logical_path,target_path,runs,out):
    budget=phase_budget(out,2000)
    logical=json.loads(Path(logical_path).read_text());targets=json.loads(Path(target_path).read_text())
    if targets['logical_sha256']!=digest(logical_path):raise ValueError('SUMMARY_PARENT_SHA')
    records=[];cpu=0.;calls=0
    for job in targets['jobs']:
        path=Path(runs)/job['job_id']/'target_circuit.json';row=json.loads(path.read_text())
        if row['job_id']!=job['job_id'] or row['target_freeze_sha256']!=digest(target_path):raise ValueError('SUMMARY_TARGET_IDENTITY')
        if text_sha256(row['qcis'])!=row['qcis_sha256']:raise ValueError('SUMMARY_TARGET_QCIS_SHA')
        ledger_path=path.with_name('resource_ledger.json')
        if digest(ledger_path)!=row['resource_ledger_sha256']:raise ValueError('COMPILER_LEDGER_SHA')
        ledger=json.loads(ledger_path.read_text())
        if ledger['active'] or ledger['used']['cpu_seconds']>30 or ledger['used']['sdk_calls']!=1:raise ValueError('COMPILER_BUDGET')
        if row['hardware_shots'] or row['hardware_write_requests'] or row['sdk_total_variation']>1e-8:raise ValueError('PREPRODUCTION_BOUNDARY')
        cpu+=ledger['used']['cpu_seconds'];calls+=ledger['used']['sdk_calls']
        records.append({'job_id':job['job_id'],'path':str(path),'sha256':digest(path),'qcis_sha256':row['qcis_sha256'],
                        'target':row['target'],'family':row['family'],'sdk_tv':row['sdk_total_variation']})
    if len(records)!=2000 or calls+len(targets['references'])!=3000 or cpu>60000:raise ValueError('PREPRODUCTION_TOTALS')
    batches=[{'batch_id':f'{target}_atomic_{i//5:03d}','target':target,
              'job_ids':[r['job_id'] for r in records if r['target']==target][i:i+5],
              'stage':'PREPRODUCTION','hardware_write_requests':0} for target in TARGETS for i in range(0,1000,5)]
    result={'schema_version':'qf.preproduction-package-summary.v1','logical_sha256':digest(logical_path),
            'target_freeze_sha256':digest(target_path),'package_id':'E07_preproduction_package',
            'logical_count':1000,'target_artifact_count':2000,'family_counts_per_target':{'QUANTUM_LOCAL_MESSAGE':500,'PORTFOLIO_QAOA':500},
            'resources':{'target_cpu_seconds':cpu,'sdk_evolutions':3000,'hardware_shots':0,'hardware_write_requests':0},
            'atomic_batches':batches,'target_artifacts':records,'stage':'PREPRODUCTION_COMPLETE',
            'scientific_status':'LOCAL_VERIFIED','hardware_execution_status':'NOT_SUBMITTED'}
    budget.finish('phase',{})
    result['resource_ledger_sha256']=digest(budget.path)
    phase_cpu=0
    for path,doc in [(Path(logical_path),logical),(Path(target_path),targets),(Path(out),result)]:
        ledger_path=path.with_suffix(path.suffix+'.budget')/'resource_ledger.json'
        if digest(ledger_path)!=doc['resource_ledger_sha256']:raise ValueError('PREPARATION_LEDGER_SHA')
        phase_cpu+=json.loads(ledger_path.read_text())['used']['cpu_seconds']
    if phase_cpu>12000:raise ValueError('PREPARATION_CPU_TOTAL')
    result['resources']['preparation_and_summary_cpu_seconds']=phase_cpu
    result['resources']['total_cpu_seconds']=phase_cpu+cpu
    write_json(out,result)
    return {'path':str(out),'sha256':digest(out),'targets':2000,'atomic_batches':len(batches)}


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('logical');p.add_argument('--e02',required=True);p.add_argument('--data',required=True)
    p.add_argument('--quantum-freeze',required=True);p.add_argument('--quantum-runs',required=True);p.add_argument('--out',required=True)
    p=sub.add_parser('bind');p.add_argument('--logical',required=True);p.add_argument('--config176',required=True);p.add_argument('--config287',required=True);p.add_argument('--out',required=True)
    p=sub.add_parser('compile-unit');p.add_argument('--logical',required=True);p.add_argument('--targets',required=True);p.add_argument('--runs',required=True);p.add_argument('--job-id',required=True)
    p=sub.add_parser('summarize');p.add_argument('--logical',required=True);p.add_argument('--targets',required=True);p.add_argument('--runs',required=True);p.add_argument('--out',required=True)
    args=parser.parse_args()
    if args.command=='logical':result=build_logical(args.e02,args.data,args.quantum_freeze,args.quantum_runs,args.out)
    elif args.command=='bind':result=bind_targets(args.logical,dict(zip(TARGETS,[args.config176,args.config287])),args.out)
    elif args.command=='compile-unit':result=compile_job(args.logical,args.targets,args.runs,args.job_id)
    else:result=summarize(args.logical,args.targets,args.runs,args.out)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()

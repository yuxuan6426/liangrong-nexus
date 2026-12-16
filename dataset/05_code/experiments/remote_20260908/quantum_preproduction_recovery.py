"""Versioned numeric-export recovery, immutable successful receipts and CPU accounting."""
from __future__ import annotations
import argparse
import importlib.metadata
import json
from pathlib import Path
import time
import numpy as np
import quantum_preproduction as compiler
from quantum_search import ROOT,text_sha256,check_memory,phase_budget
from research_common import Budget,digest,write_json,utc


def load(path):return json.loads(Path(path).read_text())


def parents(logical_path,target_path):
    logical,frozen=load(logical_path),load(target_path)
    if frozen['logical_sha256']!=digest(logical_path):raise ValueError('ORIGINAL_PARENT_SHA')
    old=compiler.LEGACY_COMPILER_SHA256
    if logical['implementation_sha256']!=old or frozen['implementation_sha256']!=old:
        raise ValueError('EXPLICIT_LEGACY_COMPILER_SHA_REQUIRED')
    if frozen['sdk_version']!='1.3.11' or importlib.metadata.version('cqlib')!='1.3.11':raise ValueError('EXACT_SDK_VERSION')
    names=[]
    for item in logical['implementation']:
        path=ROOT/item['path'];names.append(path.name)
        if path.name=='quantum_preproduction.py':
            if item['sha256']!=old:raise ValueError('LEGACY_COMPILER_MAPPING')
        elif digest(path)!=item['sha256']:raise ValueError('UNCHANGED_DEPENDENCY_SHA:'+path.name)
    if names.count('quantum_preproduction.py')!=1:raise ValueError('SINGLE_EXPLICIT_COMPILER_REPLACEMENT')
    return logical,frozen


def supervisor_map(directory):
    found={}
    for path in Path(directory).glob('*/state.json'):
        row=load(path);command=row.get('command',[])
        if '--job-id' in command:
            key=command[command.index('--job-id')+1]
            if key.startswith(('tianyan176__','tianyan-287__','v2__')):
                if key in found:raise ValueError('SUPERVISOR_ID_UNIQUE')
                found[key]=(path,row)
    return found


def validate_receipt(path,job,target_sha):
    row=load(path);lp=Path(path).with_name('resource_ledger.json');ledger=load(lp)
    if row['job_id']!=job['job_id'] or row['target_freeze_sha256']!=target_sha:raise ValueError('REUSED_TARGET_IDENTITY')
    if row['target']!=job['target'] or row['logical_id']!=job['logical_id']:raise ValueError('REUSED_LOGICAL_TARGET_AXIS')
    if row['qcis_sha256']!=text_sha256(row['qcis']):raise ValueError('REUSED_QCIS_SHA')
    if row['resource_ledger_sha256']!=digest(lp):raise ValueError('REUSED_LEDGER_SHA')
    if ledger['active'] or ledger['used']['cpu_seconds']>30 or ledger['used']['sdk_calls']!=1:raise ValueError('REUSED_COMPLETE_RESOURCE_LEDGER')
    if row['sdk_total_variation']>1e-8 or row['hardware_shots'] or row['hardware_write_requests']:raise ValueError('REUSED_EQUIVALENCE_AND_HARDWARE_BOUNDARY')
    return row,ledger


def make_freeze(logical_path,target_path,old_runs,supervisors,diagnostic_path,out):
    budget=phase_budget(out,600)
    logical,target=parents(logical_path,target_path);target_sha=digest(target_path);old_runs=Path(old_runs)
    if len(logical['logical_circuits'])!=1000 or len(target['jobs'])!=2000:raise ValueError('COMPLETE_ORIGINAL_PACKAGE')
    states=supervisor_map(supervisors);reused=[];old_entries=[];pending=[];old_cpu=0.;old_calls=0
    for job in target['jobs']:
        directory=old_runs/job['job_id'];result=directory/'target_circuit.json'
        if not directory.exists():pending.append(job);continue
        if job['job_id'] not in states:raise ValueError('ORIGINAL_SUPERVISOR_REQUIRED')
        sp,state=states[job['job_id']];lp=directory/'resource_ledger.json';ledger=load(lp)
        if state['script_sha256']!=compiler.LEGACY_COMPILER_SHA256:raise ValueError('ORIGINAL_SUPERVISOR_IMPLEMENTATION')
        if state['cpu_seconds']>30 or state['peak_observed_rss_bytes']>state['memory_mib']*1048576:raise ValueError('ORIGINAL_SUPERVISOR_CAP')
        if state['state']=='COMPLETED' and state['exit_code']==0:
            row,_=validate_receipt(result,job,target_sha)
            reused.append({'job_id':job['job_id'],'path':str(result.resolve()),'sha256':digest(result),'sdk_tv':row['sdk_total_variation']})
            calls=1
        elif state['state']=='PROCESS_FAILED' and state['exit_code']!=0 and not result.exists():
            error=sp.parent/'stderr.log'
            if digest(error)!=state['stderr_sha256'] or 'COMPILED_SDK_EQUIVALENCE' not in error.read_text():raise ValueError('SPECIFIC_SERIALIZATION_FAILURE_REQUIRED')
            if ledger['active'].get('compile',{}).get('worst',{}).get('sdk_calls')!=1:raise ValueError('FAILED_VERIFICATION_CALL_ACCOUNTING')
            calls=1;pending.append(job)
        else:raise ValueError('ORIGINAL_UNIT_TERMINAL_STATE')
        charge=max(float(state['cpu_seconds']),float(ledger['used']['cpu_seconds']));old_cpu+=charge;old_calls+=calls
        old_entries.append({'job_id':job['job_id'],'state':state['state'],'supervisor_path':str(sp.resolve()),'supervisor_sha256':digest(sp),
            'resource_path':str(lp.resolve()),'resource_sha256':digest(lp),'charged_cpu_seconds':charge,'sdk_calls':calls})
    if len(reused)+len(pending)!=2000:raise ValueError('RECOVERY_DISJOINT_COVERAGE')
    diagnostic=load(diagnostic_path)
    if diagnostic['logical_sha256']!=digest(logical_path) or diagnostic['target_freeze_sha256']!=target_sha:raise ValueError('DIAGNOSTIC_ORIGINAL_PARENTS')
    prep_cpu=0.;preparations=[]
    for path,doc in [(Path(logical_path),logical),(Path(target_path),target)]:
        ledger_path=path.with_suffix(path.suffix+'.budget')/'resource_ledger.json';pl=load(ledger_path)
        if digest(ledger_path)!=doc['resource_ledger_sha256'] or pl['active']:raise ValueError('ORIGINAL_PREPARATION_LEDGER')
        charge=float(pl['used']['cpu_seconds']);supervisor_bindings=[]
        for sp in Path(supervisors).glob('*/state.json'):
            state=load(sp);cmd=state.get('command',[])
            if '--out' in cmd and cmd[cmd.index('--out')+1]==str(path):
                if state['state']!='COMPLETED' or state['exit_code']!=0:raise ValueError('PREPARATION_SUPERVISOR_STATUS')
                charge=max(charge,float(state['cpu_seconds']));supervisor_bindings.append({'path':str(sp.resolve()),'sha256':digest(sp)})
        if not supervisor_bindings:raise ValueError('PREPARATION_SUPERVISOR_REQUIRED')
        prep_cpu+=charge;preparations.append({'path':str(path.resolve()),'sha256':digest(path),'ledger_sha256':digest(ledger_path),
            'cpu_seconds_charged':charge,'supervisors':supervisor_bindings})
    diag_cpu=diagnostic['cpu_seconds_charged'];diag_calls=diagnostic['sdk_calls']
    if prep_cpu+diag_cpu+2600>12000 or old_cpu+len(pending)*30+12000>72000:raise ValueError('RECOVERY_COMPLETE_CPU_RESERVATION')
    current=[{'path':item['path'],'sha256':digest(ROOT/item['path'])} for item in logical['implementation']]
    current.append({'path':str(Path(__file__).resolve().relative_to(ROOT)),'sha256':digest(__file__)})
    record={'schema_version':'qf.preproduction-numeric-export-recovery.v2','created_at':utc(),'campaign_id':logical['campaign_id'],
        'logical_path':str(Path(logical_path).resolve()),'logical_sha256':digest(logical_path),'target_path':str(Path(target_path).resolve()),'target_sha256':target_sha,
        'legacy_compiler_sha256':compiler.LEGACY_COMPILER_SHA256,'current_compiler_sha256':digest(compiler.__file__),'implementation':current,
        'sdk_version':'1.3.11','original_units':old_entries,'original_cpu_seconds_charged':old_cpu,'original_target_sdk_calls':old_calls,
        'reused':reused,'jobs':[dict(job,original_job_id=job['job_id'],job_id='v2__'+job['job_id']) for job in pending],
        'original_preparations':preparations,'original_preparation_cpu_seconds_charged':prep_cpu,
        'diagnostic_path':str(Path(diagnostic_path).resolve()),'diagnostic_sha256':digest(diagnostic_path),'diagnostic_cpu_seconds_charged':diag_cpu,'diagnostic_sdk_calls':diag_calls,
        'cpu_seconds_cap_per_new_target':30,'new_target_cpu_reserved':len(pending)*30,'preparation_and_diagnostic_cpu_pool':12000,'cumulative_cpu_cap':72000,
        'production_sdk_calls_expected':1000+old_calls+len(pending),'sdk_calls_with_diagnostics_expected':1000+old_calls+len(pending)+diag_calls,
        'equivalence_tv_max':1e-8,'hardware_shots':0,'hardware_write_requests':0,'recovery_rule':'REUSE_VERIFIED_ORIGINAL_BYTES_AND_COMPILE_REMAINING_UNDER_NEW_RUN_IDS'}
    budget.finish('phase',{});record['resource_ledger_sha256']=digest(budget.path);write_json(out,record)
    return {'reused':len(reused),'new_jobs':len(pending),'production_sdk_calls':record['production_sdk_calls_expected'],'sha256':digest(out)}


def load_recovery(path):
    rec=load(path)
    for item in rec['implementation']:
        if digest(ROOT/item['path'])!=item['sha256']:raise ValueError('RECOVERY_IMPLEMENTATION_SHA')
    if digest(rec['logical_path'])!=rec['logical_sha256'] or digest(rec['target_path'])!=rec['target_sha256']:raise ValueError('RECOVERY_PARENT_SHA')
    if digest(rec['diagnostic_path'])!=rec['diagnostic_sha256']:raise ValueError('RECOVERY_DIAGNOSTIC_SHA')
    logical,target=parents(rec['logical_path'],rec['target_path'])
    return rec,logical,target


def compile_job(recovery_path,runs,job_id):
    start=time.process_time();rec,logical,target=load_recovery(recovery_path)
    job=next((j for j in rec['jobs'] if j['job_id']==job_id),None)
    if job is None:raise ValueError('FROZEN_RECOVERY_JOB')
    circuit=next(x for x in logical['logical_circuits'] if x['logical_id']==job['logical_id'])
    if text_sha256(circuit['qcis'])!=circuit['qcis_sha256']:raise ValueError('ORIGINAL_LOGICAL_CIRCUIT_SHA')
    directory=Path(runs)/job_id;directory.mkdir(parents=True,exist_ok=False)
    budget=Budget(directory,{'cpu_seconds':30,'sdk_calls':1},{'compile':{'cpu_seconds':30,'sdk_calls':1}});budget.cpu_start=start
    remaining=30-(time.process_time()-start)-.25
    if remaining<=0:raise ValueError('RECOVERY_INPUT_CPU_CAP')
    budget.admit('compile','compile',{'cpu_seconds':remaining,'sdk_calls':1});check_memory(1024)
    result=compiler.compile_one_cached(circuit['qcis'],target['targets'][job['target']]['topology'],target['references'][job['logical_id']],2026090807)
    check_memory(1024);budget.finish('compile',{'sdk_calls':1})
    record=dict(result,schema_version='qf.hardware-target-circuit.v2',job_id=job['original_job_id'],execution_job_id=job_id,
        run_id=logical['campaign_id']+'/E07_preproduction_package/v2/'+job_id,campaign_id=logical['campaign_id'],package_id='E07_preproduction_package',
        logical_id=job['logical_id'],family=circuit['family'],target=job['target'],logical_sha256=rec['logical_sha256'],target_freeze_sha256=rec['target_sha256'],
        recovery_freeze_sha256=digest(recovery_path),compiler_sha256=digest(compiler.__file__),source_commit=logical['source_commit'],workspace_commit=logical['workspace_commit'],
        machine_config_sha256=target['targets'][job['target']]['machine_config_sha256'],observation_sha256=target['targets'][job['target']]['observation_sha256'],
        resource_ledger_sha256=digest(budget.path),execution_mode='LOCAL_CQLIB_COMPILATION_AND_IDEAL_EQUIVALENCE',scientific_status='LOCAL_VERIFIED',
        stage='PREPRODUCTION_COMPLETE',hardware_shots=0,hardware_write_requests=0,query_id=None,
        next_freeze_conditions=['fresh availability and calibration','live regularity and measurement header','zero-fee authorization and atomic batch budgets','15-second resource gate and durable intent'])
    write_json(directory/'target_circuit.json',record)
    return {'job_id':job_id,'sha256':digest(directory/'target_circuit.json'),'sdk_tv':result['sdk_total_variation']}


def summarize(recovery_path,runs,supervisors,out):
    budget=phase_budget(out,2000);rec,logical,target=load_recovery(recovery_path);states=supervisor_map(supervisors);records=[];new_cpu=0.
    jobs={j['job_id']:j for j in target['jobs']}
    for old in rec['original_units']:
        if digest(old['supervisor_path'])!=old['supervisor_sha256'] or digest(old['resource_path'])!=old['resource_sha256']:raise ValueError('ORIGINAL_TERMINAL_BYTES')
    for bound in rec['reused']:
        if digest(bound['path'])!=bound['sha256']:raise ValueError('REUSED_RECEIPT_BYTES')
        row,ledger=validate_receipt(bound['path'],jobs[bound['job_id']],rec['target_sha256'])
        records.append({'job_id':bound['job_id'],'path':bound['path'],'sha256':bound['sha256'],'source_version':'v1','target':row['target'],'family':row['family'],'qcis_sha256':row['qcis_sha256'],'sdk_tv':row['sdk_total_variation']})
    for job in rec['jobs']:
        path=Path(runs)/job['job_id']/'target_circuit.json';row,l=validate_receipt(path,jobs[job['original_job_id']],rec['target_sha256'])
        if row['execution_job_id']!=job['job_id'] or row['recovery_freeze_sha256']!=digest(recovery_path):raise ValueError('RECOVERY_RESULT_IDENTITY')
        sp,state=states[job['job_id']]
        if state['state']!='COMPLETED' or state['exit_code']!=0 or state['cpu_seconds']>30:raise ValueError('RECOVERY_SUPERVISOR_COMPLETION')
        if state['script_sha256']!=digest(__file__) or state['peak_observed_rss_bytes']>state['memory_mib']*1048576:raise ValueError('RECOVERY_SUPERVISOR_CONTRACT')
        new_cpu+=max(float(state['cpu_seconds']),float(l['used']['cpu_seconds']))
        records.append({'job_id':job['original_job_id'],'path':str(path.resolve()),'sha256':digest(path),'source_version':'v2','target':row['target'],'family':row['family'],
            'qcis_sha256':row['qcis_sha256'],'sdk_tv':row['sdk_total_variation'],'supervisor_sha256':digest(sp)})
    if len(records)!=2000 or set(r['job_id'] for r in records)!=set(jobs):raise ValueError('FINAL_2000_UNIQUE_COVERAGE')
    for target_id in compiler.TARGETS:
        for family in ['QUANTUM_LOCAL_MESSAGE','PORTFOLIO_QAOA']:
            if sum(r['target']==target_id and r['family']==family for r in records)!=500:raise ValueError('FINAL_TARGET_FAMILY_COUNTS')
    records.sort(key=lambda r:r['job_id']);budget.finish('phase',{})
    fl=Path(recovery_path).with_suffix(Path(recovery_path).suffix+'.budget')/'resource_ledger.json'
    if digest(fl)!=rec['resource_ledger_sha256']:raise ValueError('RECOVERY_FREEZE_RESOURCE_SHA')
    prep=rec['original_preparation_cpu_seconds_charged']+rec['diagnostic_cpu_seconds_charged']+load(fl)['used']['cpu_seconds']+load(budget.path)['used']['cpu_seconds']
    total=rec['original_cpu_seconds_charged']+new_cpu+prep
    if prep>12000 or total>72000:raise ValueError('CUMULATIVE_PREPRODUCTION_CPU_CAP')
    batches=[{'batch_id':target_id+'_atomic_'+str(i//5).zfill(3),'target':target_id,
        'job_ids':[r['job_id'] for r in records if r['target']==target_id][i:i+5],'stage':'PREPRODUCTION','hardware_write_requests':0}
        for target_id in compiler.TARGETS for i in range(0,1000,5)]
    report={'schema_version':'qf.preproduction-package-summary.v2','recovery_freeze_sha256':digest(recovery_path),'logical_sha256':rec['logical_sha256'],'target_freeze_sha256':rec['target_sha256'],
        'logical_count':1000,'target_artifact_count':2000,'reused_original_count':len(rec['reused']),'new_version_count':len(rec['jobs']),
        'resources':{'original_target_cpu_seconds_charged':rec['original_cpu_seconds_charged'],'new_target_cpu_seconds_charged':new_cpu,'preparation_and_diagnostic_cpu_seconds_charged':prep,
            'cumulative_cpu_seconds_charged':total,'cpu_cap':72000,'production_sdk_evolutions':rec['production_sdk_calls_expected'],'diagnostic_sdk_evolutions':rec['diagnostic_sdk_calls'],
            'hardware_shots':0,'hardware_write_requests':0},'target_artifacts':records,'atomic_batches':batches,'resource_ledger_sha256':digest(budget.path),
        'stage':'PREPRODUCTION_COMPLETE','scientific_status':'LOCAL_VERIFIED','hardware_execution_status':'NOT_SUBMITTED'}
    write_json(out,report);return {'targets':2000,'reused':len(rec['reused']),'new':len(rec['jobs']),'sha256':digest(out)}


def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='mode',required=True)
    a=s.add_parser('freeze')
    for name in ['logical','targets','old-runs','supervisors','diagnostic','out']:a.add_argument('--'+name,required=True)
    a=s.add_parser('compile-unit')
    for name in ['recovery','runs','job-id']:a.add_argument('--'+name,required=True)
    a=s.add_parser('summarize')
    for name in ['recovery','runs','supervisors','out']:a.add_argument('--'+name,required=True)
    a=p.parse_args()
    if a.mode=='freeze':result=make_freeze(a.logical,a.targets,a.old_runs,a.supervisors,a.diagnostic,a.out)
    elif a.mode=='compile-unit':result=compile_job(a.recovery,a.runs,a.job_id)
    else:result=summarize(a.recovery,a.runs,a.supervisors,a.out)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()

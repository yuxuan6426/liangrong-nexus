"""Freeze matched SDK cloud simulator probes and explicit local reference models."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from research_common import digest,identity,write_json,utc,Budget
from quantum_features import circuit_for
from quantum_search import sdk_probabilities,parse_qcis,simulate,NoiseRule
from run_e02 import load_task,transform


def freeze(root,data,out):
    e02=root/'results/E02_mapping_v1'; f=json.loads((e02/'freeze.json').read_text())
    selection=json.loads((e02/'selection.json').read_text())
    if selection['freeze_sha256']!=digest(e02/'freeze.json'):raise ValueError('E02_SELECTION_SHA')
    for row in f['source_files']:
        if digest(data/Path(row['path']).name)!=row['sha256']:raise ValueError('E02_SOURCE_SHA')
    frame,features,_=load_task(data);index=frame.set_index(['date','asset'])
    train=index.loc[[tuple(x) for x in f['final_train_keys']]].reset_index()
    test=index.loc[[tuple(x) for x in f['final_test_keys']]].reset_index()
    _,angles,scaler=transform(train,test,features)
    # X0 X0 is an identity in the ideal circuit and a location-specific noisy input probe.
    prefix=''.join(f'RZ Q{q} 0\n' for q in range(6))+'X Q0\nX Q0\n'
    measure=''.join(f'M Q{q}\n' for q in range(6))
    rows=[]
    for name,body in [('zero',''),('x0','X Q0\n'),('x5','X Q5\n'),('h0','H Q0\n'),('bell05','H Q0\nCX Q0 Q5\n')]:
        rows.append({'circuit_id':'cal_'+name,'family':'CHANNEL_AND_BIT_ORDER_CALIBRATION','qcis':prefix+body+measure})
    for number,i in enumerate(np.linspace(0,len(angles)-1,16,dtype=int)):
        rows.append({'circuit_id':f'message_{number:03d}','family':'LOCAL_QUANTUM_MESSAGE',
            'qcis':prefix+circuit_for(angles[i],selection['selected'],measured=True).qcis+'\n',
            'input_key':test.iloc[i][['date','asset']].tolist(),'input_values':angles[i].tolist(),
            'source_sha256':digest(e02/'selection.json'),'scaler_sha256':identity(scaler)})
    qf=json.loads((root/'quantum_freeze.json').read_text())
    jobs=[j for j in qf['jobs'] if j['experiment']=='E05'][:43]
    for j in jobs:
        path=root/'quantum_units'/j['job_id']/'optimized_circuit.json';c=json.loads(path.read_text())
        receipt=json.loads(path.with_name('result.json').read_text())
        if receipt['status']!='COMPLETE' or receipt['freeze_sha256']!=digest(root/'quantum_freeze.json'):
            raise ValueError('OPTIMIZED_CIRCUIT_RECEIPT')
        rows.append({'circuit_id':j['job_id'].replace('.','_'),'family':'PORTFOLIO_QAOA',
            'qcis':prefix+c['qcis'],'source_sha256':digest(path),'parameters':c['parameters']})
    if len(rows)!=64:raise ValueError('REFERENCE_COUNT')
    budget=Budget(out/'local_reference_budget',{'cpu_seconds':600,'analytic_calls':192,'shots':0},
                  {'reference':{'cpu_seconds':600,'analytic_calls':192,'shots':0}})
    for row in rows:
        budget.admit(row['circuit_id'],'reference',{'cpu_seconds':8,'analytic_calls':3,'shots':0})
        _,ideal=sdk_probabilities(row['qcis'])
        channel=lambda p:simulate(parse_qcis(row['qcis']),[NoiseRule('depolarizing',p,gates=('X',),qubits=(0,))]).probabilities
        row.update(measurement_order=list(range(6)),qcis_sha256=hashlib.sha256(row['qcis'].encode()).hexdigest(),
            local_bitstring_columns_left_to_right=[5,4,3,2,1,0],local_ideal_probabilities=ideal.tolist(),
            local_reset_depolarizing_p02_probabilities=channel(.2).tolist(),
            local_uniform_pauli_error_p02_probabilities=channel(4*.2/3).tolist())
        budget.finish(row['circuit_id'],{'analytic_calls':3,'shots':0})
    noise=[{'id':0,'noise_type':'depolarizing','data':{'prob':.2,'num_qubits':1}}]
    rules=[{'noise_id':0,'add_type':0,'gates':['x'],'qubits':[0]}]
    batches=[]
    for target in ['tianyan_sw','tianyan_swn']:
        for start in range(0,64,5):
            bid=target+f'_{start//5:03d}'
            batch={'batch_id':bid,'target':target,'shots':1024,'circuits':[
                {k:row[k] for k in ['circuit_id','qcis','measurement_order']} for row in rows[start:start+5]]}
            if target=='tianyan_swn':batch.update(noise=noise,rules=rules)
            path=out/'batches'/(bid+'.json');write_json(path,batch)
            batches.append({'batch_id':bid,'target':target,'path':str(path.relative_to(out)),'sha256':digest(path)})
    write_json(out/'reference_freeze.json',{'created_at':utc(),'reference_circuits':rows,'batches':batches,
        'counts':{'circuits_each_backend':64,'atomic_batches_each_backend':13,'shots_each_backend':65536,'shots_total':131072},
        'selection_rule':'FIVE_CALIBRATIONS_SIXTEEN_EQUIDISTANT_E02_KEYS_FIRST_43_FROZEN_E05_JOBS',
        'model_results_used_for_selection':False,'sdk_reference_analytic_calls':64,'local_density_evolutions':128,
        'noise':noise,'rules':rules,'noise_scope':'POST_X_GATE_Q0_INPUT_IDENTITY_PAIR_AND_EXISTING_X_GATES',
        'channel_comparison':'Predeclared reset-depolarizing and uniform-nonidentity-Pauli conventions are reported separately.',
        'cloud_submission_concurrency':1,'cloud_query_cadence_seconds':60,
        'resource_ledger_sha256':digest(out/'local_reference_budget/resource_ledger.json'),
        'e02_freeze_sha256':digest(e02/'freeze.json'),'quantum_freeze_sha256':digest(root/'quantum_freeze.json'),
        'implementation_sha256':digest(__file__),'hardware_write_requests':0})
    print(json.dumps({'state':'REFERENCE_FROZEN','circuits':64,'batches':26,'shots':131072}),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--campaign-root',type=Path,required=True)
    p.add_argument('--data',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();freeze(a.campaign_root,a.data,a.output)

"""Prepare a CX-decomposed cloud reference revision; inspect existing receipts locally."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from research_common import digest,write_json,utc,Budget
from quantum_search import sdk_probabilities
from cloud_sdk import validate_results


def cx_to_cz(qcis):
    lines=[]
    for line in qcis.splitlines():
        parts=line.split()
        if parts and parts[0]=='CX':
            control,target=parts[1:]
            lines.extend([f'H {target}',f'CZ {control} {target}',f'H {target}'])
        else:lines.append(line)
    # The cloud noisy backend fails on a terminal empty QCIS line (v6 controls).
    return '\n'.join(lines).rstrip('\r\n')


def prepare(parent,out):
    reference=json.loads((parent/'reference_freeze.json').read_text());rows=[]
    budget=Budget(out/'local_equivalence_budget',{'cpu_seconds':600,'analytic_calls':64,'shots':0},
                  {'equivalence':{'cpu_seconds':600,'analytic_calls':64,'shots':0}})
    for original in reference['reference_circuits']:
        row=dict(original);qcis=cx_to_cz(original['qcis'])
        budget.admit(original['circuit_id'],'equivalence',{'cpu_seconds':8,'analytic_calls':1,'shots':0})
        _,probability=sdk_probabilities(qcis)
        error=float(np.max(np.abs(probability-np.array(original['local_ideal_probabilities']))))
        if error>1e-9:raise ValueError('CX_CZ_EQUIVALENCE')
        row.update(circuit_id='native_'+original['circuit_id'],qcis=qcis,
            qcis_sha256=hashlib.sha256(qcis.encode()).hexdigest(),parent_qcis_sha256=original['qcis_sha256'],
            sdk_equivalence_max_error=error,transformation='CX(c,t) = H(t) CZ(c,t) H(t)',
            noise_equivalence='X gate positions and the post-X-Q0 channel are preserved; each intervening ideal unitary is identical.')
        rows.append(row);budget.finish(original['circuit_id'],{'analytic_calls':1,'shots':0})
    batches=[]
    for target in ['tianyan_sw','tianyan_swn']:
        for start in range(0,len(rows),5):
            bid='native_'+target+f'_{start//5:03d}'
            batch={'batch_id':bid,'target':target,'shots':1024,
                'circuits':[{k:r[k] for k in ['circuit_id','qcis','measurement_order']} for r in rows[start:start+5]]}
            if target=='tianyan_swn':batch.update(noise=reference['noise'],rules=reference['rules'])
            path=out/'batches'/(bid+'.json');write_json(path,batch)
            batches.append({'batch_id':bid,'target':target,'path':str(path.relative_to(out)),'sha256':digest(path)})
    write_json(out/'reference_freeze.json',dict(reference,created_at=utc(),reference_circuits=rows,batches=batches,
        parent_reference_sha256=digest(parent/'reference_freeze.json'),implementation_sha256=digest(__file__),
        revision_scope='CX_TO_CZ_EQUIVALENT_GATE_REPRESENTATION_AND_EXPLICIT_PROVIDER_PROBABILITY_AXIS',
        resource_ledger_sha256=digest(out/'local_equivalence_budget/resource_ledger.json')))
    print(json.dumps({'state':'NATIVE_REFERENCE_PREPARED','circuits':len(rows),'batches':len(batches),
        'maximum_equivalence_error':max(r['sdk_equivalence_max_error'] for r in rows),'external_writes':0}))


def inspect(ledger,out):
    record=json.loads((ledger/'ledger.json').read_text());rows=[]
    for bid,b in record['batches'].items():
        if not b['query_ids']:continue
        frozen_path=ledger/'prepared'/(bid+'.json')
        if not frozen_path.exists():frozen_path=ledger/'batches'/(bid+'.json')
        frozen=json.loads(frozen_path.read_text())
        matches=[]
        for raw in sorted((ledger/'reads').glob('*.raw.json')):
            payload=json.loads(raw.read_text())
            if payload.get('code')!=0 or not isinstance(payload.get('data'),dict):continue
            values=payload['data'].get('experimentResultModelList',[])
            ids={str(x.get('experimentTaskId')) for x in values}
            if set(b['query_ids'])==ids:
                results=validate_results(payload,b['query_ids'],frozen['batch']['circuits'],frozen['batch']['shots'])
                if len(results)==len(b['query_ids']):matches.append((raw,results))
        if not matches:continue
        raw,results=matches[-1]
        row={'batch_id':bid,'results':results,'raw_response_sha256':digest(raw),'raw_path':str(raw),
             'request_sha256':frozen['request_sha256'],'prepared_sha256':digest(frozen_path),
             'original_ledger_state':b['state'],'scientific_status':'REAL_CLOUD_SIMULATOR_RESULT'}
        path=out/(bid+'.json');write_json(path,row);rows.append({'batch_id':bid,'path':path.name,'sha256':digest(path),'circuits':len(results)})
    write_json(out/'inspection.json',{'created_at':utc(),'parent_ledger_sha256':digest(ledger/'ledger.json'),
        'records':rows,'implementation_sha256':digest(__file__),'parser_sha256':digest(Path(__file__).with_name('cloud_sdk.py')),
        'network_calls':0,'original_ledger_modified':False})
    print(json.dumps({'state':'EXISTING_RAW_RESULTS_INSPECTED','batches':len(rows),'circuits':sum(x['circuits'] for x in rows)}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['prepare','inspect']);p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    (prepare if a.mode=='prepare' else inspect)(a.input,a.output)

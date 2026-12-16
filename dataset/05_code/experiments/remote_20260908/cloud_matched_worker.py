"""One immutable cloud-reference shard; no submission replay on recovery."""
from pathlib import Path
import argparse
import json
import time
import cloud_sdk as sdk
from cloud_noise_reproduction_v4 import GatedTLS, verify_spec, terminal_failure


def check_manifest(directory, spec):
    binding = sdk.read_json(directory / 'execution_binding.json')
    sdk.require(sdk.digest(sdk.read_bytes(directory/'package.json')) == binding['package_sha256'], 'PACKAGE_BINDING')
    manifest = sdk.read_json(directory/'manifest.json')
    sdk.require(sdk.digest(sdk.read_bytes(directory/'manifest.json')) == binding['manifest_sha256'], 'MANIFEST_BINDING')
    sdk.require(manifest['run_id'] == spec['run_id'], 'MANIFEST_RUN')
    rows = manifest['batches']
    sdk.require(len({r['batch_id'] for r in rows}) == len(rows), 'MANIFEST_UNIQUE_BATCHES')
    ids = []
    for row in rows:
        raw = sdk.read_bytes(directory/'batches'/(row['batch_id']+'.json'))
        sdk.require(sdk.digest(raw) == row['sha256'], 'MANIFEST_BATCH_SHA')
        batch = json.loads(raw)
        sdk.require(batch['batch_id'] == row['batch_id'] and batch['target'] == 'tianyan_swn', 'MANIFEST_BATCH_IDENTITY')
        sdk.require(all(not c['qcis'].endswith(('\r','\n')) for c in batch['circuits']), 'TERMINAL_QCIS_NEWLINE')
        ids += [c['circuit_id'] for c in batch['circuits']]
    sdk.require(len(ids) == len(set(ids)) == manifest['circuit_count'], 'MANIFEST_CIRCUIT_COVERAGE')
    return manifest


def controls_audit(app, manifest):
    expected = manifest['control_expected_probabilities']
    rows=[]
    ledger=app.load_ledger()
    for bid in ledger['batches']:
        for qid in ledger['batches'][bid]['query_ids']:
            r=sdk.read_json(app.root/'results'/(qid+'.json'))
            reference=expected[r['circuit_id']]
            tv=sum(abs(r['probabilities'].get(k,0)-reference.get(k,0)) for k in set(reference)|set(r['probabilities']))/2
            rows.append({'circuit_id':r['circuit_id'],'query_id':qid,'total_variation':tv,'maximum':.06})
    sdk.require(len(rows)==len(expected) and all(r['total_variation']<.06 for r in rows),'NOISE_SEMANTICS_MISMATCH')
    return {'state':'PASS','controls':rows,'threshold_predeclared':.06,'shots_each':1024}


def execute(spec_path, mode):
    spec=verify_spec(spec_path);directory=spec_path.parent
    manifest=check_manifest(directory,spec)
    stop=Path(manifest['shared_stop_path'])
    sdk.require(stop.parent.resolve().is_relative_to(Path(spec['campaign_path']).parents[1]),'STOP_PATH_SCOPE')
    def credential(name):
        sdk.require(name=='TIANYAN176_CONNECTION_KEY','CREDENTIAL_SCOPE')
        return sdk.load_credential(name)
    def new_app():
        return sdk.CloudPackage(spec['campaign_path'],directory/'package.json',
            credential_loader=credential,transport=GatedTLS(directory/'network_gates'))
    app=new_app()
    if mode=='observe':
        sdk.require(not (directory/'observation.json').exists(),'OBSERVATION_CONSUMED')
        sdk.write_once(directory/'observation.intent.json',{'run_id':spec['run_id'],'started_at':sdk.utc().isoformat()})
        result=app.observe('devices','tianyan_swn')
        sdk.write_once(directory/'observation.json',result);print(json.dumps(result));return
    sdk.require(not (directory/'run.intent.json').exists(),'SHARD_ALREADY_STARTED')
    sdk.write_once(directory/'run.intent.json',{'run_id':spec['run_id'],'manifest_sha256':sdk.digest(sdk.read_bytes(directory/'manifest.json')),'started_at':sdk.utc().isoformat(),'automatic_submit_retry':False})
    progress={'run_id':spec['run_id'],'state':'RUNNING','completed_circuits':0,'completed_batches':0}
    try:
        for row in manifest['batches']:
            sdk.require(not stop.exists(),'CAMPAIGN_STOPPED')
            app.prepare(sdk.read_json(directory/'batches'/(row['batch_id']+'.json')))
        for row in manifest['batches']:
            sdk.require(not stop.exists(),'CAMPAIGN_STOPPED')
            bid=row['batch_id'];app=new_app();app.submit(bid)
            for attempt in range(manifest['query_attempts_max']):
                if attempt:time.sleep(manifest['query_cadence_seconds'])
                try:
                    app=new_app();result=app.query(bid)
                except sdk.ContractError:
                    failure=terminal_failure(app,bid)
                    if failure:sdk.write_once(directory/(bid+'.provider_failure.json'),failure)
                    raise
                if result['state']=='COMPLETED':break
            sdk.require(result['state']=='COMPLETED','ORIGINAL_QUERY_IDS_PENDING')
            progress['completed_circuits']+=row['circuits'];progress['completed_batches']+=1
            progress['observed_at']=sdk.utc().isoformat()
            sdk.replace_json(directory/'progress.json',progress)
            print(json.dumps(progress),flush=True)
        if 'control_expected_probabilities' in manifest:
            sdk.write_once(directory/'control_audit.json',controls_audit(app,manifest))
        progress.update(state='COMPLETED',valid_shots=manifest['circuit_count']*1024,
                        ledger_sha256=sdk.digest(sdk.read_bytes(app.root/'ledger.json')))
        sdk.write_once(directory/'result.json',progress)
        sdk.replace_json(directory/'progress.json',progress)
    except Exception as error:
        code=error.code if isinstance(error,sdk.ContractError) else type(error).__name__
        failure=dict(progress,state='STOPPED',code=code,observed_at=sdk.utc().isoformat(),automatic_submit_retry=False)
        sdk.write_once(directory/'failure.json',failure)
        if not stop.exists():
            try:sdk.write_once(stop,failure)
            except FileExistsError:pass
        sdk.replace_json(directory/'progress.json',failure)
        print(json.dumps(failure),flush=True)
        raise SystemExit(2)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--spec',type=Path,required=True);p.add_argument('--mode',choices=['observe','run'],default='run')
    a=p.parse_args();execute(a.spec,a.mode)

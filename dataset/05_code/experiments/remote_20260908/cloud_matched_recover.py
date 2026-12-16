"""Resume known control IDs and unused frozen batches after the login lifecycle stop."""
from pathlib import Path
import argparse
import time
import json
import cloud_sdk as sdk
from cloud_noise_reproduction_v4 import GatedTLS,verify_spec,terminal_failure
from cloud_matched_worker import check_manifest,controls_audit


def main(binding_path):
    b=sdk.read_json(binding_path)
    sdk.require(b['implementation_sha256']==sdk.digest(Path(__file__).read_bytes()),'RECOVERY_IMPLEMENTATION_SHA')
    spec_path=Path(b['spec_path']);directory=spec_path.parent
    sdk.require(sdk.digest(spec_path.read_bytes())==b['spec_sha256'],'RECOVERY_PARENT_SHA')
    spec=verify_spec(spec_path);m=check_manifest(directory,spec)
    sdk.require(sdk.read_json(directory/'failure.json')['code']=='LOGIN_TARGET_OR_RELOGIN','RECOVERY_CAUSE')
    sdk.write_once(directory/'recovery.intent.json',{'binding_sha256':sdk.digest(binding_path.read_bytes()),'started_at':sdk.utc().isoformat()})
    def app():return sdk.CloudPackage(spec['campaign_path'],directory/'package.json',transport=GatedTLS(directory/'recovery_gates'))
    progress={'run_id':spec['run_id'],'state':'RUNNING','completed_circuits':0,'completed_batches':0,'recovery':'KNOWN_IDS_AND_UNUSED_FROZEN_BATCHES'}
    try:
        for row in m['batches']:
            a=app();ledger=a.load_ledger();sdk.require(not a.hazards(ledger),'RECOVERY_STICKY_HAZARD')
            state=ledger['batches'][row['batch_id']]['state']
            sdk.require(state in ['PREPARED','QUERY_ID_PERSISTED','PENDING','COMPLETED'],'RECOVERY_STATE')
            if state=='PREPARED':a.submit(row['batch_id'])
            for attempt in range(m['query_attempts_max']):
                if attempt:time.sleep(m['query_cadence_seconds'])
                a=app();r=a.query(row['batch_id'])
                if r['state']=='COMPLETED':break
            sdk.require(r['state']=='COMPLETED','ORIGINAL_QUERY_IDS_PENDING')
            progress['completed_batches']+=1;progress['completed_circuits']+=row['circuits']
            sdk.replace_json(directory/'recovery_progress.json',progress)
            print(json.dumps(progress),flush=True)
        sdk.write_once(directory/'control_audit.json',controls_audit(app(),m))
        progress.update(state='COMPLETED',valid_shots=progress['completed_circuits']*1024)
        sdk.write_once(directory/'recovery_result.json',progress)
        sdk.replace_json(directory/'recovery_progress.json',progress)
    except sdk.ContractError as error:
        f=terminal_failure(a,row['batch_id'])
        if f:sdk.write_once(directory/'recovery_provider_failure.json',f)
        progress.update(state='STOPPED',code=error.code)
        sdk.write_once(directory/'recovery_failure.json',progress)
        print(json.dumps(progress));raise SystemExit(2)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--binding',type=Path,required=True);main(p.parse_args().binding)

"""Bounded read-only polling of all persisted control IDs."""
from pathlib import Path
import argparse,json,time
import cloud_sdk as sdk
from cloud_noise_reproduction_v4 import GatedTLS,verify_spec,terminal_failure
from cloud_matched_worker import check_manifest,controls_audit
def main(path):
 b=sdk.read_json(path);sdk.require(b['implementation_sha256']==sdk.digest(Path(__file__).read_bytes()),'POLL_CODE_SHA')
 sp=Path(b['spec_path']);d=sp.parent;sdk.require(sdk.digest(sp.read_bytes())==b['spec_sha256'],'POLL_SPEC_SHA')
 s=verify_spec(sp);m=check_manifest(d,s)
 sdk.write_once(d/'all_ids_poll.intent.json',{'binding_sha256':sdk.digest(path.read_bytes()),'started_at':sdk.utc().isoformat(),'actions':['LOGIN','QUERY'],'max_sweeps':120,'cadence_seconds':60})
 def app():return sdk.CloudPackage(s['campaign_path'],d/'package.json',transport=GatedTLS(d/'all_ids_poll_gates'))
 ids=app().load_ledger()
 sdk.require(all(v['state'] in ['QUERY_ID_PERSISTED','PENDING','COMPLETED'] for v in ids['batches'].values()),'ALL_IDS_MUST_BE_PERSISTED')
 for sweep in range(120):
  if sweep:time.sleep(60)
  completed=0
  for row in m['batches']:
   a=app()
   try:r=a.query(row['batch_id'])
   except sdk.ContractError as e:
    f=terminal_failure(a,row['batch_id'])
    sdk.write_once(d/'all_ids_poll_failure.json',{'code':e.code,'batch_id':row['batch_id'],'provider_failure':f,'observed_at':sdk.utc().isoformat()});raise
   completed+=r['state']=='COMPLETED'
  progress={'state':'RUNNING','sweep':sweep+1,'completed_controls':completed,'observed_at':sdk.utc().isoformat()}
  sdk.replace_json(d/'all_ids_poll_progress.json',progress);print(json.dumps(progress),flush=True)
  if completed==len(m['batches']):
   result=controls_audit(app(),m)
   p=d/'control_audit.json'
   if p.exists():sdk.require(sdk.read_json(p)==result,'CONTROL_AUDIT_CHANGED')
   else:sdk.write_once(p,result)
   sdk.write_once(d/'all_ids_poll_result.json',dict(progress,state='COMPLETED'));return
 sdk.write_once(d/'all_ids_poll_result.json',dict(progress,state='KNOWN_IDS_STILL_PENDING'))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--binding',type=Path,required=True);main(p.parse_args().binding)


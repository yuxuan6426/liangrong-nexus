"""One-time pipeline of unused control batches; never replay a consumed ID."""
from pathlib import Path
import argparse,json
import cloud_sdk as sdk
from cloud_noise_reproduction_v4 import GatedTLS,verify_spec
from cloud_matched_worker import check_manifest

def main(path):
    b=sdk.read_json(path)
    sdk.require(b['implementation_sha256']==sdk.digest(Path(__file__).read_bytes()),'PIPELINE_CODE_SHA')
    sp=Path(b['spec_path']);d=sp.parent
    sdk.require(sdk.digest(sp.read_bytes())==b['spec_sha256'],'PIPELINE_SPEC_SHA')
    s=verify_spec(sp);m=check_manifest(d,s)
    sdk.require(sdk.read_json(d/'failure.json')['code']=='LOGIN_TARGET_OR_RELOGIN','PIPELINE_CAUSE')
    sdk.write_once(d/'unused_pipeline.intent.json',{'binding_sha256':sdk.digest(path.read_bytes()),'started_at':sdk.utc().isoformat()})
    def app():return sdk.CloudPackage(s['campaign_path'],d/'package.json',transport=GatedTLS(d/'unused_pipeline_gates'))
    records=[]
    for row in m['batches']:
        a=app();ledger=a.load_ledger()
        sdk.require(not a.hazards(ledger),'PIPELINE_HAZARD')
        state=ledger['batches'][row['batch_id']]['state']
        if state!='PREPARED':
            sdk.require(state in ['QUERY_ID_PERSISTED','PENDING','COMPLETED'],'PIPELINE_STATE')
            records.append({'batch_id':row['batch_id'],'action':'SKIPPED_CONSUMED','state':state})
            continue
        try:
            result=a.submit(row['batch_id'])
            records.append({'batch_id':row['batch_id'],'action':'FIRST_SUBMIT','result':result})
        except sdk.ContractError as e:
            current=app().load_ledger()['batches'][row['batch_id']]
            if e.code=='PACKAGE_STICKY_STOP_OR_CONSUMED' and current['state'] in ['QUERY_ID_PERSISTED','PENDING','COMPLETED']:
                records.append({'batch_id':row['batch_id'],'action':'SKIPPED_CONCURRENT_CLAIM','state':current['state']})
            else:raise
        sdk.replace_json(d/'unused_pipeline_progress.json',{'records':records,'observed_at':sdk.utc().isoformat()})
    sdk.write_once(d/'unused_pipeline_result.json',{'state':'COMPLETED','records':records,'automatic_submit_retry':False})
    print(json.dumps({'state':'COMPLETED','first_submits':sum(r['action']=='FIRST_SUBMIT' for r in records)}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--binding',type=Path,required=True);main(p.parse_args().binding)


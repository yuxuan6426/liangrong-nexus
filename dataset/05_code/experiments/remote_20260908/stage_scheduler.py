"""Run a frozen collection of independent local jobs in reserved CPU slots."""
from __future__ import annotations
import argparse
import concurrent.futures
import json
from pathlib import Path
import subprocess
import threading
from research_common import digest, write_json, utc


def run(plan_path):
    plan=json.loads(plan_path.read_text()); root=Path(plan['campaign_root'])
    directory=root/'stages'/plan['stage_id']; directory.mkdir(parents=True,exist_ok=True)
    intent=directory/'intent.json'
    if intent.exists():
        raise FileExistsError('STAGE_ALREADY_CLAIMED')
    write_json(intent,{'plan_sha256':digest(plan_path),'plan':plan,'started_at':utc()})
    jobs=iter(plan['jobs']); lock=threading.Lock(); stopped=threading.Event(); results=[]
    def worker(slot):
        while not stopped.is_set():
            with lock:
                job=next(jobs,None)
            if job is None: return
            unit=dict(job,cpu_affinity=slot)
            script=Path(unit['command'][2])
            if digest(script)!=unit['script_sha256']:
                stopped.set(); raise ValueError('FROZEN_JOB_SCRIPT_SHA')
            path=directory/(unit['job_id']+'.json');write_json(path,unit)
            call=subprocess.run([unit['command'][0],'-B',plan['supervisor'],'--job',str(path)],capture_output=True,text=True)
            state_path=root/'jobs'/unit['job_id']/'state.json'
            state=json.loads(state_path.read_text()) if state_path.exists() else {'state':'SUPERVISOR_START_FAILED'}
            record={'job_id':unit['job_id'],'state':state['state'],'supervisor_exit':call.returncode,
                    'state_sha256':digest(state_path) if state_path.exists() else None,
                    'cpu_seconds':state.get('cpu_seconds'), 'finished_at':utc()}
            (directory/(unit['job_id']+'.supervisor.txt')).write_text(call.stdout+'\n'+call.stderr)
            with lock:
                results.append(record)
                write_json(directory/'progress.json',{'completed':len(results),'total':len(plan['jobs']),
                    'records':results,'updated_at':utc()},replace=True)
                print(json.dumps(record),flush=True)
            if state['state']!='COMPLETED' or call.returncode:
                stopped.set(); return
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(plan['slots'])) as pool:
        futures=[pool.submit(worker,slot) for slot in plan['slots']]
        for future in futures: future.result()
    state='COMPLETED' if len(results)==len(plan['jobs']) and all(x['state']=='COMPLETED' for x in results) else 'REVIEW_REQUIRED'
    write_json(directory/'result.json',{'state':state,'plan_sha256':digest(plan_path),'records':results,
                'requested_jobs':len(plan['jobs']),'finished_at':utc()})
    if state!='COMPLETED':raise RuntimeError('LOCAL_STAGE_REVIEW_REQUIRED')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);run(p.parse_args().plan)

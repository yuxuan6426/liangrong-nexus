"""One authorized fresh control set; each batch is submitted once, then queried."""
from pathlib import Path
import argparse
import json
import time
import cloud_sdk as sdk
from cloud_noise_reproduction_v4 import verify_spec, GatedTLS
from cloud_matched_worker import check_manifest, controls_audit


def execute(path):
    spec = verify_spec(path)
    directory = path.parent
    manifest = check_manifest(directory, spec)
    sdk.require(manifest['circuit_count'] == 7 and len(manifest['batches']) == 7, 'RECOMPILED_SCOPE')
    parent = manifest['parent_reference']
    sdk.require(parent['fresh_resubmission_authorized'] is True and parent['max_resubmissions_per_circuit'] == 1, 'RESUBMISSION_AUTHORIZATION')
    sdk.write_once(directory / 'run.intent.json', {'run_id': spec['run_id'], 'started_at': sdk.utc().isoformat(),
                   'authorization_sha256': spec['authorization_sha256'], 'automatic_submit_retry': False})
    def app():
        return sdk.CloudPackage(spec['campaign_path'], directory / 'package.json',
                                transport=GatedTLS(directory / 'network_gates'))
    stop = Path(manifest['shared_stop_path'])
    sdk.require(stop.parent.resolve().is_relative_to(Path(spec['campaign_path']).parents[1]), 'STOP_PATH_SCOPE')
    progress = {'state': 'PREPARING', 'submitted_circuits': 0, 'completed_circuits': 0, 'query_ids': []}
    try:
        a = app()
        sdk.require(not a.load_ledger()['batches'], 'FRESH_LEDGER_REQUIRED')
        for row in manifest['batches']:
            a.prepare(sdk.read_json(directory / 'batches' / (row['batch_id'] + '.json')))
        for row in manifest['batches']:
            sdk.require(not stop.exists(), 'RECOMPILED_STOPPED')
            a = app()
            a.submit(row['batch_id'])
            qids = a.load_ledger()['batches'][row['batch_id']]['query_ids']
            progress['query_ids'] += qids
            progress['submitted_circuits'] += len(qids)
            progress.update(state='SUBMITTING', observed_at=sdk.utc().isoformat())
            sdk.replace_json(directory / 'progress.json', progress)
            print(json.dumps(progress), flush=True)
        sdk.require(len(set(progress['query_ids'])) == 7, 'RECOMPILED_ID_UNIQUENESS')
        sdk.write_once(directory / 'submission_result.json', dict(progress, state='QUERY_IDS_PERSISTED'))
        for sweep in range(120):
            if sweep:
                time.sleep(60)
            complete = 0
            for row in manifest['batches']:
                complete += app().query(row['batch_id'])['state'] == 'COMPLETED'
            progress.update(state='QUERYING', sweep=sweep + 1, completed_circuits=complete, observed_at=sdk.utc().isoformat())
            sdk.replace_json(directory / 'progress.json', progress)
            print(json.dumps(progress), flush=True)
            if complete == 7:
                sdk.write_once(directory / 'control_audit.json', controls_audit(app(), manifest))
                sdk.write_once(directory / 'result.json', dict(progress, state='COMPLETED', valid_shots=7168))
                return
        sdk.write_once(directory / 'query_limit.json', dict(progress, state='KNOWN_IDS_STILL_PENDING'))
    except Exception as error:
        failure = dict(progress, state='STOPPED', code=error.code if isinstance(error, sdk.ContractError) else type(error).__name__,
                       observed_at=sdk.utc().isoformat(), automatic_submit_retry=False)
        sdk.write_once(directory / 'failure.json', failure)
        if not stop.exists():
            sdk.write_once(stop, failure)
        print(json.dumps(failure), flush=True)
        raise SystemExit(2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--spec', type=Path, required=True)
    execute(parser.parse_args().spec)

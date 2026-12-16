"""Execute the 64 original noisy references after the historical control passes."""
from pathlib import Path
from types import SimpleNamespace
import argparse
import hashlib
import json
import sys
import time


def execute(spec_path, manifest_path, manifest_sha):
    spec = json.loads(spec_path.read_text())
    sys.path.insert(0, spec['implementation_root'])
    import cloud_noise_reproduction_v4 as runner
    import cloud_sdk as sdk
    runner.verify_spec(spec_path)
    sdk.require(sdk.digest(sdk.read_bytes(manifest_path)) == manifest_sha, 'NATIVE_MANIFEST_SHA')
    manifest = sdk.read_json(manifest_path)
    directory = spec_path.parent
    sdk.require(manifest['run_id'] == spec['run_id'] and manifest['circuits'] == 64 and
                len(manifest['batches']) == 13, 'NATIVE_SCOPE')
    sdk.require(len({r['batch_id'] for r in manifest['batches']}) == 13 and
                all(type(r['circuits']) is int and 1 <= r['circuits'] <= 5 for r in manifest['batches']) and
                sum(r['circuits'] for r in manifest['batches']) == 64, 'NATIVE_BATCH_COUNTS')
    app = sdk.CloudPackage(spec['campaign_path'], directory / 'package.json')
    sdk.require(app.load_ledger()['batches']['historical_depolarizing']['state'] == 'COMPLETED',
                'HISTORICAL_CONTROL_REQUIRED')
    for row in manifest['batches']:
        sdk.require(sdk.IDENTIFIER.fullmatch(row['batch_id']) and
                    sdk.digest(sdk.read_bytes(directory / 'batches' / (row['batch_id'] + '.json'))) == row['sha256'],
                    'NATIVE_BATCH_SHA')
        batch = sdk.read_json(directory / 'batches' / (row['batch_id'] + '.json'))
        sdk.require(batch['batch_id'] == row['batch_id'] and batch['target'] == 'tianyan_swn' and
                    batch['shots'] == 1024 and len(batch['circuits']) == row['circuits'], 'NATIVE_BATCH_CONTENT')
    progress_path = directory / 'native_progress.json'
    sdk.require(not progress_path.exists(), 'NATIVE_EXECUTION_ALREADY_STARTED')
    progress = {'run_id': spec['run_id'], 'state': 'RUNNING', 'completed_circuits': 0,
                'completed_batches': 0, 'planned_circuits': 64, 'valid_shots': 0,
                'credential_name': 'TIANYAN176_CONNECTION_KEY', 'manifest_sha256': manifest_sha}
    sdk.write_once(progress_path, progress)
    for index, row in enumerate(manifest['batches']):
        for command in ('prepare', 'submit', 'query'):
            result = None
            for attempt in range(1, 4 if command == 'query' else 2):
                operation = f'native_{index:03d}_{command}_{attempt:02d}'
                code = runner.run(SimpleNamespace(spec=spec_path, command=command,
                    operation=operation, batch_id=row['batch_id']))
                result = sdk.read_json(directory / 'operations' / (operation + '.json'))
                if code != 0:
                    progress.update(state='STOPPED', batch_id=row['batch_id'], last_result=result,
                                    observed_at=sdk.utc().isoformat())
                    sdk.replace_json(progress_path, progress)
                    return 2
                if result['state'] != 'PENDING':
                    break
                if attempt < 3:
                    time.sleep(60)
            if command == 'query' and result['state'] != 'COMPLETED':
                progress.update(state='PENDING_ORIGINAL_IDS_ONLY', batch_id=row['batch_id'],
                                last_result=result, observed_at=sdk.utc().isoformat())
                sdk.replace_json(progress_path, progress)
                return 2
        progress['completed_circuits'] += row['circuits']
        progress['completed_batches'] += 1
        progress['valid_shots'] += row['circuits'] * 1024
        progress['observed_at'] = sdk.utc().isoformat()
        sdk.replace_json(progress_path, progress)
    progress.update(state='COMPLETED', scientific_status='REAL_CLOUD_SIMULATOR_RESULT')
    sdk.replace_json(progress_path, progress)
    print(json.dumps(progress))
    return 0


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--spec', type=Path, required=True)
    p.add_argument('--manifest', type=Path, required=True)
    p.add_argument('--manifest-sha256', required=True)
    a = p.parse_args()
    raise SystemExit(execute(a.spec, a.manifest, a.manifest_sha256))

"""Run one frozen cloud-noise operation with per-request gates and receipts."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
import time
import cloud_sdk as sdk


class GatedTLS:
    def __init__(self, directory):
        self.directory = directory
        self.transport = sdk.DirectTLS()

    def __call__(self, method, path, headers, body):
        snapshot = sdk.resource_gate()
        sdk.require(snapshot['passed'] is True, 'RESOURCE_GATE_FAILED')
        event = self.directory / (str(time.time_ns()) + '.json')
        sdk.write_once(event, {'method': method, 'path': path, 'resource': snapshot,
                              'automatic_retry': False, 'credential_name': 'TIANYAN176_CONNECTION_KEY'})
        sdk.require(0 <= (sdk.utc() - sdk.timestamp(snapshot['observed_at'])).total_seconds() <= 15,
                    'RESOURCE_GATE_STALE')
        return self.transport(method, path, headers, body)


def verify_spec(path):
    spec = sdk.read_json(path)
    sdk.require(spec['schema_version'] == 'qf.cloud-noise-reproduction-run.v1', 'RUN_SCHEMA')
    sdk.require(spec['credential_name'] == 'TIANYAN176_CONNECTION_KEY' and
                spec['target'] == 'tianyan_swn', 'RUN_TARGET_CREDENTIAL')
    sdk.require(spec['implementation_sha256'][Path(__file__).name] ==
                sdk.digest(sdk.read_bytes(__file__)), 'RUNNER_SHA')
    for name, sha in spec['implementation_sha256'].items():
        sdk.require(Path(name).name == name and sdk.digest(sdk.read_bytes(Path(__file__).with_name(name))) == sha,
                    'IMPLEMENTATION_SHA')
    authorization = sdk.read_json(Path(path).parent / 'authorization.json')
    sdk.require(sdk.digest(sdk.read_bytes(Path(path).parent / 'authorization.json')) == spec['authorization_sha256'] and
                authorization['authorized'] is True and authorization['run_id'] == spec['run_id'] and
                authorization['credential_name'] == 'TIANYAN176_CONNECTION_KEY' and
                sdk.timestamp(authorization['issued_at']) <= sdk.utc() <= sdk.timestamp(authorization['expires_at']),
                'AUTHORIZATION_ENVELOPE')
    return spec


def terminal_failure(app, batch_id=None):
    """Derive a terminal failure only from an exact original-ID provider reply."""
    ledger = app.load_ledger()
    query_ids = set(ledger['batches'][batch_id]['query_ids'] if batch_id is not None else ledger['query_ids'])
    if not query_ids:
        return None
    for receipt in sorted((app.root / 'reads').glob('*.receipt.json'), reverse=True):
        row = sdk.read_json(receipt)
        if row.get('action') != 'QUERY':
            continue
        raw_path = receipt.with_name(receipt.name.replace('.receipt.json', '.raw.json'))
        raw = sdk.read_bytes(raw_path)
        sdk.require(sdk.digest(raw) == row['response_sha256'], 'QUERY_RAW_SHA')
        response = json.loads(raw)
        message = str(response.get('msg', response.get('message', '')))
        message_ids = set(re.findall(r'(?<![0-9])[0-9]+(?![0-9])', message))
        if response.get('code') == 1 and '运行失败' in message and query_ids <= message_ids:
            return {'state': 'PROVIDER_TERMINAL_FAILURE', 'query_ids': sorted(query_ids),
                    'provider_code': 1, 'provider_message': message,
                    'original_response_sha256': sdk.digest(raw),
                    'original_response_path': str(raw_path), 'valid_shots': 0,
                    'automatic_resubmit': False}
        return None


def run(args):
    sdk.require(args.command in ('observe', 'prepare', 'submit', 'query', 'inventory') and
                isinstance(args.operation, str) and sdk.IDENTIFIER.fullmatch(args.operation) and
                isinstance(args.batch_id, str) and sdk.IDENTIFIER.fullmatch(args.batch_id), 'OPERATION_ID_INVALID')
    spec = verify_spec(args.spec)
    directory = Path(args.spec).parent
    receipt = directory / 'operations' / (args.operation + '.json')
    sdk.require(not receipt.exists(), 'OPERATION_ALREADY_RECORDED')
    package_path = directory / ('observation_package.json' if args.command == 'observe' else 'package.json')
    expected_sha = (spec['observation_package_sha256'] if args.command == 'observe'
                    else sdk.read_json(directory / 'execution_binding.json')['package_sha256'])
    sdk.require(sdk.digest(sdk.read_bytes(package_path)) == expected_sha, 'PACKAGE_BINDING')
    def credential(name):
        sdk.require(name == 'TIANYAN176_CONNECTION_KEY', 'CREDENTIAL_SCOPE')
        return sdk.load_credential(name)
    app = sdk.CloudPackage(spec['campaign_path'], package_path,
        credential_loader=credential, transport=GatedTLS(directory / 'network_gates'))
    sdk.write_once(receipt.with_suffix('.intent.json'), {'command': args.command,
        'operation': args.operation, 'batch_id': args.batch_id, 'run_id': spec['run_id'],
        'authorization_sha256': spec['authorization_sha256'], 'started_at': sdk.utc().isoformat(),
        'automatic_retry': False})
    try:
        if args.command == 'observe':
            result = app.observe('devices', 'tianyan_swn')
        elif args.command == 'prepare':
            result = app.prepare(sdk.read_json(directory / 'batches' / (args.batch_id + '.json')))
        elif args.command == 'inventory':
            result = app.inventory()
        else:
            result = getattr(app, args.command)(args.batch_id)
    except sdk.ContractError as error:
        result = (terminal_failure(app, args.batch_id) if args.command == 'query' else None) or {
            'state': 'STOPPED', 'code': error.code, 'automatic_retry': False}
    result.update(run_id=spec['run_id'], observed_at=sdk.utc().isoformat(),
                  credential_name='TIANYAN176_CONNECTION_KEY')
    sdk.write_once(receipt, result)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['state'] not in ('STOPPED', 'PROVIDER_TERMINAL_FAILURE') else 2


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('observe', 'prepare', 'submit', 'query', 'inventory'))
    parser.add_argument('--spec', type=Path, required=True)
    parser.add_argument('--operation', required=True)
    parser.add_argument('--batch-id', default='historical_depolarizing')
    try:
        raise SystemExit(run(parser.parse_args()))
    except sdk.ContractError as error:
        print(json.dumps({'state': 'STOPPED', 'code': error.code, 'automatic_retry': False}))
        raise SystemExit(2)

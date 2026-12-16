"""Offline reconciliation of hardware raw shots under the original package identity.

Only PROBABILITY_COUNTS_MISMATCH is eligible. Original SDK responses, submission
identities and the frozen v2 parser remain unchanged. Provider probabilities are
retained independently with unverified semantics; counts use the raw shot axis.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
import re

import hardware_recovery_v2 as hw

CODE = Path(__file__).resolve()
POLICY = 'RAW_SHOTS_WITH_INDEPENDENT_PROVIDER_PROBABILITY_V1'
ORIGINAL_FAILURE = 'PROBABILITY_COUNTS_MISMATCH'


def offline_only(*args, **kwargs):
    raise hw.ContractError('OFFLINE_RECONCILIATION_ONLY')


def artifact(path):
    path = Path(path)
    raw = hw.read_bytes(path)
    return {'path': str(path), 'sha256': hw.digest(raw)}, json.loads(raw)


def snapshot_matching(path, raw):
    if path.exists():
        hw.require(hw.read_bytes(path) == raw, 'RECONCILIATION_SNAPSHOT_CHANGED')
    else:
        hw.write_once(path, raw)


def bound_result(app, bid, ledger):
    """Validate every original write/read binding and derive raw counts in memory."""
    row = ledger['batches'][bid]
    hw.require(row['state'] in {'RESULT_INVALID', 'COMPLETED'}, 'RECONCILIATION_STATE')
    frozen = app.batch(bid)
    ids, target = row['query_ids'], row['target']
    hw.require(len(ids) == len(set(ids)) == 5 and row['circuit_count'] == 5 and row['shots'] == 5120,
               'RECONCILIATION_COMPLETE_IDS')
    hw.require(all(ledger['query_ids'].get(qid) == {'batch_id': bid, 'ordinal': i}
                   for i, qid in enumerate(ids)), 'RECONCILIATION_ID_INDEX')
    sources = {}
    for name, path in {
        'package': app.package_path, 'batch': app.root / 'batches' / (bid + '.json'),
        'submit_intent': app.root / 'submit' / (bid + '.intent.json'),
        'submit_receipt': app.root / 'submit' / (bid + '.receipt.json'),
        'submit_response': app.root / 'submit' / (bid + '.response.json'),
        'submit_raw': app.root / 'submit' / (bid + '.raw.json'),
        'calibration': app.root / 'submit' / (bid + '.calibration.json'),
        'billing': app.root / 'submit' / (bid + '.fee.json')}.items():
        sources[name], _ = artifact(path)
    intent = hw.read_json(sources['submit_intent']['path'])
    receipt = hw.read_json(sources['submit_receipt']['path'])
    response = hw.read_json(sources['submit_response']['path'])
    submitted = hw.read_json(sources['submit_raw']['path'])
    fee = hw.read_json(sources['billing']['path'])
    request_sha = frozen['request_sha256']
    hw.require(intent['batch_id'] == receipt['batch_id'] == bid and intent['target'] == receipt['target'] == target
               and intent['package_sha256'] == receipt['package_sha256'] == app.package_sha
               and intent['request_sha256'] == receipt['request_sha256'] == response['request_sha256'] == request_sha
               and intent['run_id'] == frozen['run_id'] and intent['data_epoch'] == frozen['data_epoch']
               and intent['resubmit_allowed'] is False and receipt['resubmit_allowed'] is False
               and receipt['state'] == 'QUERY_ID_PERSISTED' and receipt['query_ids'] == ids
               and response['http_status'] == 200 and submitted.get('code') == 0
               and response['response_sha256'] == sources['submit_raw']['sha256']
               and hw.cloud.query_ids(submitted, 5) == ids, 'RECONCILIATION_SUBMIT_BINDING')
    hw.require(intent['calibration_sha256'] == sources['calibration']['sha256']
               and intent['cost_authorization_evidence_sha256'] == sources['billing']['sha256']
               and intent['billing_policy'] == app.package['billing_policies'][target]
               and fee['target'] == target and fee['package_sha256'] == app.package_sha
               and fee['campaign_id'] == app.package['campaign_id']
               and fee['credential_name'] == hw.credential_name(target)
               and fee['provider_is_toll_observed'] == intent['device']['isToll']
               and hw.timestamp(fee['observed_at']) <= hw.timestamp(intent['claimed_at']) <= hw.timestamp(fee['valid_until']),
               'RECONCILIATION_CALIBRATION_BILLING_BINDING')
    if target == 'tianyan-287':
        hw.require(fee['schema_version'] == 'qf.hardware-paid-execution-evidence.v1'
                   and fee['authorization_sha256'] == hw.digest(hw.canonical(app.package['paid_authorization']))
                   and fee['reserved_campaign_shots'] == app.package['target_budgets'][target]['max_shots'],
                   'RECONCILIATION_PAID_AUTHORITY')
    config = hw.calibrated_config(hw.read_json(sources['calibration']['path']), target)
    hw.require(all(hw.regularity(c['qcis'], config) == c['measurement_order']
                   for c in frozen['batch']['circuits']), 'RECONCILIATION_PHYSICAL_AXIS')
    query_sha = hw.digest(hw.canonical({'query_ids': ids}))
    candidates = []
    for path in sorted((app.root / 'reads').glob('*.intent.json')):
        value = hw.read_json(path)
        if value.get('action') == 'QUERY' and value.get('request_sha256') == query_sha:
            candidates.append(path)
    hw.require(candidates, 'RECONCILIATION_QUERY_INTENT_REQUIRED')
    path = candidates[-1]
    stem = path.name.removesuffix('.intent.json')
    for name, suffix in [('query_intent', 'intent'), ('query_receipt', 'receipt'), ('query_raw', 'raw')]:
        sources[name], _ = artifact(app.root / 'reads' / (stem + '.' + suffix + '.json'))
    read_intent = hw.read_json(sources['query_intent']['path'])
    read_receipt = hw.read_json(sources['query_receipt']['path'])
    for value in (read_intent, read_receipt):
        hw.require(value.get('action') == 'QUERY' and value.get('method') == 'POST'
                   and value.get('path') == hw.TianYanPlatform.QUERY_EXP_PATH
                   and value.get('package_sha256') == app.package_sha and value.get('request_sha256') == query_sha,
                   'RECONCILIATION_QUERY_BINDING')
    hw.require(read_receipt['http_status'] == 200 and read_receipt['response_sha256'] == sources['query_raw']['sha256']
               and all(read_receipt.get(k) == v for k, v in read_intent.items()), 'RECONCILIATION_QUERY_RECEIPT')
    payload = hw.read_json(sources['query_raw']['path'])
    hw.require(payload.get('code') == 0, 'RECONCILIATION_PROVIDER_SUCCESS')
    try:
        hw.cloud.validate_results(payload, ids, frozen['batch']['circuits'], 1024)
    except hw.ContractError as error:
        hw.require(error.code == ORIGINAL_FAILURE, 'RECONCILIATION_FAILURE_NOT_ELIGIBLE')
    else:
        raise hw.ContractError('RECONCILIATION_MISMATCH_REQUIRED')
    stripped = copy.deepcopy(payload)
    auxiliary = {}
    for result in stripped['data']['experimentResultModelList']:
        aliases = [str(result[k]) for k in ('query_id', 'queryId', 'experimentTaskId', 'taskId') if result.get(k) is not None]
        hw.require(aliases and len(set(aliases)) == 1 and aliases[0] in ids and aliases[0] not in auxiliary,
                   'RECONCILIATION_RESULT_ID')
        qid = aliases[0]
        original = result.pop('probability', None)
        probability = json.loads(original) if isinstance(original, str) else original
        order = frozen['batch']['circuits'][ids.index(qid)]['measurement_order']
        hw.require(isinstance(probability, dict) and probability
                   and all(isinstance(k, str) and re.fullmatch('[01]{' + str(len(order)) + '}', k)
                           and type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1
                           for k, v in probability.items())
                   and abs(sum(probability.values()) - 1) <= 0.001, 'RECONCILIATION_PROBABILITY_FORMAT')
        auxiliary[qid] = {'schema_version': 'qf.hardware-provider-probability.v1', 'query_id': qid,
            'raw_value': original, 'parsed_distribution': probability,
            'semantics_status': 'UNVERIFIED_PROVIDER_PROBABILITY', 'axis_status': 'UNVERIFIED',
            'candidate_columns_left_to_right': list(reversed(order)),
            'normalization_sum': sum(probability.values()), 'normalization_tolerance': 0.001,
            'raw_query_parent_sha256': sources['query_raw']['sha256']}
    results = hw.cloud.validate_results(stripped, ids, frozen['batch']['circuits'], 1024)
    hw.require(set(results) == set(auxiliary) == set(ids) and sum(r['shots'] for r in results.values()) == 5120,
               'RECONCILIATION_COMPLETE_RAW_SHOTS')
    for qid, result in results.items():
        reversed_probability = {k[::-1]: v for k, v in auxiliary[qid]['parsed_distribution'].items()}
        auxiliary[qid]['candidate_reverse_axis_max_abs_difference'] = max(
            abs(reversed_probability.get(k, 0) - result['counts'].get(k, 0) / 1024)
            for k in set(reversed_probability) | set(result['counts']))
        result.update(target=target, request_sha256=request_sha, package_sha256=app.package_sha,
            run_id=frozen['run_id'], data_epoch=frozen['data_epoch'], calibration_sha256=intent['calibration_sha256'],
            billing_policy=intent['billing_policy'], cost_authorization_evidence_sha256=intent['cost_authorization_evidence_sha256'],
            source_commit=frozen['source_commit'], workspace_commit=frozen['workspace_commit'],
            parent_freeze_sha256=row['freeze_sha256'], execution_mode='GOVERNED_REAL_HARDWARE',
            scientific_status='REAL_TIANYAN176_RESULT' if target == 'tianyan176' else 'REAL_TIANYAN287_RESULT',
            archive_status='ACTIVE', release_status='NOT_RELEASED', validation_policy=POLICY,
            original_query_failure=ORIGINAL_FAILURE, raw_query_parent_sha256=sources['query_raw']['sha256'],
            provider_probability_columns_left_to_right=None, provider_probability_axis_status='UNVERIFIED',
            parser_sha256=hw.digest(hw.read_bytes(CODE)))
    return results, auxiliary, sources


def reconcile(app, batch_ids=None, *, apply=False):
    """One locked offline correction; each original identity is retained verbatim."""
    with app.scheduler_lock(), app.lock():
        app.authorize('QUERY')
        ledger = app.load_ledger()
        root = app.root / 'result_reconciliation_v1'
        selected = batch_ids if batch_ids is not None else [bid for bid, row in ledger['batches'].items()
            if row['state'] == 'RESULT_INVALID' or (row['state'] == 'COMPLETED' and (root / bid / 'intent.json').exists())]
        hw.require(len(selected) == len(set(selected)), 'RECONCILIATION_DUPLICATE_BATCH')
        # Validate the complete requested set before the first correction is committed.
        validated = {bid: bound_result(app, bid, ledger) for bid in selected}
        summaries = []
        for bid in selected:
            results, auxiliary, sources = validated[bid]
            row = ledger['batches'][bid]
            record = root / bid
            prior_state = row['state']
            base = {'schema_version': 'qf.hardware-result-reconciliation-intent.v1', 'batch_id': bid,
                'package_sha256': app.package_sha, 'query_ids': row['query_ids'], 'request_sha256': row['request_sha256'],
                'original_state': 'RESULT_INVALID', 'original_failure': ORIGINAL_FAILURE, 'policy': POLICY,
                'parser_sha256': hw.digest(hw.read_bytes(CODE)), 'sources': sources, 'external_requests': 0,
                'original_submit_intent_sha256': sources['submit_intent']['sha256']}
            intent_path = record / 'intent.json'
            if intent_path.exists():
                correction = hw.read_json(intent_path)
                hw.require(all(correction.get(k) == v for k, v in base.items()), 'RECONCILIATION_INTENT_CHANGED')
                snapshot = hw.contained(root, correction['prior_ledger_snapshot_path'])
                hw.require(hw.digest(hw.read_bytes(snapshot)) == correction['prior_ledger_sha256'], 'RECONCILIATION_SNAPSHOT_CHANGED')
            else:
                hw.require(prior_state == 'RESULT_INVALID', 'COMPLETED_RECONCILIATION_INTENT_REQUIRED')
                before = hw.read_bytes(app.root / 'ledger.json')
                before_sha = hw.digest(before)
                snapshot_rel = 'snapshots/' + before_sha + '.json'
                correction = {**base, 'claimed_at': hw.utc().isoformat(), 'prior_ledger_sha256': before_sha,
                              'prior_ledger_snapshot_path': snapshot_rel}
                if apply:
                    snapshot_matching(root / snapshot_rel, before)
                    hw.write_once(intent_path, correction)
            correction_sha = hw.digest(hw.canonical(correction))
            if prior_state == 'COMPLETED':
                hw.require(set(row.get('result_sha256', {})) == set(row['query_ids'])
                           and row.get('reconciliation_intent_sha256') == correction_sha, 'COMPLETED_RECONCILIATION_CHANGED')
                for qid, expected in results.items():
                    rp = app.root / 'results' / (qid + '.json')
                    saved = hw.read_json(rp)
                    probability_path = record / (qid + '.provider_probability.json')
                    expected_probability = {**auxiliary[qid], 'parser_sha256': correction['parser_sha256'],
                                            'reconciliation_intent_sha256': correction_sha}
                    expected_result = {**expected, 'reconciliation_intent_sha256': correction_sha,
                        'provider_probability_artifact_path': str(probability_path.relative_to(app.root)),
                        'provider_probability_artifact_sha256': hw.digest(hw.canonical(expected_probability))}
                    hw.require(hw.digest(hw.read_bytes(rp)) == row['result_sha256'][qid]
                               and saved == expected_result and hw.read_json(probability_path) == expected_probability,
                               'COMPLETED_RECONCILIATION_CHANGED')
            if not apply:
                summaries.append({'batch_id': bid, 'state': 'RECONCILIATION_VALIDATED', 'query_ids': row['query_ids'], 'shots': 5120})
                continue
            app.authorize('QUERY')
            result_hashes = {}
            probability_hashes = {}
            for qid, result in results.items():
                probability = auxiliary[qid]
                probability.update(parser_sha256=correction['parser_sha256'], reconciliation_intent_sha256=correction_sha)
                probability_path = record / (qid + '.provider_probability.json')
                hw.write_matching(probability_path, probability)
                probability_hashes[qid] = hw.digest(hw.canonical(probability))
                result.update(reconciliation_intent_sha256=correction_sha,
                    provider_probability_artifact_path=str(probability_path.relative_to(app.root)),
                    provider_probability_artifact_sha256=probability_hashes[qid])
                hw.write_matching(app.root / 'results' / (qid + '.json'), result)
                result_hashes[qid] = hw.digest(hw.canonical(result))
            if prior_state == 'COMPLETED':
                hw.require(row['result_sha256'] == result_hashes and row.get('reconciliation_intent_sha256') == correction_sha,
                           'COMPLETED_RECONCILIATION_CHANGED')
            else:
                row.update(state='COMPLETED', result_sha256=result_hashes, reconciliation_intent_sha256=correction_sha,
                           original_query_failure=ORIGINAL_FAILURE, validation_policy=POLICY)
                app.save_ledger(ledger)
            receipt = {'schema_version': 'qf.hardware-result-reconciliation-receipt.v1', 'batch_id': bid,
                'state': 'COMPLETED', 'original_state': 'RESULT_INVALID', 'original_failure': ORIGINAL_FAILURE,
                'package_sha256': app.package_sha, 'query_ids': row['query_ids'], 'shots': 5120,
                'reconciliation_intent_sha256': correction_sha, 'result_sha256': result_hashes,
                'provider_probability_sha256': probability_hashes, 'parser_sha256': correction['parser_sha256'],
                'raw_query_parent_sha256': sources['query_raw']['sha256'], 'external_requests': 0}
            hw.write_matching(record / 'receipt.json', receipt)
            summaries.append({'batch_id': bid, 'state': 'COMPLETED' if prior_state == 'RESULT_INVALID' else 'ALREADY_COMPLETED',
                              'query_ids': row['query_ids'], 'shots': 5120})
        return {'state': 'OFFLINE_RECONCILIATION_COMPLETE' if apply else 'OFFLINE_RECONCILIATION_VALIDATED',
                'package_sha256': app.package_sha, 'parser_sha256': hw.digest(hw.read_bytes(CODE)),
                'batches': summaries, 'raw_shots': sum(r['shots'] for r in summaries), 'external_requests': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['plan', 'apply'])
    parser.add_argument('--campaign', required=True)
    parser.add_argument('--package', required=True)
    parser.add_argument('--batch-id', action='append')
    args = parser.parse_args()
    try:
        app = hw.HardwareRecovery(args.campaign, args.package, transport=offline_only, credential_loader=offline_only)
        report = reconcile(app, args.batch_id, apply=args.command == 'apply')
        print(json.dumps(report, ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as error:
        print(json.dumps({'state': 'STOPPED', 'code': error.code if isinstance(error, hw.ContractError) else type(error).__name__,
                          'external_requests': 0, 'automatic_retry': False}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

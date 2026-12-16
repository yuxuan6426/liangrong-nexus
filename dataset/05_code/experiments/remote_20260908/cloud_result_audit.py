"""Read saved cloud receipts, verify lineage, and compare matched distributions."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import time
import numpy as np
from research_common import write_json, digest, utc
from cloud_sdk import canonical, validate_results, TianYanPlatform


def count_vector(result, axis):
    columns = result['bitstring_columns_left_to_right']
    assert len(columns) == len(set(columns)) == len(axis) == len(set(axis)) and set(columns) == set(axis)
    assert type(result['shots']) is int and result['shots'] > 0
    vector = np.zeros(2 ** len(axis), dtype=np.int64)
    for bits, count in result['counts'].items():
        assert len(bits) == len(axis) and set(bits) <= {'0', '1'}
        assert type(count) is int and count >= 0
        state = ''.join(bits[columns.index(q)] for q in axis)
        vector[int(state, 2)] += count
    assert vector.sum() == result['shots']
    return vector


def bound_query_reads(ledger, ids, package_sha):
    expected = hashlib.sha256(canonical({'query_ids': ids})).hexdigest()
    for intent_path in sorted((ledger / 'reads').glob('*.intent.json')):
        intent = json.loads(intent_path.read_text())
        if intent.get('action') != 'QUERY' or intent.get('request_sha256') != expected:
            continue
        assert intent['path'] == TianYanPlatform.QUERY_EXP_PATH and intent['package_sha256'] == package_sha
        stem = intent_path.name.removesuffix('.intent.json')
        raw, receipt_path = ledger / 'reads' / (stem + '.raw.json'), ledger / 'reads' / (stem + '.receipt.json')
        if not raw.exists() or not receipt_path.exists():
            continue
        receipt = json.loads(receipt_path.read_text())
        assert receipt['action'] == 'QUERY' and receipt['request_sha256'] == expected
        assert receipt['package_sha256'] == package_sha and receipt['response_sha256'] == digest(raw)
        yield raw, receipt['http_status'], json.loads(raw.read_text())


def terminal_failures(ledger):
    rows = []
    index = json.loads((ledger / 'ledger.json').read_text())
    for batch, row in index['batches'].items():
        if row['query_ids']:
            matches = []
            for path, status, payload in bound_query_reads(ledger, row['query_ids'], index['package_sha256']):
                message = str(payload.get('msg', ''))
                if status == 200 and payload.get('code') == 1 and ('运行失败' in message or 'Run failure:' in message) \
                        and set(re.findall(r'(?<!\d)\d{16,22}(?!\d)', message)) == set(row['query_ids']):
                    matches.append({'batch_id': batch, 'query_ids': row['query_ids'],
                        'state': 'PROVIDER_TERMINAL_FAILURE', 'source_path': str(path),
                        'source_sha256': digest(path), 'original_ledger_state': row['state'],
                        'result_shots': 0, 'reserved_shots': row['shots']})
            if matches:
                rows.append(matches[-1])
    return rows


def audit(root, out):
    start = time.process_time()
    reference_path = root / 'sdk_native_v2/reference_freeze.json'
    reference = json.loads(reference_path.read_text())
    assert reference['parent_reference_sha256'] == digest(root / 'sdk_reference/reference_freeze.json')
    assert reference['resource_ledger_sha256'] == digest(root / 'sdk_native_v2/local_equivalence_budget/resource_ledger.json')
    references = {r['circuit_id']: r for r in reference['reference_circuits']}
    assert len(references) == len(reference['reference_circuits']) == 64
    ledger_root = root / 'E07_sdk_reference_native_v2/ledger'
    ledger = json.loads((ledger_root / 'ledger.json').read_text())
    rows, used_ids = [], set()
    rng = np.random.default_rng(202609082003)
    for bid, batch in sorted(ledger['batches'].items()):
        if batch['target'] != 'tianyan_sw':
            continue
        assert batch['state'] == 'COMPLETED'
        frozen_path = ledger_root / 'batches' / (bid + '.json')
        frozen = json.loads(frozen_path.read_text())
        assert digest(frozen_path) == batch['freeze_sha256']
        assert frozen['package_sha256'] == ledger['package_sha256']
        assert frozen['request_sha256'] == batch['request_sha256'] == hashlib.sha256(canonical(frozen['request'])).hexdigest()
        assert len(batch['query_ids']) == len(frozen['batch']['circuits']) == batch['circuit_count']
        raw_results = []
        for raw_path, http_status, payload in bound_query_reads(ledger_root, batch['query_ids'], ledger['package_sha256']):
            if http_status == 200 and payload.get('code') == 0:
                parsed = validate_results(payload, batch['query_ids'], frozen['batch']['circuits'], frozen['batch']['shots'])
                if len(parsed) == batch['circuit_count']:
                    raw_results.append((raw_path, parsed))
        assert raw_results
        raw_path, parsed_results = raw_results[-1]
        for ordinal, qid in enumerate(batch['query_ids']):
            assert qid not in used_ids
            used_ids.add(qid)
            assert ledger['query_ids'][qid] == {'batch_id': bid, 'ordinal': ordinal}
            path = ledger_root / 'results' / (qid + '.json')
            result = json.loads(path.read_text())
            assert digest(path) == batch['result_sha256'][qid]
            circuit = frozen['batch']['circuits'][ordinal]
            ref = references[circuit['circuit_id']]
            assert hashlib.sha256(circuit['qcis'].encode()).hexdigest() == ref['qcis_sha256']
            assert result['query_id'] == qid and result['circuit_id'] == ref['circuit_id']
            assert result['request_sha256'] == frozen['request_sha256'] and result['shots'] == frozen['batch']['shots']
            assert all(result[k] == v for k, v in parsed_results[qid].items())
            counts = count_vector(result, ref['local_bitstring_columns_left_to_right'])
            probability = np.asarray(ref['local_ideal_probabilities'])
            assert probability.shape == counts.shape and result['shots'] == 1024
            assert abs(probability.sum() - 1) < 1e-10 and probability.min() >= -1e-14
            probability = np.maximum(probability, 0); probability /= probability.sum()
            empirical = counts / result['shots']
            tv = float(np.abs(empirical - probability).sum() / 2)
            resampled = rng.multinomial(result['shots'], probability, size=2000) / result['shots']
            envelope = np.quantile(np.abs(resampled - probability).sum(axis=1) / 2, [.025, .975])
            rows.append({'circuit_id': ref['circuit_id'], 'family': ref['family'], 'query_id': qid,
                'shots': result['shots'], 'total_variation': tv, 'sampling_tv_interval_95': envelope.tolist(),
                'within_pointwise_sampling_interval': bool(envelope[0] - 1e-12 <= tv <= envelope[1] + 1e-12),
                'maximum_probability_error': float(np.max(np.abs(empirical - probability))),
                'counts_axis': ref['local_bitstring_columns_left_to_right'], 'result_sha256': digest(path),
                'reference_qcis_sha256': ref['qcis_sha256'], 'request_sha256': frozen['request_sha256']})
            rows[-1]['raw_response_sha256'] = digest(raw_path)
    assert len(rows) == 64 and sum(r['shots'] for r in rows) == 65536
    groups = {}
    for family in sorted({r['family'] for r in rows}):
        members = [r for r in rows if r['family'] == family]
        groups[family] = {'circuits': len(members), 'mean_tv': float(np.mean([r['total_variation'] for r in members])),
            'maximum_tv': max(r['total_variation'] for r in members),
            'within_pointwise_interval': sum(r['within_pointwise_sampling_interval'] for r in members)}
    report = {'schema_version': 'qf.cloud-reference-distribution-audit.v1', 'created_at': utc(),
        'experiment_id': 'E07', 'campaign_id': 'e01_e07_remote_20260907T160709Z',
        'reference_sha256': digest(reference_path), 'ledger_sha256': digest(ledger_root / 'ledger.json'),
        'implementation_sha256': digest(__file__), 'scientific_status': 'REAL_CLOUD_SIMULATOR_RESULT',
        'analysis_role': 'POST_RESULT_DISTRIBUTION_DIAGNOSTIC',
        'distribution_diagnostic': {'replicates_each': 2000, 'seed': 202609082003,
            'interval_role': 'Pointwise multinomial sampling envelope, conditional on the frozen exact reference.',
            'scope': '64 fixed six-qubit reference circuits; each cloud circuit has 1024 shots.'},
        'cloud_ideal_circuits': 64, 'cloud_ideal_validated_shots': 65536,
        'families': groups, 'circuits': rows,
        'noise_native_failures': terminal_failures(ledger_root),
        'noise_diagnostic_failures': terminal_failures(root / 'E07_sdk_noise_diagnostic_v3/ledger'),
        'cpu_seconds': time.process_time() - start}
    write_json(out, report)
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--campaign-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    report = audit(args.campaign_root, args.output)
    print(json.dumps({k: report[k] for k in ['cloud_ideal_circuits', 'cloud_ideal_validated_shots', 'families', 'cpu_seconds']}))

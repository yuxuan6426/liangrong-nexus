"""Read-only, evidence-linked resource inventory for the remote E01--E07 campaign.

Only explicitly selected metadata are read. No SDK, credentials, network, market
arrays or experiment implementation are loaded. Supervisor and internal CPU are
two views of overlapping work and are never added together.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat

SCHEMA = 'qf.campaign-resource-report.v1'
EXCLUDED = {'.git', '.env', 'data', 'raw', 'clean', 'derived', 'implementation',
            'inputs', 'acquisition', 'python_overlay', '__pycache__', 'node_modules',
            'venv', '.venv', 'environment', 'environments'}
STICKY = {'SUBMIT_INTENT_DURABLE', 'UNKNOWN_SUBMIT_OUTCOME', 'RESULT_INVALID'}
GROUPS = ['E01', 'E02', 'E03', 'E04', 'E05', 'E06', 'E07',
          'E04_E07_SHARED', 'E05_E06_SHARED', 'DATA_PREPARATION', 'UNKNOWN']
SAFE_ID = re.compile(r'^[A-Za-z0-9_.-]+$')


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def numeric_map(value):
    if not isinstance(value, dict) or any(not number(v) for v in value.values()):
        raise ValueError('NONNEGATIVE_FINITE_RESOURCE_MAP')
    return value.copy()


def add_maps(rows):
    result = defaultdict(float)
    for row in rows:
        for key, value in row.items():
            result[key] += value
    return dict(sorted(result.items()))


class Sources:
    """Read each metadata entity once; bind the report to those observed bytes."""
    def __init__(self, root, source_root=None):
        self.root = Path(root).absolute()
        if self.root.is_symlink() or not self.root.is_dir():
            raise ValueError('REGULAR_SOURCE_DIRECTORY')
        self.root = self.root.resolve()
        self.original = PurePosixPath(source_root) if source_root else None
        self.cache = {}
        self.issues = []

    def local(self, name):
        text = str(name)
        path = Path(text)
        if path.is_absolute():
            try:
                path.relative_to(self.root)
            except ValueError:
                if self.original is None:
                    raise ValueError('REFERENCE_OUTSIDE_SOURCE_ROOT')
                try:
                    path = self.root / PurePosixPath(text).relative_to(self.original)
                except ValueError as exc:
                    raise ValueError('REFERENCE_OUTSIDE_SOURCE_ROOT') from exc
        else:
            path = self.root / path
        relative = path.relative_to(self.root)
        if '..' in relative.parts or any(p.startswith('.env') for p in relative.parts):
            raise ValueError('FORBIDDEN_REFERENCE')
        current = self.root
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                raise ValueError('SYMLINK_SOURCE')
        return path

    def read(self, name):
        path = self.local(name)
        key = path.relative_to(self.root).as_posix()
        if key not in self.cache:
            before = path.stat()
            if not stat.S_ISREG(before.st_mode) or before.st_size > 32 * 1024 * 1024:
                raise ValueError('REGULAR_BOUNDED_METADATA_FILE')
            raw = path.read_bytes()
            after = path.stat()
            if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
                raise ValueError('SOURCE_CHANGED_DURING_READ')
            self.cache[key] = (raw, {'path': key, 'sha256': sha(raw), 'bytes': len(raw)})
        raw, ref = self.cache[key]
        return json.loads(raw), ref.copy()

    def optional(self, name):
        path = self.local(name)
        return self.read(path) if path.exists() else (None, None)

    def checked(self, name, expected):
        value, ref = self.read(name)
        if ref['sha256'] != expected:
            raise ValueError('SOURCE_SHA_MISMATCH:' + ref['path'])
        return value, ref

    def issue(self, code, path, **fields):
        self.issues.append(dict(code=code, path=str(path), **fields))

    def candidates(self):
        """Fixed metadata names; market data and implementation trees are pruned."""
        for directory, dirs, files in os.walk(self.root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED and
                             not d.startswith('.') and not (Path(directory) / d).is_symlink())
            relative = Path(directory).relative_to(self.root)
            for name in sorted(files):
                if name.startswith('.env'):
                    continue
                wanted = name in {'resource_ledger.json', 'diagnostic_manifest.json',
                                  'graph_manifest.json', 'inspection.json'}
                wanted |= name == 'state.json' and len(relative.parts) == 2 and relative.parts[0] == 'jobs'
                wanted |= name == 'ledger.json' and relative.name == 'ledger'
                wanted |= relative.parts[:2] == ('stock_v1', 'heads') and name.startswith('selection_') and name.endswith('.json')
                wanted |= relative.parts[:2] == ('stock_v1', 'predictions') and name == 'manifest.json'
                # Root recovery metadata are schema-checked; large summary reports
                # and arrays are not input records for this inventory.
                wanted |= not relative.parts and name.endswith('.json') and (name == 'campaign.json' or 'recovery' in name)
                if wanted:
                    yield Path(directory) / name


def flags(command):
    return {v[2:]: command[i + 1] for i, v in enumerate(command[:-1])
            if isinstance(v, str) and v.startswith('--') and isinstance(command[i + 1], str)}


def command_identity(state):
    command = state.get('command', [])
    script = next((Path(v).name for v in command if isinstance(v, str) and v.endswith('.py')), None)
    index = next((i for i, v in enumerate(command) if isinstance(v, str) and v.endswith('.py')), -1)
    mode = command[index + 1] if index >= 0 and index + 1 < len(command) and not command[index + 1].startswith('--') else None
    return script, mode, flags(command)


def classify_job(state):
    script, mode, f = command_identity(state)
    key = f.get('job-id', state.get('job_id', ''))
    if script in {'run_e01.py', 'run_e02.py'}:
        group = 'E01' if script == 'run_e01.py' else 'E02'
        return group, group + '_CORE'
    if script == 'quantum_search.py':
        group = f.get('experiment')
        if key.lower().startswith(('e05_', 'e06_')):
            group = key[:3].upper()
        if mode == 'select-e06':
            group = 'E06'
        if group in {'E05', 'E06'}:
            return group, group + '_' + (mode or 'UNIT').upper().replace('-', '_')
        if mode == 'freeze':
            return 'E05_E06_SHARED', 'QUANTUM_PROBLEM_FREEZE'
    if script == 'quantum_preproduction.py':
        return 'E07', 'PREPRODUCTION_V1'
    if script == 'quantum_preproduction_recovery.py':
        return 'E07', 'PREPRODUCTION_V2'
    if script == 'materialize_hardware_package.py':
        return 'E07', 'PREPRODUCTION_MATERIALIZATION'
    if script in {'stock_task.py', 'stock_cache.py', 'stock_heads.py', 'stock_finite_shots.py'}:
        return 'E03', {'stock_task.py': 'E03_GRAPH', 'stock_cache.py': 'E03_CACHE',
                       'stock_heads.py': 'E03_HEADS', 'stock_finite_shots.py': 'E03_FINITE_SHOTS'}[script]
    if script == 'mapping_diagnostics.py':
        return 'E02', 'E02_POWER_DIAGNOSTIC'
    if script == 'power_diagnostics.py' and f.get('group') in {'E03', 'E04', 'E07'}:
        return f['group'], f['group'] + '_POWER_DIAGNOSTIC'
    if script == 'stock_finance.py':
        if key.startswith(('E04_', 'E07_')):
            return key[:3], key[:3] + '_FINANCE'
        if mode == 'risk-head':
            return 'E04', 'E04_RISK_HEAD'
        if mode in {'freeze', 'partition'}:
            return 'E04_E07_SHARED', 'FINANCE_PREPARATION'
    if script == 'stock_finance_actions.py':
        original = key.removeprefix('ca_v2__')
        if mode == 'run-path' and key.startswith('ca_v2__') and original.startswith(('E04_', 'E07_')):
            return original[:3], original[:3] + '_FINANCE_ACTIONS_V2'
        if mode == 'freeze':
            return 'E04_E07_SHARED', 'CORPORATE_ACTION_PREPARATION'
    if script == 'stock_report.py':
        group = 'E03' if mode in {'select-prediction', 'report-prediction'} else f.get('group')
        if group in {'E03', 'E04', 'E07'}:
            if PurePosixPath(f.get('finance-root', '')).name == 'finance_actions_v2':
                return group, group + '_STATISTICS_ACTIONS_V2'
            return group, group + '_STATISTICS'
    if script in {'cloud_reference.py', 'cloud_native.py', 'cloud_sdk.py'}:
        return 'E07', 'E07_CLOUD_REFERENCE'
    if script in {'derive_stock.py', 'collect_data.py'}:
        return 'DATA_PREPARATION', 'DATA_PREPARATION'
    return 'UNKNOWN', 'UNKNOWN'


def classify_path(path):
    value = str(path).lower()
    if 'diagnostic' in value and ('qaoa0062' in value or 'preproduction' in value):
        return 'E07', 'PREPRODUCTION_DIAGNOSTIC'
    if value.startswith('target_units_v2/') or value.startswith(('recovery_', 'preproduction_summary_v2')):
        return 'E07', 'PREPRODUCTION_V2'
    if value.startswith(('target_units/', 'logical_preproduction', 'target_freeze')):
        return 'E07', 'PREPRODUCTION_V1'
    if value.startswith(('sdk_', 'e07_sdk_')):
        return 'E07', 'E07_CLOUD_REFERENCE'
    if 'mapping_diagnostic' in value:
        return 'E02', 'E02_POWER_DIAGNOSTIC'
    if '/power_diagnostics/' in value:
        group = re.search(r'/power_diagnostics/(e0[347])/', value)
        if group:
            return group[1].upper(), group[1].upper() + '_POWER_DIAGNOSTIC'
    if value.startswith('stock_v1/'):
        component = 'CACHE' if '/caches/' in value else 'FINITE_SHOTS' if '/finite_shots/' in value else 'HEADS'
        if value.endswith('graph_manifest.json'):
            component = 'GRAPH'
        return 'E03', 'E03_' + component
    if value.startswith('finance_actions_v2/'):
        if '/preparation_budget/' in value:
            return 'E04_E07_SHARED', 'CORPORATE_ACTION_PREPARATION'
        match = re.search(r'(?:/|_)(e0[47])(?:_|\.|/)', value)
        if match:
            group = match[1].upper()
            return group, group + ('_FINANCE_ACTIONS_V2' if '/paths/' in value else '_STATISTICS_ACTIONS_V2')
    if value.startswith('finance_v1/'):
        if '/risk_heads/' in value:
            return 'E04', 'E04_RISK_HEAD'
        if '/prediction_partitions/' in value:
            return 'E04_E07_SHARED', 'FINANCE_PREPARATION'
        match = re.search(r'(?:/|_)(e0[347])(?:_|\.|/)', value)
        if match:
            group = match[1].upper()
            return group, group + ('_FINANCE' if '/paths/' in value else '_STATISTICS')
    if value.startswith(('quantum_units/', 'results/', 'e05_', 'e06_')):
        match = re.search(r'(?:^|/)(e0[1256])(?:_|/)', value)
        if match:
            group = match[1].upper()
            return group, group + ('_CORE' if group in {'E01', 'E02'} else '_RUN_UNIT' if '/quantum' in '/' + value else '_STATISTICS')
    return 'UNKNOWN', 'UNKNOWN'


def expected_artifacts(state, sources):
    script, mode, f = command_identity(state)
    paths = []
    for key in ['output', 'out']:
        if key in f:
            p = f[key]
            paths += [p + '/resource_ledger.json', p + '.budget/resource_ledger.json']
            if script == 'cloud_reference.py':
                paths.append(p + '/local_reference_budget/resource_ledger.json')
            if script == 'stock_finance_actions.py' and mode == 'freeze':
                paths.append(p + '/preparation_budget/resource_ledger.json')
    if 'runs' in f and 'job-id' in f:
        paths.append(f['runs'] + '/' + f['job-id'] + '/resource_ledger.json')
    root = f.get('stock-root')
    if root:
        if script == 'stock_cache.py':
            paths.append(root + '/caches/' + f.get('job-id', '') + '/resource_ledger.json')
        if script == 'stock_heads.py':
            if mode == 'select':
                paths.append(root + '/heads/selection_' + f.get('family', '') + '.json')
            elif mode == 'predict':
                paths.append(root + '/predictions/' + f.get('family', '') + '_' + f.get('graph', '') + '_seed' + f.get('seed', '') + '/manifest.json')
    if script == 'stock_task.py' and 'output' in f:
        paths.append(f['output'] + '/graph_manifest.json')
    root = f.get('finance-root')
    if root:
        if script in {'stock_finance.py', 'stock_finance_actions.py'}:
            suffix = {'partition': 'prediction_partitions', 'risk-head': 'risk_heads/seed' + f.get('seed', ''),
                      'run-path': 'paths/' + f.get('job-id', '')}.get(mode)
            if suffix:
                paths.append(root + '/' + suffix + '/resource_ledger.json')
        elif script == 'stock_report.py' and mode:
            group = 'E03_stats' if mode.endswith('prediction') else f.get('group', '')
            paths.append(root + '/' + mode.split('-')[0] + '_' + group + '.budget/resource_ledger.json')
        elif script == 'power_diagnostics.py':
            paths.append(root + '/power_diagnostics/' + f.get('group', '') + '/resource_ledger.json')
    result = set()
    for path in paths:
        try:
            result.add(sources.local(path).relative_to(sources.root).as_posix())
        except ValueError:
            pass
    return result


def validate_counts(value, qid, expected_shots, circuit_id):
    if value.get('query_id') != qid or value.get('circuit_id') != circuit_id:
        raise ValueError('TERMINAL_RESULT_IDENTITY')
    shots = value.get('shots')
    order = value.get('measurement_order')
    if type(shots) is not int or shots != expected_shots or shots <= 0:
        raise ValueError('TERMINAL_SHOTS')
    if not isinstance(order, list) or not order or any(type(q) is not int or q < 0 for q in order) or len(set(order)) != len(order):
        raise ValueError('MEASUREMENT_ORDER')
    if value.get('bitstring_columns_left_to_right') != order:
        raise ValueError('BITSTRING_COLUMN_ORDER')
    counts = value.get('counts')
    if not isinstance(counts, dict) or not counts or any(
            not isinstance(k, str) or len(k) != len(order) or set(k) - {'0', '1'} or type(v) is not int or v < 0
            for k, v in counts.items()) or sum(counts.values()) != shots:
        raise ValueError('COUNTS_SHOT_CONSERVATION')
    return {'query_id': qid, 'circuit_id': circuit_id, 'shots': shots,
            'measurement_order': order, 'counts_sha256': sha(json.dumps(counts, sort_keys=True).encode())}


def cloud_inventory(sources, cloud_ledgers, inspections):
    batches, accepted, terminal = [], {}, {}
    derived = []
    for path, doc, ref in inspections:
        if doc.get('network_calls') != 0 or doc.get('original_ledger_modified') is not False:
            continue
        for item in doc.get('records', []):
            try:
                batch, bref = sources.checked(path.parent / item['path'], item['sha256'])
                # A read-only reparse retains its original ledger identity and raw response binding.
                _, rawref = sources.checked(batch['raw_path'], batch['raw_response_sha256'])
                derived.append((doc, ref, batch, bref, rawref))
            except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
                sources.issue('DERIVED_READBACK_BINDING', ref['path'], reason=str(exc))
    packages = []
    for path, doc, ref in cloud_ledgers:
        base = path.parent
        packages.append({'source': ref, 'package_sha256': doc.get('package_sha256'),
                         'campaign_id': doc.get('campaign_id'),
                         'read_requests_reserved': doc.get('read_requests_reserved')})
        for bid, row in sorted(doc.get('batches', {}).items()):
            b = None
            try:
                if not SAFE_ID.fullmatch(bid):
                    raise ValueError('BATCH_ID')
                ids, count, total = row.get('query_ids', []), row['circuit_count'], row['shots']
                if type(count) is not int or not 1 <= count <= 5 or type(total) is not int or total <= 0 or total % count:
                    raise ValueError('BATCH_SHOTS_AND_WIDTH')
                if not isinstance(ids, list) or any(not isinstance(qid, str) or not qid or not SAFE_ID.fullmatch(qid) for qid in ids):
                    raise ValueError('FULL_QUERY_ID_STRINGS')
                if len(set(ids)) != len(ids) or len(ids) not in {0, count}:
                    raise ValueError('COMPLETE_UNIQUE_QUERY_ID_RECEIPT')
                frozen, fref = sources.checked(base / 'batches' / (bid + '.json'), row['freeze_sha256'])
                if frozen['request_sha256'] != row['request_sha256'] or frozen['package_sha256'] != doc['package_sha256']:
                    raise ValueError('BATCH_PACKAGE_REQUEST_BINDING')
                if (frozen['batch']['shots'] * count != total or frozen['batch']['target'] != row['target'] or
                    [c['circuit_id'] for c in frozen['batch']['circuits']] != row['circuit_ids']):
                    raise ValueError('FROZEN_BATCH_AXES')
                intent, iref = sources.optional(base / 'submit' / (bid + '.intent.json'))
                response, rref = sources.optional(base / 'submit' / (bid + '.response.json'))
                receipt, aref = sources.optional(base / 'submit' / (bid + '.receipt.json'))
                for entity in [intent, response, receipt]:
                    if entity is not None and entity.get('request_sha256') != row['request_sha256']:
                        raise ValueError('WRITE_REQUEST_BINDING')
                if response is not None:
                    sources.checked(base / 'submit' / (bid + '.raw.json'), response['response_sha256'])
                if ids and (receipt is None or receipt.get('query_ids') != ids or receipt.get('package_sha256') != doc['package_sha256']):
                    raise ValueError('ACCEPTED_ID_RECEIPT')
                if ids and any(doc.get('query_ids', {}).get(qid, {}).get('batch_id') != bid for qid in ids):
                    raise ValueError('LEDGER_QUERY_ID_OWNERSHIP')
                state = row['state']
                observed = bool(response is not None or receipt is not None)
                possible = observed or (intent is not None and state != 'NOT_SENT_RESOURCE_EXPIRED')
                if state == 'NOT_SENT_RESOURCE_EXPIRED' and observed:
                    raise ValueError('NOT_SENT_WITH_RESPONSE')
                b = {'source': ref, 'batch_id': bid, 'package_sha256': doc['package_sha256'],
                     'target': row['target'], 'original_state': state, 'freeze_source': fref,
                     'intent_source': iref, 'response_source': rref, 'acceptance_source': aref,
                     'reserved_circuits': count, 'reserved_shots': total, 'accepted_query_ids': ids,
                     'write_requests_observed_lower_bound': int(observed),
                     'write_requests_possible_upper_bound': int(possible),
                     'sticky_state_preserved': state in STICKY,
                     'submission_unknown_reserved_shots': total if state in {'UNKNOWN_SUBMIT_OUTCOME', 'SUBMIT_INTENT_DURABLE'} or (possible and not ids) else 0,
                     'validated_terminal_query_ids': []}
                for ordinal, qid in enumerate(ids):
                    ownership = {'batch_id': bid, 'ledger': ref['path'], 'package_sha256': doc['package_sha256'], 'target': row['target']}
                    if qid in accepted:
                        sources.issue('QUERY_ID_REUSED_ACROSS_RECEIPTS', ref['path'], query_id=qid, first=accepted[qid], second=ownership)
                    else:
                        accepted[qid] = ownership
                    result = result_ref = None
                    provenance = 'SAVED_SDK_TERMINAL_RESULT'
                    if qid in row.get('result_sha256', {}):
                        result, result_ref = sources.checked(base / 'results' / (qid + '.json'), row['result_sha256'][qid])
                    if result is None:
                        for inspection, inspection_ref, correction, correction_ref, rawref in derived:
                            if (correction.get('batch_id') == bid and correction.get('request_sha256') == row['request_sha256'] and
                                correction.get('prepared_sha256') == fref['sha256'] and qid in correction.get('results', {})):
                                result, result_ref = correction['results'][qid], correction_ref
                                provenance = 'READ_ONLY_REPARSE_OF_ORIGINAL_PROVIDER_RESPONSE'
                                b.setdefault('derived_inspection_sources', []).append(inspection_ref)
                                b['derived_parent_ledger_sha256'] = inspection.get('parent_ledger_sha256')
                                b['derived_parent_matches_current_ledger'] = inspection.get('parent_ledger_sha256') == ref['sha256']
                                break
                    if result is None:
                        continue
                    item = validate_counts(result, qid, total // count, row['circuit_ids'][ordinal])
                    item.update(source=result_ref, provenance=provenance, target=row['target'])
                    if qid in terminal and any(item[k] != terminal[qid][k] for k in ['counts_sha256', 'shots', 'target', 'circuit_id', 'measurement_order']):
                        raise ValueError('CONFLICTING_TERMINAL_QUERY_ID')
                    terminal.setdefault(qid, item)
                    b['validated_terminal_query_ids'].append(qid)
                b['validated_terminal_shots'] = sum(terminal[q]['shots'] for q in b['validated_terminal_query_ids'])
                b['accepted_unresolved_shots'] = max(0, len(ids) * (total // count) - b['validated_terminal_shots'])
                b['all_accepted_results_validated'] = bool(ids) and len(b['validated_terminal_query_ids']) == count
                if state == 'COMPLETED' and not b['all_accepted_results_validated']:
                    sources.issue('COMPLETED_BATCH_TERMINAL_EVIDENCE_INCOMPLETE', ref['path'], batch_id=bid)
                batches.append(b)
            except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
                sources.issue('CLOUD_BATCH_EVIDENCE_INVALID', ref['path'], batch_id=bid, reason=str(exc))
                # Preserve the reservation even when terminal evidence is malformed.
                if b is None:
                    b = {'source': ref, 'batch_id': bid, 'original_state': row.get('state'),
                         'target': row.get('target'), 'claimed_query_ids': row.get('query_ids'),
                         'reserved_shots': row.get('shots') if number(row.get('shots')) else None,
                         'write_observation_bound_status': 'EVIDENCE_INCOMPLETE'}
                b['validation_status'] = 'INVALID'
                b['unresolved_reserved_shots'] = row.get('shots') if number(row.get('shots')) else None
                batches.append(b)

    def cloud_totals(bs, accepted_rows, terminal_rows):
        return {'reserved_shots_all_prepared_batches': sum(b.get('reserved_shots') or 0 for b in bs),
                'observed_write_requests_lower_bound': sum(b.get('write_requests_observed_lower_bound', 0) for b in bs),
                'possible_write_requests_upper_bound': None if any(b.get('write_observation_bound_status') == 'EVIDENCE_INCOMPLETE' for b in bs)
                    else sum(b.get('write_requests_possible_upper_bound', 0) for b in bs),
                'accepted_unique_query_id_count': len(accepted_rows),
                'validated_terminal_unique_query_id_count': len(terminal_rows),
                'validated_terminal_unique_shots': sum(r['shots'] for r in terminal_rows),
                'unknown_submission_retained_shots': sum(b.get('submission_unknown_reserved_shots', 0) for b in bs),
                'accepted_unresolved_shots': sum(b.get('accepted_unresolved_shots', 0) for b in bs),
                'invalid_evidence_retained_shots': sum(b.get('unresolved_reserved_shots') or 0 for b in bs)}

    return {'packages': packages, 'batches': batches,
            'accepted_unique_query_ids': accepted, 'validated_terminal_results': list(terminal.values()),
            'totals': cloud_totals(batches, accepted, list(terminal.values())),
            'by_target': {target: cloud_totals([b for b in batches if b.get('target') == target],
                                              [v for v in accepted.values() if v['target'] == target],
                                              [v for v in terminal.values() if v['target'] == target])
                          for target in sorted({b['target'] for b in batches if isinstance(b.get('target'), str)})},
            'policy': 'Unique Query IDs determine terminal totals. Prepared reservations, observed writes, accepted IDs and complete results are separate quantities. Original sticky states and unknown submission reservations remain attached to the original package.'}


def build_report(root, source_root=None):
    started = utc()
    sources = Sources(root, source_root)
    jobs, internal, diagnostics, cloud, inspections, recoveries = [], [], [], [], [], []
    campaign_identity = None
    for path in sources.candidates():
        try:
            value, ref = sources.read(path)
            if not isinstance(value, dict):
                continue
            relative = ref['path']
            if relative == 'campaign.json':
                campaign_identity = {'source': ref, **{k: value[k] for k in
                    ['campaign_id', 'campaignId', 'source_commit', 'sourceCommit', 'data_epoch', 'dataEpoch',
                     'created_at', 'execution_mode', 'executionMode', 'protocol_registry_sha256'] if k in value}}
            elif relative.startswith('jobs/') and path.name == 'state.json':
                group, component = classify_job(value)
                script, mode, f = command_identity(value)
                cpu = value.get('cpu_seconds')
                if cpu is not None and not number(cpu):
                    raise ValueError('SUPERVISOR_CPU')
                jobs.append({'source': ref, 'job_id': value.get('job_id', path.parent.name),
                             'execution_job_id': f.get('job-id', value.get('job_id', path.parent.name)),
                             'group': group, 'component': component, 'script': script, 'mode': mode,
                             'script_sha256': value.get('script_sha256'),
                             'implementation_commit': value.get('implementation_commit'),
                             'job_manifest_sha256': value.get('job_manifest_sha256'),
                             'state': value.get('state', 'UNKNOWN'), 'exit_code': value.get('exit_code'),
                             'cpu_seconds_including_imports': cpu, 'cpu_seconds_cap': value.get('cpu_seconds_cap'),
                             'peak_observed_rss_bytes': value.get('peak_observed_rss_bytes'),
                             'memory_limit_mib': value.get('memory_mib'),
                             'cpu_affinity': value.get('cpu_affinity'), 'started_at': value.get('started_at'),
                             'finished_at': value.get('finished_at'),
                             '_expected_artifacts': expected_artifacts(value, sources)})
            elif path.name == 'resource_ledger.json':
                group, component = classify_path(relative)
                used, caps = numeric_map(value['used']), numeric_map(value['caps'])
                active = value.get('active', {})
                exposure = add_maps(numeric_map(v['worst']) for v in active.values())
                internal.append({'source': ref, 'group': group, 'component': component,
                                 'kind': 'ATOMIC_RESOURCE_LEDGER', 'cpu_seconds': used.get('cpu_seconds'),
                                 'cpu_accounting': value.get('cpu_accounting'), 'counters_used': used,
                                 'caps': caps, 'active_units': sorted(active), 'active_worst_reservation': exposure,
                                 'phase_reservations': value.get('phase_reservations'),
                                 'supervisor_job_ids': [], 'counter_source': 'used fields only; phase_used and parent summaries excluded'})
            elif path.name == 'diagnostic_manifest.json' and 'cpu_seconds_charged' in value:
                diagnostics.append({'source': ref, 'group': 'E07', 'component': 'PREPRODUCTION_DIAGNOSTIC',
                                    'cpu_seconds_charged': value['cpu_seconds_charged'],
                                    'measured_initial_cpu_seconds': value.get('measured_initial_cpu_seconds'),
                                    'measured_v2_cpu_seconds': value.get('measured_v2_cpu_seconds'),
                                    'sdk_calls': value.get('sdk_calls'), 'contract_test_sdk_calls': value.get('contract_test_sdk_calls'),
                                    'scope': 'Conservative diagnostic charge; measured components and contract-test calls retained separately'})
            elif path.name == 'ledger.json' and value.get('schema_version') == 'qf.cloud-sdk-ledger.v1':
                cloud.append((path, value, ref))
            elif path.name == 'inspection.json':
                inspections.append((path, value, ref))
            elif value.get('schema_version') == 'qf.preproduction-numeric-export-recovery.v2':
                recoveries.append((value, ref))
            elif 'cpu_seconds' in value and (path.name == 'graph_manifest.json' or relative.startswith(('stock_v1/heads/', 'stock_v1/predictions/'))):
                if not number(value['cpu_seconds']):
                    raise ValueError('INTERNAL_PRODUCER_CPU')
                group, component = classify_path(relative)
                internal.append({'source': ref, 'group': group, 'component': component,
                                 'kind': 'PRODUCER_CPU_MANIFEST', 'cpu_seconds': value['cpu_seconds'],
                                 'cpu_accounting': 'SUM_OF_GRAPH_WORKER_SELF_CPU' if path.name == 'graph_manifest.json' else 'PROCESS_SELF_MODULE_TIMER',
                                 'counters_used': {'cpu_seconds': value['cpu_seconds']}, 'caps': {},
                                 'active_units': [], 'active_worst_reservation': {}, 'supervisor_job_ids': [],
                                 'counter_source': 'top-level cpu_seconds; nested daily and training metrics excluded'})
        except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
            sources.issue('METADATA_INVALID', path.relative_to(sources.root), reason=str(exc))
    internal_by_path = {r['source']['path']: r for r in internal}
    for job in jobs:
        job['internal_sources'] = []
        for relative in sorted(job.pop('_expected_artifacts')):
            if relative in internal_by_path:
                item = internal_by_path[relative]
                item['supervisor_job_ids'].append(job['job_id'])
                job['internal_sources'].append(item['source'])
                if job['group'] != 'UNKNOWN':
                    item.update(group=job['group'], component=job['component'])
        if job['state'] == 'COMPLETED' and job['cpu_seconds_including_imports'] is None:
            sources.issue('COMPLETED_CPU_MISSING', job['source']['path'], job_id=job['job_id'])
        cpu, cap = job['cpu_seconds_including_imports'], job['cpu_seconds_cap']
        if number(cpu) and number(cap) and cpu > cap:
            sources.issue('SUPERVISOR_CPU_CAP_EXCEEDED', job['source']['path'], job_id=job['job_id'], actual=cpu, cap=cap)
        peak, mem = job['peak_observed_rss_bytes'], job['memory_limit_mib']
        if number(peak) and number(mem) and peak > mem * 1048576:
            sources.issue('SUPERVISOR_RSS_CAP_EXCEEDED', job['source']['path'], job_id=job['job_id'])
    # Recovery freeze supplies evidence for the failed validation's consumed call.
    # Already-complete v1 receipts are references, never fresh resource charges.
    corrections = []
    corrected = set()
    for recovery, ref in recoveries:
        for entry in recovery.get('original_units', []):
            if entry.get('state') != 'PROCESS_FAILED':
                continue
            try:
                _, lref = sources.checked(entry['resource_path'], entry['resource_sha256'])
                supervisor, sref = sources.checked(entry['supervisor_path'], entry['supervisor_sha256'])
                ledger = internal_by_path[lref['path']]
                additional = entry['sdk_calls'] - ledger['counters_used'].get('sdk_calls', 0)
                if supervisor['state'] != 'PROCESS_FAILED' or not number(additional) or additional > ledger['active_worst_reservation'].get('sdk_calls', 0):
                    raise ValueError('FAILED_CALL_CORRECTION_BINDING')
                if lref['path'] not in corrected:
                    corrections.append({'source': ref, 'ledger_source': lref, 'supervisor_source': sref,
                                        'group': 'E07', 'component': 'PREPRODUCTION_V1',
                                        'job_id': entry['job_id'], 'additional_consumed_sdk_calls': additional,
                                        'original_active_reservation_preserved': True})
                    corrected.add(lref['path'])
            except (ValueError, KeyError, OSError) as exc:
                sources.issue('FAILED_CALL_CORRECTION_INVALID', ref['path'], reason=str(exc))
    for row in internal:
        if len(row['supervisor_job_ids']) > 1:
            sources.issue('INTERNAL_LEDGER_LINKS_MULTIPLE_SUPERVISORS', row['source']['path'], jobs=row['supervisor_job_ids'])
        for key, amount in row['counters_used'].items():
            if key in row['caps'] and amount > row['caps'][key]:
                sources.issue('INTERNAL_CAP_EXCEEDED', row['source']['path'], counter=key, actual=amount, cap=row['caps'][key])

    def subtotal(selected_jobs, selected_internal):
        cpus = [j['cpu_seconds_including_imports'] for j in selected_jobs if number(j['cpu_seconds_including_imports'])]
        peaks = [j['peak_observed_rss_bytes'] for j in selected_jobs if number(j['peak_observed_rss_bytes'])]
        limits = [j['memory_limit_mib'] for j in selected_jobs if number(j['memory_limit_mib'])]
        return {'supervisor_job_count': len(selected_jobs), 'terminal_states': dict(sorted(Counter(j['state'] for j in selected_jobs).items())),
                'supervisor_cpu_seconds_including_imports_observed_sum': sum(cpus),
                'supervisor_cpu_missing_job_ids': [j['job_id'] for j in selected_jobs if j['cpu_seconds_including_imports'] is None],
                'maximum_job_peak_observed_rss_bytes': max(peaks, default=None),
                'maximum_per_job_memory_limit_mib': max(limits, default=None),
                'internal_record_count': len(selected_internal),
                'internal_counters_used_sum': add_maps(r['counters_used'] for r in selected_internal),
                'internal_active_worst_reservations_sum': add_maps(r['active_worst_reservation'] for r in selected_internal),
                'unlinked_internal_sources': [r['source'] for r in selected_internal if not r['supervisor_job_ids']]}

    grouped = {}
    for group in GROUPS:
        gj = [j for j in jobs if j['group'] == group]
        gi = [r for r in internal if r['group'] == group]
        grouped[group] = subtotal(gj, gi)
        components = sorted({r['component'] for r in gj + gi})
        grouped[group]['components'] = {c: subtotal([j for j in gj if j['component'] == c], [r for r in gi if r['component'] == c]) for c in components}
        grouped[group]['separate_diagnostic_charges'] = [r for r in diagnostics if r['group'] == group]
        grouped[group]['failed_call_supplements'] = [r for r in corrections if r['group'] == group]
    cloud_report = cloud_inventory(sources, cloud, inspections)
    production_components = {'PREPRODUCTION_V1', 'PREPRODUCTION_V2', 'PREPRODUCTION_MATERIALIZATION'}
    production_records = [r for r in internal if r['component'] in production_components]
    production_jobs = [j for j in jobs if j['component'] in production_components]
    production_sdk = sum(r['counters_used'].get('sdk_calls', 0) for r in production_records)
    failed_sdk = sum(r['additional_consumed_sdk_calls'] for r in corrections)
    preproduction = {'supervisor_cpu_seconds_including_imports_observed_sum':
                    sum(j['cpu_seconds_including_imports'] for j in production_jobs if number(j['cpu_seconds_including_imports'])),
                    'internal_cpu_seconds_recorded_sum': sum(r['cpu_seconds'] or 0 for r in production_records),
                    'recorded_production_sdk_calls': production_sdk,
                    'additional_failed_validation_sdk_calls_bound_to_recovery': failed_sdk,
                    'evidence_accounted_production_sdk_calls': production_sdk + failed_sdk,
                    'original_active_sdk_reservations_preserved': sum(r['active_worst_reservation'].get('sdk_calls', 0) for r in production_records),
                    'separate_diagnostic_cpu_charged': sum(d['cpu_seconds_charged'] for d in diagnostics),
                    'separate_diagnostic_sdk_calls': sum(d.get('sdk_calls') or 0 for d in diagnostics),
                    'separate_contract_test_sdk_calls': sum(d.get('contract_test_sdk_calls') or 0 for d in diagnostics),
                    'coverage': 'Observed records only. Compare the complete snapshot with recovery expected counts. Active reservations include the original failed unit and are not added again to evidence-accounted consumption.',
                    'cpu_combination': 'Supervisor and internal totals overlap. Diagnostic charges are separately declared; assess unmatched internal records before any exclusive combined charge.'}
    report = {'schema_version': SCHEMA, 'observation_started_at': started, 'observation_finished_at': utc(),
              'source_root': str(sources.root), 'recorded_original_source_root': str(sources.original) if sources.original else None,
              'campaign_identity': campaign_identity,
              'report_implementation_sha256': sha(Path(__file__).read_bytes()),
              'source_mode': 'READ_ONLY_METADATA_SNAPSHOT', 'experiment_execution': False, 'network_requests': 0,
              'accounting': {'supervisor_cpu': 'Process-tree CPU includes Python imports; remote_supervisor uses max(waited-child rusage delta, sampled tree CPU). Supervisor interpreter CPU itself is outside this value.',
                             'internal_cpu': 'Module timer / Budget CPU; graph manifest sums worker self CPU. This overlaps supervisor CPU.',
                             'combination_rule': 'CPU views remain separate. Parent summary resources, phase_used, reused v1 target references and nested producer records do not contribute a second charge.',
                             'memory': 'RSS is a sampled per-job tree peak, not a simultaneous campaign peak. memory_mib is the declared RLIMIT_AS/process reservation; peaks and limits are maxima, not sums.',
                             'sdk_counters': 'analytic_calls, analytic_evolutions, density_evolutions and sdk_calls retain original names; no unlabeled total combines them.',
                             'shots': 'Internal shots are local shot sampling or density experiments according to source identity. Provider terminal shots are independently counted by unique Query ID.',
                             'snapshot': 'Files are observed once within the recorded time interval. Running jobs and changing campaign inventory require a subsequent fresh report.',
                             'scope': 'Registered jobs and selected resource metadata; acquisition raw files and unregistered process CPU are outside this inventory.'},
              'groups': grouped, 'totals': subtotal(jobs, internal), 'supervisor_jobs': jobs,
              'internal_records': internal, 'diagnostic_charges': diagnostics,
              'preproduction_reconciliation': preproduction,
              'failed_validation_call_corrections': corrections,
              'preproduction_recovery_references': [{'source': ref, 'reused_target_count': len(v.get('reused', [])),
                                                   'new_target_job_count': len(v.get('jobs', [])),
                                                   'expected_production_sdk_calls': v.get('production_sdk_calls_expected'),
                                                   'cpu_cap': v.get('cumulative_cpu_cap')} for v, ref in recoveries],
              'cloud': cloud_report,
              'unknown_job_ids': [j['job_id'] for j in jobs if j['group'] == 'UNKNOWN'],
              'unknown_internal_sources': [r['source'] for r in internal if r['group'] == 'UNKNOWN'],
              'issues': sources.issues, 'source_files': sorted([ref for _, ref in sources.cache.values()], key=lambda r: r['path'])}
    report['status'] = 'REQUIRES_REVIEW' if report['issues'] or report['unknown_job_ids'] or report['unknown_internal_sources'] else 'INVENTORY_COMPLETE'
    if any(j['state'] == 'RUNNING' for j in jobs):
        report['status'] = 'PARTIAL_RUNNING_SNAPSHOT'
    return report


def write_report(output, report):
    """Fresh explicit destination only; existing reports and source bytes persist."""
    path = Path(output).absolute()
    for parent in [path, *path.parents]:
        if parent.is_symlink():
            raise ValueError('OUTPUT_SYMLINK')
    if path.name in {'state.json', 'resource_ledger.json', 'ledger.json', 'freeze.json', 'campaign.json'} or path.name.startswith('.env'):
        raise ValueError('DEDICATED_REPORT_OUTPUT_REQUIRED')
    raw = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {'path': str(path), 'sha256': sha(raw), 'bytes': len(raw), 'status': report['status']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True, help='Campaign root or a metadata mirror with the same relative layout')
    parser.add_argument('--source-root', help='Original absolute campaign prefix, required when rebasing recorded paths in a local mirror')
    parser.add_argument('--output', type=Path, required=True, help='Fresh JSON report path; existing files are preserved')
    args = parser.parse_args()
    print(json.dumps(write_report(args.output, build_report(args.root, args.source_root)), ensure_ascii=False))


if __name__ == '__main__':
    main()

"""Governed hardware recovery with target-specific, bounded billing authority.

Every SDK write has an immutable intent and receipt. A bounded thread pool keeps
independent five-circuit batches in flight; unknown outcomes stop their target.
Derived from hardware_recovery.py; PARENT_IMPLEMENTATION_SHA256 pins its bytes.
The original zero-cost implementation remains a separately frozen contract.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import contextlib
from datetime import timedelta
import fcntl
import importlib.metadata
import inspect
import json
import os
from pathlib import Path
import re
import threading
import time

import jsonschema
import cloud_sdk as cloud
from cloud_sdk import (ContractError, require, canonical, digest, utc, timestamp,
                       read_bytes, read_json, write_once, replace_json, TianYanPlatform)

CODE = Path(__file__).resolve()
SCHEMA = CODE.with_name('hardware_recovery_v2_schema.json')
TARGETS = cloud.HARDWARE
STICKY = {'UNKNOWN_SUBMIT_OUTCOME', 'RESULT_INVALID', 'SUBMIT_INTENT_DURABLE', 'PROVIDER_TERMINAL_FAILURE'}
NATIVE = {'X', 'Y', 'Z', 'H', 'X2P', 'X2M', 'Y2P', 'Y2M', 'S', 'S+',
          'T', 'T+', 'RX', 'RY', 'RZ', 'I', 'CZ', 'M'}
PARENT_IMPLEMENTATION_SHA256 = 'b716c5ff63a5714bf31f6f6a25215113de24fc793e5d8e5295e8f29c4d0f6078'
SDK_BASE_SHA = 'd9dd0cae3e793809363b5fd705ec590a63fd32ddd020f276e331b30c2a2c5447'
SDK_FEE_SOURCE = 'https://gitee.com/cq-lib/cqlib/blob/0d07e80a87fa65b461ec74a033f11f34150d5b1c/cqlib/quantum_platform/base.py'


def identity():
    require(importlib.metadata.version('cqlib') == '1.3.11', 'SDK_VERSION_CHANGED')
    from cqlib.circuits import Circuit
    base_sha = digest(read_bytes(inspect.getfile(TianYanPlatform.__mro__[1])))
    require(base_sha == SDK_BASE_SHA, 'SDK_FEE_SEMANTICS_CHANGED')
    paths = [CODE, SCHEMA, CODE.with_name('hardware_watch_v2.py'), Path(cloud.__file__), CODE.with_name('quantum_preproduction.py')]
    return {'sdk_version': '1.3.11', 'sdk_source_sha256': digest(read_bytes(inspect.getfile(TianYanPlatform))),
            'sdk_base_sha256': base_sha,
            'sdk_circuit_sha256': digest(read_bytes(inspect.getfile(Circuit))),
            'implementation_hashes': {p.name: digest(read_bytes(p)) for p in paths}}


def credential_name(target):
    require(target in TARGETS, 'HARDWARE_TARGET')
    return 'TIANYAN287_CONNECTION_KEY' if target == 'tianyan-287' else 'TIANYAN176_CONNECTION_KEY'


def process_identity(pid):
    """Read only a registered PID; Linux stat field 22 is the start tick count."""
    require(type(pid) is int and pid > 0, 'SUCCESSION_PROCESS_ID')
    try:
        tail = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    except FileNotFoundError:
        return None
    return {'state': tail[0], 'start_ticks': int(tail[19])}


def contained(parent, name):
    parent = Path(parent).resolve()
    path = parent / name
    require(not Path(name).is_absolute() and path.resolve().is_relative_to(parent)
            and not path.is_symlink(), 'ARTIFACT_PATH_ESCAPE')
    return path


def age_ok(value, seconds):
    return 0 <= (utc() - timestamp(value)).total_seconds() <= seconds


def write_matching(path, value):
    if path.exists():
        require(read_json(path) == value, 'IMMUTABLE_ARTIFACT_CHANGED')
    else:
        write_once(path, value)


def calibrated_config(payload, target):
    from quantum_preproduction import machine_config
    config = machine_config(payload)
    require(config.get('computerId') == target, 'CONFIG_TARGET_BINDING')
    overview = config.get('overview')
    require(isinstance(overview, dict) and isinstance(overview.get('coupler_map'), dict), 'LIVE_TOPOLOGY_REQUIRED')
    require(config.get('qubit') and config.get('readout') and config.get('twoQubitGate'), 'CALIBRATION_FIELDS_REQUIRED')
    return config


def regularity(qcis, config):
    """Validate native syntax and every physical edge against the live config."""
    order = cloud.measurement_order(qcis, 6)
    require(len(order) == 6, 'SIX_MEASUREMENT_COLUMNS')
    disabled_q = {q.strip().upper() for q in config.get('disabledQubits', '').split(',')}
    disabled_g = {q.strip().upper() for q in config.get('disabledCouplers', '').split(',')}
    edges, active = set(), set()
    for label, pair in config['overview']['coupler_map'].items():
        require(isinstance(pair, list) and len(pair) == 2 and all(re.fullmatch(r'Q\d+', q) for q in pair), 'COUPLER_SCHEMA')
        if label.upper() in disabled_g or set(pair) & disabled_q:
            continue
        edge = tuple(sorted(int(q[1:]) for q in pair))
        edges.add(edge)
        active.update(edge)
    for line in qcis.splitlines():
        parts = line.split()
        if not parts:
            continue
        require(parts[0] in NATIVE, 'NATIVE_GATE_REQUIRED')
        qs = [int(p[1:]) for p in parts[1:] if re.fullmatch(r'Q\d+', p)]
        require(set(qs) <= active and not {f'Q{q}' for q in qs} & disabled_q, 'LIVE_QUBIT_DISABLED')
        require(len(qs) != 2 or tuple(sorted(qs)) in edges, 'LIVE_EDGE_DISABLED')
    require(set(order) <= active, 'LIVE_MEASUREMENT_QUBITS')
    return order


def remap_for_live(qcis, config, cache=None):
    """Embed at most six physical vertices and rename labels under a bijection."""
    old_order = cloud.measurement_order(qcis, 6)
    require(len(old_order) == len(set(old_order)) == 6, 'REMAP_SIX_MEASUREMENTS')
    try:
        regularity(qcis, config)
        return qcis, {str(q): q for q in old_order}
    except ContractError as error:
        require(error.code in {'LIVE_QUBIT_DISABLED', 'LIVE_EDGE_DISABLED', 'LIVE_MEASUREMENT_QUBITS'}, error.code)
    required_edges = set()
    used = set()
    for line in qcis.splitlines():
        qubits = [int(q) for q in re.findall(r'\bQ(\d+)\b', line)]
        used.update(qubits)
        if len(qubits) == 2:
            required_edges.add(tuple(sorted(qubits)))
    require(used == set(old_order), 'REMAP_ALL_USED_QUBITS_MEASURED')
    disabled_q = {q.strip().upper() for q in config.get('disabledQubits', '').split(',')}
    disabled_g = {q.strip().upper() for q in config.get('disabledCouplers', '').split(',')}
    adjacency = {}
    for label, pair in config['overview']['coupler_map'].items():
        if label.upper() in disabled_g or set(pair) & disabled_q:
            continue
        a, b = (int(q[1:]) for q in pair)
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    pattern = {q: set() for q in old_order}
    for a, b in required_edges:
        pattern[a].add(b)
        pattern[b].add(a)
    key = (tuple(old_order), tuple(sorted(required_edges)))
    cache = cache if cache is not None else {}
    if key in cache:
        mapping = cache[key]
    else:
        mapping, visited = {}, 0
        def solve():
            nonlocal visited
            visited += 1
            require(visited <= 250000, 'LIVE_EMBEDDING_SEARCH_BUDGET')
            if len(mapping) == 6:
                return True
            old = min((q for q in old_order if q not in mapping),
                key=lambda q: (-len(pattern[q] & mapping.keys()), -len(pattern[q]), old_order.index(q)))
            neighbors = [mapping[q] for q in pattern[old] if q in mapping]
            candidates = set.intersection(*(adjacency[q] for q in neighbors)) if neighbors else set(adjacency)
            for new in sorted(candidates - set(mapping.values())):
                if len(adjacency[new]) < len(pattern[old]):
                    continue
                mapping[old] = new
                if solve():
                    return True
                del mapping[old]
            return False
        require(solve(), 'LIVE_SIX_VERTEX_EMBEDDING_UNAVAILABLE')
        cache[key] = dict(mapping)
    require(set(mapping) == set(old_order) and len(set(mapping.values())) == 6, 'PHYSICAL_RELABEL_BIJECTION')
    transformed = re.sub(r'\bQ(\d+)\b', lambda match: 'Q' + str(mapping[int(match[1])]), qcis)
    require(regularity(transformed, config) == [mapping[q] for q in old_order], 'RELABEL_MEASUREMENT_ORDER')
    inverse = {new: old for old, new in mapping.items()}
    restored = re.sub(r'\bQ(\d+)\b', lambda match: 'Q' + str(inverse[int(match[1])]), transformed)
    require(restored == qcis, 'EXACT_QUBIT_RELABEL_ROUND_TRIP')
    return transformed, {str(old): new for old, new in mapping.items()}


def serialize(batch):
    require(set(batch) == {'batch_id', 'target', 'shots', 'circuits'}, 'BATCH_FIELDS')
    require(batch['target'] in TARGETS and cloud.IDENTIFIER.fullmatch(batch['batch_id']), 'BATCH_ID_OR_TARGET')
    require(type(batch['shots']) is int and batch['shots'] == 1024, 'SHOTS_CONTRACT')
    require(len(batch['circuits']) == 5, 'FIVE_CIRCUIT_ATOMIC_BATCH')
    ids = [c['circuit_id'] for c in batch['circuits']]
    require(len(set(ids)) == 5 and all(cloud.IDENTIFIER.fullmatch(i) for i in ids), 'CIRCUIT_IDENTITIES')
    adapter = cloud.SerializationSdk(batch['target'])
    adapter.submit_experiment([c['qcis'] for c in batch['circuits']], name=batch['batch_id'],
                              machine_name=batch['target'], num_shots=1024, is_verify=True)
    payload = adapter.serialized
    require(payload and payload['computerCode'] == batch['target'] and payload['shots'] == 1024
            and payload['is_verify'] is True and len(payload['circuit']) == 5, 'SDK_SERIALIZATION_BINDING')
    for circuit, serialized in zip(batch['circuits'], payload['circuit']):
        require(cloud.measurement_order(serialized, 6) == circuit['measurement_order'], 'SDK_MEASUREMENT_ORDER')
        # Whitespace normalization is the only allowed SDK string transformation.
        require(serialized.split() == circuit['qcis'].split(), 'SDK_QCIS_CHANGED')
    require(len(canonical(payload)) <= 1024 * 1024, 'REQUEST_SIZE')
    return payload


class HardwareRecovery(cloud.CloudPackage):
    def __init__(self, campaign_path, package_path, *, transport=None, credential_loader=None, gate=None, active=None):
        self.campaign_path, self.package_path = Path(campaign_path).resolve(), Path(package_path).resolve()
        self.campaign_bytes, self.package_bytes = read_bytes(self.campaign_path), read_bytes(self.package_path)
        self.campaign, self.package = json.loads(self.campaign_bytes), json.loads(self.package_bytes)
        jsonschema.Draft202012Validator(read_json(SCHEMA)).validate(self.package)
        self.package_sha = digest(self.package_bytes)
        p = self.package
        require(os.geteuid() != 0, 'ORDINARY_USER_REQUIRED')
        require(p['campaign_id'] == self.campaign['campaign_id'] == cloud.CAMPAIGN_ID
                and p['campaign_sha256'] == digest(self.campaign_bytes)
                and p['source_commit'] == self.campaign['source_commit'], 'CAMPAIGN_BINDING')
        self.root = Path(p['ledger_root'])
        require(self.root.is_absolute() and self.root == Path(self.campaign['remote_root']) / p['package_id'] / 'ledger', 'LEDGER_ROOT_BINDING')
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(self.root.resolve() == self.root and self.root.stat().st_uid == os.geteuid(), 'LEDGER_ROOT_UNSAFE')
        self.transport = transport or cloud.DirectTLS()
        self.credential_loader = credential_loader or cloud.load_credential
        self.gate = gate or cloud.resource_gate
        self.token = self.credential = None
        self._active = active if active is not None else set()
        self.authorize('LOGIN')
        for target, budget in p['target_budgets'].items():
            require(budget['max_circuits'] % 5 == 0 and budget['max_shots'] == budget['max_circuits'] * 1024, 'TARGET_BUDGET_CONSERVATION')
        require(sum(b['max_shots'] for b in p['target_budgets'].values()) == p['max_total_shots'], 'TOTAL_SHOTS_CONSERVATION')
        paid = p['paid_authorization']
        require(paid['instruction_sha256'] == digest(paid['user_instruction'].encode('utf-8'))
                and timestamp(paid['authorized_at']) <= timestamp(p['issued_at'])
                and timestamp(paid['authorized_at']) < timestamp(p['paid_window_expires_at']) <= timestamp(p['expires_at']), 'PAID_AUTHORIZATION_BINDING')
        require(all(paid[key] == p['target_budgets']['tianyan-287'][key]
                    for key in ('max_circuits', 'max_shots', 'shots_per_circuit')), 'PAID_TARGET_BUDGET_BINDING')
        with self.lock():
            if not (self.root / 'ledger.json').exists():
                write_once(self.root / 'ledger.json', {'schema_version': 'qf.hardware-recovery-ledger.v2',
                    'campaign_id': p['campaign_id'], 'package_sha256': self.package_sha,
                    'read_requests_reserved': 0, 'batches': {}, 'query_ids': {}})
            self.load_ledger()

    def authorize(self, action):
        p = self.package
        require(digest(read_bytes(self.package_path)) == self.package_sha
                and digest(read_bytes(self.campaign_path)) == p['campaign_sha256'], 'FROZEN_AUTHORIZATION_CHANGED')
        require(p['authorized'] is True and action in p['allowed_actions']
                and timestamp(p['issued_at']) <= utc() <= timestamp(p['expires_at']), 'AUTHORIZATION_EXPIRED_OR_ACTION')
        require(p['implementation'] == identity(), 'IMPLEMENTATION_OR_SDK_CHANGED')
        self.verify_succession()

    def verify_succession(self):
        """Recheck the frozen predecessor and only its registered process identities."""
        s = self.package['succession']
        values = {}
        for kind in ('parent_package', 'parent_ledger', 'stop_receipt'):
            path = Path(s[kind + '_path'])
            require(path.is_absolute() and path.resolve() == path, 'SUCCESSION_PATH')
            raw = read_bytes(path)
            require(digest(raw) == s[kind + '_sha256'], 'SUCCESSION_SOURCE_CHANGED')
            values[kind] = json.loads(raw)
        parent, ledger, stopped = (values[k] for k in ('parent_package', 'parent_ledger', 'stop_receipt'))
        parent_root = Path(parent['ledger_root'])
        require(parent['schema_version'] == 'qf.hardware-recovery-authorization.v1'
                and parent['campaign_id'] == self.package['campaign_id']
                and parent['campaign_sha256'] == self.package['campaign_sha256']
                and parent['source_commit'] == self.package['source_commit']
                and parent['implementation']['implementation_hashes']['hardware_recovery.py'] == PARENT_IMPLEMENTATION_SHA256
                and parent['max_total_shots'] == self.package['max_total_shots']
                and all(parent['target_budgets'][t]['max_shots'] == self.package['target_budgets'][t]['max_shots']
                        for t in TARGETS)
                and parent['run_id'] != self.package['run_id']
                and parent['package_id'] != self.package['package_id']
                and parent_root == Path(self.campaign['remote_root']) / parent['package_id'] / 'ledger'
                and Path(s['parent_ledger_path']) == parent_root / 'ledger.json'
                and ledger['package_sha256'] == s['parent_package_sha256'], 'SUCCESSION_IDENTITY')
        require(ledger.get('query_ids') == {} and all(row.get('state') == 'PREPARED'
                and row.get('query_ids') == [] and not row.get('result_sha256')
                for row in ledger['batches'].values()), 'PREDECESSOR_HAS_SUBMISSIONS')
        require(not any((parent_root / 'submit').glob('*.intent.json'))
                and not any((parent_root / 'submit').glob('*.raw.json'))
                and not any((parent_root / 'submit').glob('*.response.json'))
                and not any((parent_root / 'submit').glob('*.receipt.json')), 'PREDECESSOR_HAS_SUBMIT_ARTIFACTS')
        require(stopped.get('schema_version') == 'qf.hardware-watch-stop-receipt.v1'
                and stopped.get('status') == 'STOPPED_VERIFIED'
                and stopped.get('campaign_id') == self.package['campaign_id']
                and stopped.get('parent_package_sha256') == s['parent_package_sha256']
                and stopped.get('parent_ledger_sha256') == s['parent_ledger_sha256']
                and isinstance(stopped.get('registered_job_id'), str) and stopped['registered_job_id']
                and timestamp(stopped['observed_at']) <= utc(), 'PREDECESSOR_STOP_RECEIPT')
        processes = stopped.get('processes')
        require(isinstance(processes, list) and len(processes) >= 2
                and len({p['pid'] for p in processes}) == len(processes), 'PREDECESSOR_PROCESS_SET')
        for process in processes:
            require(type(process.get('start_ticks')) is int and process['start_ticks'] > 0, 'SUCCESSION_PROCESS_START')
            current = process_identity(process['pid'])
            require(current is None or current['start_ticks'] != process['start_ticks']
                    or current['state'] in {'Z', 'X'}, 'PREDECESSOR_PROCESS_RUNNING')

    def authorize_target(self, action, target):
        self.authorize(action)
        require(target in self.package['target_budgets'], 'HARDWARE_TARGET')
        if target == 'tianyan-287' and action in {'PREPARE', 'SUBMIT'}:
            require(timestamp(self.package['paid_authorization']['authorized_at']) <= utc()
                    <= timestamp(self.package['paid_window_expires_at']), 'PAID_EXECUTION_WINDOW_EXPIRED')

    def session(self):
        return HardwareRecovery(self.campaign_path, self.package_path, transport=self.transport,
                                credential_loader=self.credential_loader, gate=self.gate, active=self._active)

    def hazards(self, ledger, target=None):
        return [bid for bid, row in ledger['batches'].items() if (target is None or row['target'] == target)
                and (row['state'] in STICKY or (row['state'] == 'PREPARED' and
                (self.root / 'submit' / (bid + '.intent.json')).exists())) and bid not in self._active]

    @contextlib.contextmanager
    def scheduler_lock(self):
        fds = []
        try:
            predecessor = Path(self.package['succession']['parent_ledger_path']).parent
            for path, code in ((predecessor / '.scheduler.lock', 'PREDECESSOR_SCHEDULER_RUNNING'),
                               (self.root / '.scheduler.lock', 'SCHEDULER_ALREADY_RUNNING')):
                fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                fds.append(fd)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ContractError(code) from None
            self.verify_succession()
            yield
        finally:
            for fd in reversed(fds):
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    def observe_target(self, target, config=True):
        self.authorize('DISCOVER')
        require(target in TARGETS, 'HARDWARE_TARGET')
        self.login(target)
        row = self.discover(target)
        observed = {'schema_version': 'qf.hardware-recovery-observation.v1', 'target': target,
                    'observed_at': utc().isoformat(), 'device': row, 'package_sha256': self.package_sha,
                    'credential_name': credential_name(target), 'state': 'RECOVERED' if type(row.get('status')) is int and row['status'] == 0 else 'WAITING_DEVICE'}
        if config and observed['state'] == 'RECOVERED':
            payload = self.read_request('READ_CONFIG', 'GET', TianYanPlatform.DOWNLOAD_CONFIG_PATH + '/' + target)
            normalized = calibrated_config(payload, target)
            observed.update(calibration=normalized, calibration_sha256=digest(canonical(normalized)),
                            calibration_observed_at=utc().isoformat())
        path = self.root / 'observations' / (target + '_' + str(time.time_ns()) + '.json')
        write_once(path, observed)
        return {'target': target, 'state': observed['state'], 'observation_path': str(path), 'observation_sha256': digest(canonical(observed))}

    def preproduction(self):
        p = self.package['preproduction']
        path = Path(p['manifest_path'])
        require(digest(read_bytes(path)) == p['manifest_sha256'], 'PREPRODUCTION_MANIFEST_CHANGED')
        manifest = read_json(path)
        require(manifest['schema_version'] == 'qf.standalone-hardware-preproduction.v1'
                and manifest['campaign_id'] == self.package['campaign_id'] and manifest['hardware_submissions'] == 0, 'PREPRODUCTION_IDENTITY')
        require(len(manifest['logical_circuits']) == 1000 and len(manifest['target_circuits']) == 2000, 'PREPRODUCTION_COUNTS')
        atomic = contained(path.parent, 'atomic_batches.json')
        require(digest(read_bytes(atomic)) == manifest['atomic_batches_sha256'], 'PREPRODUCTION_BATCHES_CHANGED')
        return path.parent, manifest, read_json(atomic)['batches']

    def prepare_target(self, target, observation_path):
        """Freeze all selected mappings against the current authenticated calibration."""
        self.authorize_target('PREPARE', target)
        path = Path(observation_path).resolve()
        require(path.is_relative_to(self.root / 'observations'), 'OBSERVATION_ROOT_BINDING')
        observation = read_json(path)
        require(observation['target'] == target and observation['package_sha256'] == self.package_sha
                and observation['state'] == 'RECOVERED' and age_ok(observation['calibration_observed_at'], self.package['calibration_max_age_seconds']), 'RECOVERY_OBSERVATION_REQUIRED')
        config = calibrated_config(observation['calibration'], target)
        require(digest(canonical(config)) == observation['calibration_sha256'], 'CALIBRATION_SHA')
        parent, manifest, atomic = self.preproduction()
        records = {r['job_id']: r for r in manifest['target_circuits']}
        logical = {r['logical_id']: r for r in manifest['logical_circuits']}
        require(len(records) == 2000 and len(logical) == 1000, 'PREPRODUCTION_UNIQUENESS')
        chosen = [b for b in atomic if b['target'] == target][:self.package['target_budgets'][target]['max_circuits'] // 5]
        require(len(chosen) * 5 == self.package['target_budgets'][target]['max_circuits'], 'TARGET_BATCH_COUNT')
        frozen_all = []
        mapping_cache = {}
        for source_batch in chosen:
            circuits, parents = [], []
            require(len(source_batch['job_ids']) == 5, 'PREPRODUCTION_ATOMIC_SIZE')
            for job in source_batch['job_ids']:
                item = records[job]
                require(item['target'] == target and item['sdk_total_variation'] <= 1e-8, 'PREPRODUCTION_EQUIVALENCE')
                qcis = read_bytes(contained(parent, item['path']))
                logical_row = logical[item['logical_id']]
                require(digest(qcis) == item['sha256'] and digest(read_bytes(contained(parent, logical_row['path']))) == logical_row['sha256'], 'PREPRODUCTION_CIRCUIT_CHANGED')
                text, relabel = remap_for_live(qcis.decode('utf-8'), config, mapping_cache)
                order = regularity(text, config)
                circuits.append({'circuit_id': job, 'qcis': text, 'measurement_order': order})
                parents.append({'circuit_id': job, 'qcis_sha256': digest(text.encode()), 'parent_qcis_sha256': item['sha256'], 'logical_sha256': logical_row['sha256'],
                    'preproduction_receipt_sha256': item['parent_receipt_sha256'], 'sdk_total_variation': item['sdk_total_variation'],
                    'physical_relabel': relabel, 'transformation': 'BIJECTIVE_QUBIT_LABEL_RENAME_WITH_EXACT_BYTE_ROUND_TRIP',
                    'logical_to_physical': {str(i): q for i, q in enumerate(order)}})
            batch = {'batch_id': source_batch['batch_id'], 'target': target, 'shots': 1024, 'circuits': circuits}
            request = serialize(batch)
            frozen_all.append({'schema_version': 'qf.hardware-recovery-batch.v1', 'package_sha256': self.package_sha,
                'batch': batch, 'request': request, 'request_sha256': digest(canonical(request)), 'parents': parents,
                'calibration_sha256': observation['calibration_sha256'], 'observation_path': str(path),
                'observation_sha256': digest(read_bytes(path)), 'calibration_observed_at': observation['calibration_observed_at'],
                'preproduction_manifest_sha256': self.package['preproduction']['manifest_sha256'],
                'run_id': self.package['run_id'] + '/' + source_batch['batch_id'], 'data_epoch': self.package['data_epoch'],
                'source_commit': self.package['source_commit'], 'workspace_commit': self.package['workspace_commit'],
                'execution_mode': 'GOVERNED_REAL_HARDWARE', 'scientific_status': 'LOCAL_VERIFIED',
                'archive_status': 'ACTIVE', 'release_status': 'NOT_RELEASED'})
        require(len({c['circuit_id'] for f in frozen_all for c in f['batch']['circuits']}) == len(frozen_all) * 5, 'TARGET_CIRCUIT_PARTITION')
        with self.lock():
            ledger = self.load_ledger()
            existing = [r for r in ledger['batches'].values() if r['target'] == target]
            require(not existing and not self.hazards(ledger, target), 'TARGET_ALREADY_FROZEN')
            for frozen in frozen_all:
                bid = frozen['batch']['batch_id']
                bp = self.root / 'batches' / (bid + '.json')
                if bp.exists():
                    require(read_json(bp) == frozen, 'PARTIAL_PREPARATION_FREEZE_CHANGED')
                else:
                    write_once(bp, frozen)
                ledger['batches'][bid] = {'state': 'PREPARED', 'target': target, 'circuit_count': 5, 'shots': 5120,
                    'circuit_ids': [c['circuit_id'] for c in frozen['batch']['circuits']], 'query_ids': [],
                    'freeze_sha256': digest(canonical(frozen)), 'request_sha256': frozen['request_sha256']}
            self.save_ledger(ledger)
        return {'state': 'PREPARED', 'target': target, 'circuits': len(frozen_all) * 5, 'batches': len(frozen_all)}

    def batch(self, bid):
        require(isinstance(bid, str) and cloud.IDENTIFIER.fullmatch(bid), 'BATCH_ID_INVALID')
        frozen = read_json(self.root / 'batches' / (bid + '.json'))
        ledger = self.load_ledger()
        require(digest(canonical(frozen)) == ledger['batches'][bid]['freeze_sha256']
                and frozen['package_sha256'] == self.package_sha, 'BATCH_FREEZE_CHANGED')
        require(frozen['request'] == serialize(frozen['batch']), 'SERIALIZED_REQUEST_CHANGED')
        require(digest(read_bytes(frozen['observation_path'])) == frozen['observation_sha256'], 'OBSERVATION_CHANGED')
        return frozen

    def fee_evidence(self, target, device):
        """Evidence is supplied by the authenticated UI observer and rechecked live."""
        if self.package['billing_policies'][target] == 'USER_AUTHORIZED_METERED_EXECUTION':
            return self.paid_evidence(target, device)
        path = self.root / 'fee_evidence' / (target + '.json')
        require(path.exists(), 'WAITING_ZERO_COST_EVIDENCE')
        evidence = read_json(path)
        required = {'schema_version', 'target', 'campaign_id', 'package_sha256', 'credential_name', 'status',
                    'observed_at', 'valid_until', 'fee_per_shot', 'fee_per_circuit', 'reserved_free_shots',
                    'provider_is_toll_observed', 'basis', 'sources'}
        require(required <= set(evidence), 'ZERO_COST_EVIDENCE_FIELDS')
        require(evidence['schema_version'] == 'qf.hardware-zero-cost-evidence.v1'
                and evidence['target'] == target and evidence['campaign_id'] == self.package['campaign_id']
                and evidence['package_sha256'] == self.package_sha and evidence['credential_name'] == credential_name(target)
                and evidence['status'] == 'VERIFIED_ZERO_COST', 'ZERO_COST_IDENTITY')
        require(timestamp(evidence['observed_at']) <= utc() <= timestamp(evidence['valid_until'])
                and (timestamp(evidence['valid_until']) - timestamp(evidence['observed_at'])).total_seconds() <= self.package['fee_max_age_seconds'], 'ZERO_COST_EXPIRED')
        require(type(evidence['fee_per_shot']) in (int, float) and evidence['fee_per_shot'] == 0
                and type(evidence['fee_per_circuit']) in (int, float) and evidence['fee_per_circuit'] == 0
                and type(evidence['reserved_free_shots']) is int and evidence['reserved_free_shots'] >= self.package['target_budgets'][target]['max_shots'], 'ZERO_COST_OR_SHOTS_RESERVATION')
        require(type(evidence['provider_is_toll_observed']) is int and device.get('isToll') == evidence['provider_is_toll_observed'], 'PROVIDER_FEE_FLAG_CHANGED')
        require(evidence['basis'] in {'SDK_FREE_DEVICE', 'PROMOTIONAL_UNMETERED', 'ACCOUNT_FREE_QUOTA'} and isinstance(evidence['sources'], list) and evidence['sources'], 'ZERO_COST_SOURCE_REQUIRED')
        roles = set()
        for source in evidence['sources']:
            sp = contained(path.parent, source['path'])
            require(digest(read_bytes(sp)) == source['sha256'], 'ZERO_COST_SOURCE_CHANGED')
            roles.add(source['role'])
        if evidence['basis'] == 'SDK_FREE_DEVICE':
            require({'SDK_FEE_SEMANTICS', 'AUTHENTICATED_SDK_DEVICE'} <= roles and type(device.get('isToll')) is int
                    and device['isToll'] == 1 and evidence.get('sdk_base_sha256') == SDK_BASE_SHA
                    and evidence.get('reservation_kind') == 'LOCAL_CAMPAIGN_SHOT_CAP', 'SDK_FREE_SEMANTICS_BINDING')
        else:
            require({'AUTHENTICATED_UI_PRICE', 'AUTHENTICATED_SDK_DEVICE'} <= roles, 'ZERO_COST_SOURCE_ROLES')
        if evidence['basis'] == 'ACCOUNT_FREE_QUOTA':
            require(isinstance(evidence.get('quota_field'), str) and type(device.get(evidence['quota_field'])) is int
                    and device[evidence['quota_field']] >= evidence['reserved_free_shots'], 'LIVE_FREE_QUOTA_REQUIRED')
        return evidence, digest(canonical(evidence))

    def paid_evidence(self, target, device):
        self.authorize_target('SUBMIT', target)
        require(target == 'tianyan-287' and credential_name(target) == 'TIANYAN287_CONNECTION_KEY', 'PAID_TARGET_CREDENTIAL')
        path = self.root / 'fee_evidence' / (target + '.json')
        require(path.exists(), 'WAITING_PAID_AUTHORIZATION_EVIDENCE')
        evidence = read_json(path)
        paid = self.package['paid_authorization']
        require(evidence.get('schema_version') == 'qf.hardware-paid-execution-evidence.v1'
                and evidence.get('target') == target and evidence.get('campaign_id') == self.package['campaign_id']
                and evidence.get('package_sha256') == self.package_sha
                and evidence.get('credential_name') == credential_name(target)
                and evidence.get('status') == 'AUTHORIZED_METERED_EXECUTION'
                and evidence.get('billing_policy') == self.package['billing_policies'][target]
                and evidence.get('authorization_sha256') == digest(canonical(paid)), 'PAID_EVIDENCE_IDENTITY')
        require(timestamp(evidence['observed_at']) <= utc() <= timestamp(evidence['valid_until'])
                <= timestamp(self.package['paid_window_expires_at'])
                and (timestamp(evidence['valid_until']) - timestamp(evidence['observed_at'])).total_seconds()
                <= self.package['fee_max_age_seconds'], 'PAID_EVIDENCE_EXPIRED')
        require(type(device.get('isToll')) is int and device['isToll'] in {1, 2}
                and type(evidence.get('provider_is_toll_observed')) is int
                and evidence['provider_is_toll_observed'] == device['isToll']
                and evidence.get('provider_billing_status') == {1: 'free', 2: 'paid'}[device['isToll']], 'PROVIDER_FEE_FLAG_CHANGED')
        budget = self.package['target_budgets'][target]
        require(type(evidence.get('reserved_campaign_shots')) is int
                and evidence['reserved_campaign_shots'] == budget['max_shots']
                and evidence.get('max_circuits') == budget['max_circuits']
                and evidence.get('shots_per_circuit') == budget['shots_per_circuit']
                and 'monetary_amount_limit' in evidence and evidence['monetary_amount_limit'] is None
                and evidence.get('monetary_amount_status') == 'AMOUNT_UNKNOWN'
                and not {'reserved_free_shots', 'fee_per_shot', 'fee_per_circuit', 'zero_cost_evidence_sha256'}.intersection(evidence), 'PAID_WORKLOAD_RESERVATION')
        sources = evidence.get('sources')
        require(isinstance(sources, list) and len(sources) == 2
                and {s['role'] for s in sources} == {'USER_AUTHORIZATION', 'AUTHENTICATED_SDK_DEVICE'}, 'PAID_SOURCE_ROLES')
        for source in sources:
            source_path = contained(path.parent, source['path'])
            raw = read_bytes(source_path)
            require(digest(raw) == source['sha256'], 'PAID_SOURCE_CHANGED')
            content = json.loads(raw)
            if source['role'] == 'USER_AUTHORIZATION':
                require(content == paid and source['sha256'] == evidence['authorization_sha256'], 'PAID_AUTHORIZATION_SOURCE')
            else:
                op = Path(content['observation_path']).resolve()
                require(op.is_relative_to(self.root / 'observations')
                        and digest(read_bytes(op)) == content['observation_sha256'], 'PAID_DEVICE_SOURCE')
                observed = read_json(op)
                require(observed['package_sha256'] == self.package_sha and observed['target'] == target
                        and observed['credential_name'] == credential_name(target)
                        and observed['observed_at'] == evidence['observed_at']
                        and observed['device']['isToll'] == evidence['provider_is_toll_observed']
                        and observed['state'] == 'RECOVERED', 'PAID_DEVICE_SOURCE_BINDING')
        return evidence, digest(canonical(evidence))

    def refresh_paid_evidence(self, observation_path):
        """Persist workload authority and the actual SDK flag without a free-price claim."""
        path = Path(observation_path).resolve()
        require(path.is_relative_to(self.root / 'observations'), 'PAID_OBSERVATION_ROOT')
        observed = read_json(path)
        target = observed['target']
        self.authorize_target('SUBMIT', target)
        require(target == 'tianyan-287' and observed['package_sha256'] == self.package_sha
                and observed['credential_name'] == credential_name(target) and observed['state'] == 'RECOVERED'
                and age_ok(observed['observed_at'], self.package['fee_max_age_seconds'])
                and type(observed['device'].get('isToll')) is int and observed['device']['isToll'] in {1, 2}, 'PAID_OBSERVATION_BINDING')
        root = self.root / 'fee_evidence'
        stamp = str(time.time_ns())
        paid = self.package['paid_authorization']
        write_matching(root / 'paid_authorization.json', paid)
        source = {'observation_path': str(path), 'observation_sha256': digest(read_bytes(path))}
        device_path = root / (target + '_' + stamp + '.device.json')
        write_once(device_path, source)
        budget = self.package['target_budgets'][target]
        valid_until = min(timestamp(observed['observed_at']) + timedelta(seconds=self.package['fee_max_age_seconds']),
                          timestamp(self.package['paid_window_expires_at']), timestamp(self.package['expires_at']))
        flag = observed['device']['isToll']
        evidence = {'schema_version': 'qf.hardware-paid-execution-evidence.v1', 'target': target,
            'campaign_id': self.package['campaign_id'], 'package_sha256': self.package_sha,
            'credential_name': credential_name(target), 'status': 'AUTHORIZED_METERED_EXECUTION',
            'billing_policy': self.package['billing_policies'][target], 'authorization_sha256': digest(canonical(paid)),
            'observed_at': observed['observed_at'], 'valid_until': valid_until.isoformat(),
            'provider_is_toll_observed': flag, 'provider_billing_status': {1: 'free', 2: 'paid'}[flag],
            'reserved_campaign_shots': budget['max_shots'], 'max_circuits': budget['max_circuits'],
            'shots_per_circuit': budget['shots_per_circuit'], 'monetary_amount_limit': None,
            'monetary_amount_status': 'AMOUNT_UNKNOWN',
            'sources': [{'path': 'paid_authorization.json', 'sha256': digest(canonical(paid)), 'role': 'USER_AUTHORIZATION'},
                        {'path': device_path.name, 'sha256': digest(canonical(source)), 'role': 'AUTHENTICATED_SDK_DEVICE'}]}
        write_once(root / (target + '_' + stamp + '.evidence.json'), evidence)
        replace_json(root / (target + '.json'), evidence)
        self.paid_evidence(target, observed['device'])
        return {'state': 'PAID_AUTHORIZATION_EVIDENCE_REFRESHED', 'target': target,
                'billing_policy': evidence['billing_policy'], 'provider_is_toll_observed': flag,
                'valid_until': valid_until.isoformat()}

    def refresh_free_evidence(self, observation_path):
        """Translate the authenticated SDK free flag using the pinned SDK mapping."""
        self.authorize('DISCOVER')
        path = Path(observation_path).resolve()
        require(path.is_relative_to(self.root / 'observations'), 'FEE_OBSERVATION_ROOT')
        observed = read_json(path)
        target = observed['target']
        require(self.package['billing_policies'].get(target) == 'ZERO_COST_ONLY', 'TARGET_REQUIRES_PAID_POLICY_EVIDENCE')
        require(target in TARGETS and observed['package_sha256'] == self.package_sha
                and observed['credential_name'] == credential_name(target)
                and age_ok(observed['observed_at'], self.package['fee_max_age_seconds']), 'FEE_OBSERVATION_BINDING')
        device = observed['device']
        require(type(device.get('isToll')) is int and device['isToll'] == 1, 'WAITING_ZERO_COST_EVIDENCE')
        root = self.root / 'fee_evidence'
        stamp = str(time.time_ns())
        semantics = {'schema_version': 'qf.sdk-fee-semantics.v1', 'sdk_version': '1.3.11',
            'sdk_base_sha256': SDK_BASE_SHA, 'vendor_source': SDK_FEE_SOURCE, 'isToll': {'1': 'free', '2': 'paid'},
            'quota_interpretation': 'Free device flag; this endpoint exposes no reserved numeric account quota.'}
        write_matching(root / 'sdk_fee_semantics.json', semantics)
        device_source = {'schema_version': 'qf.authenticated-device-observation.v1', 'target': target,
            'observed_at': observed['observed_at'], 'credential_name': credential_name(target),
            'observation_path': str(path), 'observation_sha256': digest(read_bytes(path)), 'device': device}
        device_path = root / (target + '_' + stamp + '.device.json')
        write_once(device_path, device_source)
        valid_until = min(timestamp(observed['observed_at']) + timedelta(seconds=self.package['fee_max_age_seconds']), timestamp(self.package['expires_at']))
        evidence = {'schema_version': 'qf.hardware-zero-cost-evidence.v1', 'target': target,
            'campaign_id': self.package['campaign_id'], 'package_sha256': self.package_sha,
            'credential_name': credential_name(target), 'status': 'VERIFIED_ZERO_COST',
            'observed_at': observed['observed_at'], 'valid_until': valid_until.isoformat(),
            'fee_per_shot': 0, 'fee_per_circuit': 0, 'reserved_free_shots': self.package['target_budgets'][target]['max_shots'],
            'reservation_kind': 'LOCAL_CAMPAIGN_SHOT_CAP', 'provider_numeric_quota': None,
            'provider_is_toll_observed': 1, 'basis': 'SDK_FREE_DEVICE', 'sdk_base_sha256': SDK_BASE_SHA,
            'sources': [{'path': 'sdk_fee_semantics.json', 'sha256': digest(canonical(semantics)), 'role': 'SDK_FEE_SEMANTICS'},
                        {'path': device_path.name, 'sha256': digest(canonical(device_source)), 'role': 'AUTHENTICATED_SDK_DEVICE'}]}
        write_once(root / (target + '_' + stamp + '.evidence.json'), evidence)
        replace_json(root / (target + '.json'), evidence)
        return {'state': 'ZERO_COST_EVIDENCE_REFRESHED', 'target': target, 'basis': 'SDK_FREE_DEVICE', 'valid_until': valid_until.isoformat()}

    def submit(self, bid):
        self.authorize('SUBMIT')
        frozen = self.batch(bid)
        target = frozen['batch']['target']
        self.authorize_target('SUBMIT', target)
        with self.lock():
            ledger = self.load_ledger()
            require(ledger['batches'][bid]['state'] == 'PREPARED' and not self.hazards(ledger, target), 'TARGET_STICKY_OR_CONSUMED')
        self.login(target)
        current = self.read_request('READ_CONFIG', 'GET', TianYanPlatform.DOWNLOAD_CONFIG_PATH + '/' + target)
        config = calibrated_config(current, target)
        calibration_at = utc().isoformat()
        current_calibration_sha = digest(canonical(config))
        for circuit in frozen['batch']['circuits']:
            require(regularity(circuit['qcis'], config) == circuit['measurement_order'], 'CURRENT_PHYSICAL_MAP_INVALID')
        device = self.discover(target)
        device_at = utc().isoformat()
        require(type(device.get('status')) is int and device['status'] == 0, 'DEVICE_NOT_RUNNING')
        evidence, fee_sha = self.fee_evidence(target, device)
        snapshot = self.gate()
        with self.lock():
            self.authorize_target('SUBMIT', target)
            ledger = self.load_ledger()
            row = ledger['batches'][bid]
            require(row['state'] == 'PREPARED' and not self.hazards(ledger, target), 'TARGET_STICKY_OR_CONSUMED')
            # The whole target workload is reserved, including every unknown shot.
            reservation_key = ('reserved_campaign_shots' if target == 'tianyan-287' else 'reserved_free_shots')
            require(sum(r['shots'] for r in ledger['batches'].values() if r['target'] == target)
                    <= evidence[reservation_key], 'TARGET_AUTHORIZED_SHOTS_BUDGET')
            require(age_ok(calibration_at, 15) and age_ok(device_at, 15) and snapshot.get('passed') is True and age_ok(snapshot['observed_at'], 15)
                    and 0 <= snapshot['cpu_busy_percent'] < 85 and snapshot['memory_available_bytes'] >= 768 * 1024 ** 2, 'FRESH_RESOURCE_AND_DEVICE_GATE')
            require(digest(canonical(read_json(self.root / 'fee_evidence' / (target + '.json')))) == fee_sha
                    and utc() <= timestamp(evidence['valid_until']), 'FEE_EVIDENCE_CHANGED_OR_EXPIRED')
            pending = sum(r['state'] in {'QUERY_ID_PERSISTED', 'PENDING', 'SUBMIT_INTENT_DURABLE'} for r in ledger['batches'].values() if r['target'] == target)
            require(pending < self.package['target_budgets'][target]['max_pending_batches'], 'TARGET_PENDING_CAP')
            write_matching(self.root / 'submit' / (bid + '.calibration.json'), config)
            write_matching(self.root / 'submit' / (bid + '.fee.json'), evidence)
            write_once(self.root / 'submit' / (bid + '.intent.json'), {'batch_id': bid, 'target': target,
                'package_sha256': self.package_sha, 'request_sha256': frozen['request_sha256'],
                'claimed_at': utc().isoformat(), 'resource_snapshot': snapshot, 'device_observed_at': device_at,
                'calibration_observed_at': calibration_at,
                'device': device, 'calibration_sha256': current_calibration_sha,
                'billing_policy': self.package['billing_policies'][target],
                'cost_authorization_evidence_sha256': fee_sha,
                'monetary_amount_limit': None if target == 'tianyan-287' else 0,
                'resubmit_allowed': False, 'run_id': frozen['run_id'], 'data_epoch': frozen['data_epoch']})
            row['state'] = 'SUBMIT_INTENT_DURABLE'
            self.save_ledger(ledger)
            self._active.add(bid)
        try:
            # This boundary follows durable intent immediately; its expiry never replays.
            require(age_ok(calibration_at, 15) and age_ok(snapshot['observed_at'], 15) and age_ok(device_at, 15)
                    and utc() <= timestamp(evidence['valid_until']), 'NOT_SENT_GATE_EXPIRED')
            status, raw = self.transport('POST', TianYanPlatform.SUBMIT_EXP_PATH,
                {'basicToken': self.token, 'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'}, canonical(frozen['request']))
            self.safe_response(raw)
            write_once(self.root / 'submit' / (bid + '.raw.json'), raw)
            write_once(self.root / 'submit' / (bid + '.response.json'), {'http_status': status,
                'response_sha256': digest(raw), 'request_sha256': frozen['request_sha256']})
            payload = json.loads(raw)
            require(status == 200 and isinstance(payload, dict) and payload.get('code') == 0, 'SUBMIT_RESPONSE_UNCONFIRMED')
            return self.persist_ids(bid, cloud.query_ids(payload, 5))
        except Exception as error:
            with self.lock():
                ledger = self.load_ledger()
                if ledger['batches'][bid]['state'] != 'QUERY_ID_PERSISTED':
                    ledger['batches'][bid]['state'] = 'UNKNOWN_SUBMIT_OUTCOME'
                    ledger['batches'][bid]['failure_code'] = error.code if isinstance(error, ContractError) else type(error).__name__
                    self._active.discard(bid)
                    self.save_ledger(ledger)
            raise ContractError('UNKNOWN_SUBMIT_OUTCOME') from None
        finally:
            self._active.discard(bid)

    def query(self, bid):
        self.authorize('QUERY')
        frozen = self.batch(bid)
        row = self.load_ledger()['batches'][bid]
        require(row['state'] in {'QUERY_ID_PERSISTED', 'PENDING', 'COMPLETED', 'PROVIDER_TERMINAL_FAILURE'} and row['query_ids'], 'QUERY_REQUIRES_PERSISTED_IDS')
        ids = list(row['query_ids'])
        if row['state'] == 'PROVIDER_TERMINAL_FAILURE':
            failure = read_json(self.root / 'failures' / (bid + '.json'))
            require(failure['query_ids'] == ids and failure['package_sha256'] == self.package_sha
                    and digest(read_bytes(contained(self.root, failure['raw_path']))) == failure['raw_sha256'], 'TERMINAL_FAILURE_CHANGED')
            return {'state': 'PROVIDER_TERMINAL_FAILURE', 'batch_id': bid, 'query_ids': ids}
        intent = read_json(self.root / 'submit' / (bid + '.intent.json'))
        require(intent['request_sha256'] == frozen['request_sha256']
                and intent['package_sha256'] == self.package_sha
                and digest(canonical(read_json(self.root / 'submit' / (bid + '.calibration.json')))) == intent['calibration_sha256'], 'RESULT_CALIBRATION_BINDING')
        require(intent['billing_policy'] == self.package['billing_policies'][row['target']]
                and digest(read_bytes(self.root / 'submit' / (bid + '.fee.json')))
                == intent['cost_authorization_evidence_sha256'], 'RESULT_BILLING_BINDING')
        if row['state'] == 'COMPLETED':
            require(set(row.get('result_sha256', {})) == set(ids) and all(digest(read_bytes(self.root / 'results' / (qid + '.json'))) == row['result_sha256'][qid] for qid in ids), 'COMPLETED_RESULT_CHANGED')
            return {'state': 'COMPLETED', 'batch_id': bid, 'query_ids': ids}
        self.login(row['target'])
        before_sequence = self.load_ledger()['read_requests_reserved']
        try:
            payload = self.read_request('QUERY', 'POST', TianYanPlatform.QUERY_EXP_PATH, {'query_ids': ids})
        except ContractError:
            failure = self.classify_query_failure(bid, ids, before_sequence)
            if failure is not None:
                return failure
            raise
        try:
            results = cloud.validate_results(payload, ids, frozen['batch']['circuits'], 1024)
            with self.lock():
                ledger = self.load_ledger()
                for qid, result in results.items():
                    result.update(target=row['target'], request_sha256=frozen['request_sha256'], package_sha256=self.package_sha,
                        run_id=frozen['run_id'], data_epoch=frozen['data_epoch'], calibration_sha256=intent['calibration_sha256'],
                        billing_policy=intent['billing_policy'], cost_authorization_evidence_sha256=intent['cost_authorization_evidence_sha256'],
                        source_commit=frozen['source_commit'], workspace_commit=frozen['workspace_commit'],
                        parent_freeze_sha256=row['freeze_sha256'], execution_mode='GOVERNED_REAL_HARDWARE',
                        scientific_status='REAL_TIANYAN176_RESULT' if row['target'] == 'tianyan176' else 'REAL_TIANYAN287_RESULT',
                        archive_status='ACTIVE', release_status='NOT_RELEASED')
                    path = self.root / 'results' / (qid + '.json')
                    if path.exists():
                        require(read_json(path) == result, 'RESULT_CHANGED')
                    else:
                        write_once(path, result)
                    ledger['batches'][bid].setdefault('result_sha256', {})[qid] = digest(canonical(result))
                saved = ledger['batches'][bid].get('result_sha256', {})
                complete = set(saved) == set(ids) and all(digest(read_bytes(self.root / 'results' / (qid + '.json'))) == saved[qid] for qid in ids)
                ledger['batches'][bid]['state'] = 'COMPLETED' if complete else 'PENDING'
                self.save_ledger(ledger)
            return {'state': 'COMPLETED' if complete else 'PENDING', 'batch_id': bid, 'query_ids': ids}
        except Exception:
            with self.lock():
                ledger = self.load_ledger()
                ledger['batches'][bid]['state'] = 'RESULT_INVALID'
                self.save_ledger(ledger)
            raise ContractError('RESULT_INVALID') from None

    def classify_query_failure(self, bid, ids, before_sequence):
        """Bind explicit provider failure to this exact Query request and raw receipt."""
        expected_request_sha = digest(canonical({'query_ids': ids}))
        with self.lock():
            ledger = self.load_ledger()
            for sequence in range(ledger['read_requests_reserved'], before_sequence, -1):
                stem = f'{sequence:06d}'
                intent_path = self.root / 'reads' / (stem + '.intent.json')
                intent = read_json(intent_path)
                if intent.get('action') != 'QUERY' or intent.get('request_sha256') != expected_request_sha:
                    continue
                receipt_path = self.root / 'reads' / (stem + '.receipt.json')
                raw_path = self.root / 'reads' / (stem + '.raw.json')
                if not receipt_path.exists() or not raw_path.exists():
                    continue
                receipt, raw = read_json(receipt_path), read_bytes(raw_path)
                require(receipt['response_sha256'] == digest(raw) and receipt['request_sha256'] == expected_request_sha
                        and receipt['package_sha256'] == self.package_sha, 'QUERY_FAILURE_RECEIPT_BINDING')
                payload = json.loads(raw)
                message = payload.get('msg', '')
                if receipt['http_status'] != 200 or payload.get('code') != 1 or not isinstance(message, str):
                    continue
                if not ('运行失败' in message or ('run failure' in message.lower() and 'tasks have failed' in message.lower())):
                    continue
                mentioned = set(re.findall(r'(?<!\d)\d{1,40}(?!\d)', message))
                if mentioned != set(ids):
                    continue
                failure = {'schema_version': 'qf.hardware-provider-terminal-failure.v1',
                    'state': 'PROVIDER_TERMINAL_FAILURE', 'batch_id': bid, 'target': ledger['batches'][bid]['target'],
                    'package_sha256': self.package_sha, 'query_ids': ids, 'query_request_sha256': expected_request_sha,
                    'raw_path': str(raw_path.relative_to(self.root)), 'raw_sha256': digest(raw),
                    'receipt_sha256': digest(read_bytes(receipt_path)), 'valid_shots': 0, 'resubmit_allowed': False}
                write_matching(self.root / 'failures' / (bid + '.json'), failure)
                ledger['batches'][bid]['state'] = 'PROVIDER_TERMINAL_FAILURE'
                ledger['batches'][bid]['failure_sha256'] = digest(canonical(failure))
                self.save_ledger(ledger)
                return {'state': 'PROVIDER_TERMINAL_FAILURE', 'batch_id': bid, 'query_ids': ids}
        return None

    def inventory(self):
        with self.lock():
            ledger = self.load_ledger()
            targets = {}
            for target in TARGETS:
                rows = [r for r in ledger['batches'].values() if r['target'] == target]
                targets[target] = {'prepared': sum(r['circuit_count'] for r in rows),
                    'attempted': sum(r['circuit_count'] for r in rows if r['state'] != 'PREPARED'),
                    'accepted': sum(len(r['query_ids']) for r in rows),
                    'terminal_valid': sum(len(r.get('result_sha256', {})) for r in rows if r['state'] == 'COMPLETED'),
                    'terminal_failed': sum(len(r['query_ids']) for r in rows if r['state'] == 'PROVIDER_TERMINAL_FAILURE'),
                    'sticky_batches': self.hazards(ledger, target),
                    'billing_policy': self.package['billing_policies'][target],
                    'monetary_amount_limit': None if target == 'tianyan-287' else 0}
            return {'schema_version': 'qf.hardware-recovery-inventory.v2', 'package_sha256': self.package_sha,
                    'targets': targets, 'read_requests_reserved': ledger['read_requests_reserved'],
                    'billing_policies': self.package['billing_policies'], 'monetary_amount_limit': None,
                    'paid_window_expires_at': self.package['paid_window_expires_at']}

    def run_pool(self, jobs, action, workers):
        outcomes, blocked = [], set()
        todo = iter(jobs)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = {}
            def fill():
                while len(pending) < workers:
                    try:
                        bid, target = next(todo)
                    except StopIteration:
                        return
                    if target not in blocked:
                        pending[pool.submit(getattr(self.session(), action), bid)] = (bid, target)
            fill()
            while pending:
                completed, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in completed:
                    bid, target = pending.pop(future)
                    try:
                        result = future.result()
                    except Exception as error:
                        result = {'batch_id': bid, 'target': target, 'state': 'STOPPED',
                                  'code': error.code if isinstance(error, ContractError) else type(error).__name__}
                        if action == 'submit':
                            blocked.add(target)
                    outcomes.append(result)
                fill()
        return outcomes

    def tick(self):
        """One bounded observation/prepare/query/submit cycle; no sleeps or replay."""
        with self.scheduler_lock():
            self.authorize('DISCOVER')
            outcomes = []
            snapshot = self.gate()
            require(snapshot.get('passed') is True and age_ok(snapshot['observed_at'], 15), 'RESOURCE_GATE')
            memory_workers = max(1, (snapshot['memory_available_bytes'] - 512 * 1024 ** 2) // (64 * 1024 ** 2))
            workers = min(self.package['max_submit_workers'], max(1, len(os.sched_getaffinity(0)) * 2), memory_workers)
            eligible = set()
            for target in TARGETS:
                try:
                    with self.lock():
                        ledger = self.load_ledger()
                        if self.hazards(ledger, target):
                            outcomes.append({'target': target, 'state': 'STICKY_STOP'})
                            continue
                    observed = self.session().observe_target(target)
                    outcomes.append(observed)
                    if observed['state'] != 'RECOVERED':
                        continue
                    full = read_json(observed['observation_path'])
                    if self.package['billing_policies'][target] == 'USER_AUTHORIZED_METERED_EXECUTION':
                        outcomes.append(self.refresh_paid_evidence(observed['observation_path']))
                    elif type(full['device'].get('isToll')) is int and full['device']['isToll'] == 1:
                        outcomes.append(self.refresh_free_evidence(observed['observation_path']))
                    self.fee_evidence(target, full['device'])
                    if not any(r['target'] == target for r in ledger['batches'].values()):
                        outcomes.append(self.prepare_target(target, observed['observation_path']))
                    eligible.add(target)
                except Exception as error:
                    outcomes.append({'target': target, 'state': 'WAITING_GATE', 'code': error.code if isinstance(error, ContractError) else type(error).__name__})
            ledger = self.load_ledger()
            query_jobs = [(bid, r['target']) for bid, r in ledger['batches'].items() if r['state'] in {'QUERY_ID_PERSISTED', 'PENDING'}]
            outcomes.extend(self.run_pool(query_jobs[:self.package['max_query_batches_per_tick']], 'query', workers))
            ledger = self.load_ledger()
            jobs = [(bid, r['target']) for bid, r in ledger['batches'].items() if r['state'] == 'PREPARED' and r['target'] in eligible]
            # Interleave targets so each recovered device can enter its own queue.
            jobs.sort(key=lambda item: (item[0].rsplit('_', 1)[-1], item[1]))
            outcomes.extend(self.run_pool(jobs[:self.package['max_submit_batches_per_tick']], 'submit', workers))
            result = {'state': 'TICK_COMPLETE', 'observed_at': utc().isoformat(), 'workers': workers,
                      'outcomes': outcomes, 'inventory': self.inventory()}
            write_once(self.root / 'ticks' / (str(time.time_ns()) + '.json'), result)
            return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['describe', 'observe', 'fee', 'prepare', 'submit', 'query', 'reconcile', 'tick', 'inventory', 'validate'])
    parser.add_argument('--campaign')
    parser.add_argument('--package')
    parser.add_argument('--target', choices=TARGETS)
    parser.add_argument('--observation')
    parser.add_argument('--batch-id')
    args = parser.parse_args()
    try:
        if args.command == 'describe':
            result = identity()
        else:
            require(args.campaign and args.package, 'CAMPAIGN_AND_PACKAGE_REQUIRED')
            app = HardwareRecovery(args.campaign, args.package)
            if args.command == 'observe':
                require(args.target, 'TARGET_REQUIRED')
                result = app.observe_target(args.target)
            elif args.command == 'prepare':
                require(args.target and args.observation, 'TARGET_AND_OBSERVATION_REQUIRED')
                result = app.prepare_target(args.target, args.observation)
            elif args.command == 'fee':
                require(args.observation, 'OBSERVATION_REQUIRED')
                target = read_json(args.observation)['target']
                result = (app.refresh_paid_evidence(args.observation) if target == 'tianyan-287'
                          else app.refresh_free_evidence(args.observation))
            elif args.command == 'validate':
                app.preproduction()
                for bid in app.load_ledger()['batches']:
                    app.batch(bid)
                result = {'state': 'LOCAL_VERIFIED', 'inventory': app.inventory()}
            elif args.command in {'submit', 'query', 'reconcile'}:
                require(args.batch_id, 'BATCH_ID_REQUIRED')
                with app.scheduler_lock():
                    result = getattr(app, args.command)(args.batch_id)
            else:
                result = getattr(app, args.command)()
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as error:
        print(json.dumps({'state': 'STOPPED', 'code': error.code if isinstance(error, ContractError) else type(error).__name__, 'automatic_retry': False}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

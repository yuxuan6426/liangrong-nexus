"""Offline hardware governance tests with the real installed SDK serializer."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hardware_recovery as hw

QCIS = 'H Q0\nCZ Q0 Q1\n' + ''.join(f'M Q{i}\n' for i in range(6))


def config(target):
    return {'computerId': target, 'overview': {'coupler_map': {f'G{i}': [f'Q{i}', f'Q{i+1}'] for i in range(5)}},
            'disabledQubits': '', 'disabledCouplers': '', 'qubit': {'T1': 30},
            'readout': {'error': 0.02}, 'twoQubitGate': {'CZ': 0.01}}


class Fake:
    def __init__(self):
        self.calls = []
        self.guard = threading.Lock()
        self.sequence = 1000
        self.concurrent = self.peak = 0
        self.fail_submit = False
        self.partial_ids = False
        self.duplicate_ids = False
        self.pending = False
        self.invalid_shots = False
        self.query_failure = self.query_transient = False
        self.status = {target: 0 for target in hw.TARGETS}
        self.toll = {target: 1 for target in hw.TARGETS}
        self.configs = {target: config(target) for target in hw.TARGETS}

    def __call__(self, method, path, headers, body):
        with self.guard:
            self.calls.append(path)
        if path == hw.TianYanPlatform.LOGIN_PATH:
            return 200, hw.canonical({'code': 0, 'data': {'access_token': 'unit-test-memory-token'}})
        if path == hw.TianYanPlatform.MACHINE_LIST_PATH:
            return 200, hw.canonical({'code': 0, 'data': [{'code': t, 'status': self.status[t], 'isToll': self.toll[t]} for t in hw.TARGETS]})
        if path.startswith(hw.TianYanPlatform.DOWNLOAD_CONFIG_PATH + '/'):
            return 200, hw.canonical({'code': 0, 'data': self.configs[path.rsplit('/', 1)[1]]})
        if path == hw.TianYanPlatform.SUBMIT_EXP_PATH:
            with self.guard:
                self.concurrent += 1
                self.peak = max(self.concurrent, self.peak)
                n = self.sequence
                self.sequence += 5
            time.sleep(0.04)
            with self.guard:
                self.concurrent -= 1
            if self.fail_submit:
                raise TimeoutError('private provider diagnostic')
            if self.duplicate_ids:
                n = 1000
            return 200, hw.canonical({'code': 0, 'data': {'query_ids': [str(n+i) for i in range(4 if self.partial_ids else 5)]}})
        if path == hw.TianYanPlatform.QUERY_EXP_PATH:
            ids = json.loads(body)['query_ids']
            if self.query_failure:
                return 200, hw.canonical({'code': 1, 'msg': 'Run failure:' + ','.join(ids) + ' tasks have failed; ' + ','.join(ids) + '运行失败'})
            if self.query_transient:
                return 503, hw.canonical({'code': 1, 'msg': 'TEMPORARY_READ_FAILURE'})
            rows = [] if self.pending else [{'experimentTaskId': qid,
                'resultStatus': [list(range(6))] + [[1]*6] * (1023 if self.invalid_shots else 1024),
                'probability': {'111111': 1.0}} for qid in ids]
            return 200, hw.canonical({'code': 0, 'data': {'experimentResultModelList': rows}})
        raise AssertionError(path)


class HardwareTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.campaign_path = self.root / 'campaign.json'
        self.campaign = {'campaign_id': hw.cloud.CAMPAIGN_ID, 'source_commit': 'a'*40, 'remote_root': str(self.root / 'remote')}
        hw.write_once(self.campaign_path, self.campaign)
        pre = self.root / 'preproduction'
        pre.mkdir()
        hw.write_once(pre / 'circuit.qcis', QCIS.encode())
        atomic = []
        records = []
        logical = [{'logical_id': f'message_{i:04d}', 'family': 'TEST', 'path': 'circuit.qcis', 'sha256': hw.digest(QCIS.encode())} for i in range(1000)]
        for target in hw.TARGETS:
            records.extend({'job_id': target + '__' + r['logical_id'], 'target': target, 'logical_id': r['logical_id'],
                'path': r['path'], 'sha256': r['sha256'], 'sdk_total_variation': 0, 'parent_receipt_sha256': 'b'*64} for r in logical)
            atomic.extend({'batch_id': f'{target}_atomic_{i:03d}', 'target': target,
                'job_ids': [target + '__' + r['logical_id'] for r in logical[i*5:i*5+5]]} for i in range(200))
        hw.write_once(pre / 'atomic_batches.json', {'batches': atomic})
        hw.write_once(pre / 'manifest.json', {'schema_version': 'qf.standalone-hardware-preproduction.v1',
            'campaign_id': self.campaign['campaign_id'], 'hardware_submissions': 0,
            'logical_circuits': logical, 'target_circuits': records, 'atomic_batches_sha256': hw.digest(hw.read_bytes(pre / 'atomic_batches.json'))})
        self.package_path = self.root / 'authorization.json'
        self.package = {'schema_version': 'qf.hardware-recovery-authorization.v1', 'package_id': 'E07_hardware_recovery_test',
            'campaign_id': self.campaign['campaign_id'], 'campaign_sha256': hw.digest(hw.read_bytes(self.campaign_path)),
            'source_commit': 'a'*40, 'workspace_commit': 'c'*40, 'run_id': 'hardware_recovery_test', 'data_epoch': 'hardware_recovery_test_epoch',
            'authorized': True, 'authorization_basis': 'OFFLINE UNIT TEST AUTHORIZATION',
            'issued_at': (hw.utc()-timedelta(minutes=1)).isoformat(), 'expires_at': (hw.utc()+timedelta(days=1)).isoformat(),
            'allowed_actions': ['LOGIN', 'DISCOVER', 'READ_CONFIG', 'PREPARE', 'SUBMIT', 'QUERY'],
            'ledger_root': str(self.root / 'remote' / 'E07_hardware_recovery_test' / 'ledger'),
            'implementation': hw.identity(), 'preproduction': {'manifest_path': str(pre / 'manifest.json'), 'manifest_sha256': hw.digest(hw.read_bytes(pre / 'manifest.json'))},
            'target_budgets': {t: {'max_circuits': 500, 'max_shots': 512000, 'shots_per_circuit': 1024, 'max_pending_batches': 100} for t in hw.TARGETS},
            'max_total_shots': 1024000, 'max_read_requests': 10000, 'max_submit_workers': 8,
            'max_submit_batches_per_tick': 200, 'max_query_batches_per_tick': 200,
            'calibration_max_age_seconds': 3600, 'fee_max_age_seconds': 1800, 'incremental_spend_max': 0}
        hw.write_once(self.package_path, self.package)
        self.fake = Fake()

    def app(self, **kwargs):
        return hw.HardwareRecovery(self.campaign_path, self.package_path, transport=self.fake,
            credential_loader=lambda _: 'unit-test-memory-credential', gate=kwargs.pop('gate', lambda: {
                'observed_at': hw.utc().isoformat(), 'passed': True, 'cpu_busy_percent': 1, 'memory_available_bytes': 4*1024**3}), **kwargs)

    def fee(self, app, target):
        root = app.root / 'fee_evidence'
        root.mkdir(exist_ok=True)
        for role in ['AUTHENTICATED_UI_PRICE', 'AUTHENTICATED_SDK_DEVICE']:
            hw.write_matching(root / (role + '.json'), {'role': role, 'source': 'UNIT_TEST_ONLY'})
        evidence = {'schema_version': 'qf.hardware-zero-cost-evidence.v1', 'target': target,
            'campaign_id': self.campaign['campaign_id'], 'package_sha256': app.package_sha,
            'credential_name': hw.credential_name(target), 'status': 'VERIFIED_ZERO_COST',
            'observed_at': hw.utc().isoformat(), 'valid_until': (hw.utc()+timedelta(minutes=10)).isoformat(),
            'fee_per_shot': 0, 'fee_per_circuit': 0, 'reserved_free_shots': 512000,
            'provider_is_toll_observed': 1, 'basis': 'PROMOTIONAL_UNMETERED',
            'sources': [{'path': role + '.json', 'role': role, 'sha256': hw.digest(hw.read_bytes(root / (role + '.json')))}
                        for role in ['AUTHENTICATED_UI_PRICE', 'AUTHENTICATED_SDK_DEVICE']]}
        hw.write_once(root / (target + '.json'), evidence)
        return root / (target + '.json')

    def prepared(self, target='tianyan176'):
        app = self.app()
        observed = app.observe_target(target)
        fresh = self.app()
        self.assertEqual(fresh.prepare_target(target, observed['observation_path'])['circuits'], 500)
        self.fee(fresh, target)
        return fresh

    def test_freeze_partitions_500_and_preserves_source(self):
        before = hw.read_bytes(self.root / 'preproduction/manifest.json')
        app = self.prepared()
        inv = app.inventory()['targets']['tianyan176']
        self.assertEqual(inv, {'prepared': 500, 'attempted': 0, 'accepted': 0, 'terminal_valid': 0, 'terminal_failed': 0, 'sticky_batches': []})
        self.assertEqual(hw.read_bytes(self.root / 'preproduction/manifest.json'), before)

    def test_sdk_atomic_size_and_target(self):
        batch = {'batch_id': 'b001', 'target': 'tianyan176', 'shots': 1024,
            'circuits': [{'circuit_id': f'c{i}', 'qcis': QCIS, 'measurement_order': list(range(6))} for i in range(5)]}
        self.assertEqual(hw.serialize(batch)['computerCode'], 'tianyan176')
        batch['circuits'].append(dict(batch['circuits'][0], circuit_id='c6'))
        with self.assertRaisesRegex(hw.ContractError, 'FIVE_CIRCUIT_ATOMIC_BATCH'):
            hw.serialize(batch)

    def test_first_submit_receipt_query_and_no_replay(self):
        self.prepared()
        receipt = self.app().submit('tianyan176_atomic_000')
        self.assertEqual(len(receipt['query_ids']), 5)
        self.assertEqual(self.app().query('tianyan176_atomic_000')['state'], 'COMPLETED')
        self.assertEqual(self.app().query('tianyan176_atomic_000')['state'], 'COMPLETED')
        with self.assertRaises(hw.ContractError):
            self.app().submit('tianyan176_atomic_000')
        self.assertEqual(self.fake.calls.count(hw.TianYanPlatform.SUBMIT_EXP_PATH), 1)
        for path in Path(self.package['ledger_root']).rglob('*'):
            if path.is_file():
                raw = path.read_bytes()
                self.assertNotIn(b'unit-test-memory-token', raw)
                self.assertNotIn(b'unit-test-memory-credential', raw)

    def test_parallel_atomic_batches_exceed_five_global_circuits(self):
        app = self.prepared()
        jobs = [(f'tianyan176_atomic_{i:03d}', 'tianyan176') for i in range(8)]
        out = app.run_pool(jobs, 'submit', 8)
        self.assertTrue(all(row['state'] == 'QUERY_ID_PERSISTED' for row in out), out)
        self.assertGreater(self.fake.peak, 1)
        self.assertEqual(app.inventory()['targets']['tianyan176']['accepted'], 40)

    def test_unknown_is_sticky_and_preserves_reserved_shots(self):
        app = self.prepared()
        self.fake.fail_submit = True
        with self.assertRaisesRegex(hw.ContractError, 'UNKNOWN_SUBMIT_OUTCOME'):
            self.app().submit('tianyan176_atomic_000')
        with self.assertRaisesRegex(hw.ContractError, 'TARGET_STICKY_OR_CONSUMED'):
            self.app().submit('tianyan176_atomic_001')
        self.assertEqual(app.inventory()['targets']['tianyan176']['sticky_batches'], ['tianyan176_atomic_000'])
        self.assertEqual(app.load_ledger()['batches']['tianyan176_atomic_000']['shots'], 5120)

    def test_partial_ids_sticky(self):
        self.prepared()
        self.fake.partial_ids = True
        with self.assertRaisesRegex(hw.ContractError, 'UNKNOWN_SUBMIT_OUTCOME'):
            self.app().submit('tianyan176_atomic_000')

    def test_cross_batch_duplicates_sticky(self):
        self.prepared()
        self.fake.duplicate_ids = True
        self.app().submit('tianyan176_atomic_000')
        with self.assertRaisesRegex(hw.ContractError, 'UNKNOWN_SUBMIT_OUTCOME'):
            self.app().submit('tianyan176_atomic_001')

    def test_missing_fee_proof_no_write(self):
        app = self.prepared()
        (app.root / 'fee_evidence/tianyan176.json').unlink()
        with self.assertRaisesRegex(hw.ContractError, 'WAITING_ZERO_COST_EVIDENCE'):
            self.app().submit('tianyan176_atomic_000')
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_fee_expiry_no_write(self):
        app = self.prepared()
        path = app.root / 'fee_evidence/tianyan176.json'
        fee = hw.read_json(path)
        fee['observed_at'] = (hw.utc()-timedelta(minutes=5)).isoformat()
        fee['valid_until'] = (hw.utc()-timedelta(minutes=1)).isoformat()
        hw.replace_json(path, fee)
        with self.assertRaisesRegex(hw.ContractError, 'ZERO_COST_EXPIRED'):
            self.app().submit('tianyan176_atomic_000')
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_live_disabled_mapping_no_write(self):
        self.prepared()
        self.fake.configs['tianyan176']['disabledQubits'] = 'Q0'
        with self.assertRaisesRegex(hw.ContractError, 'LIVE_QUBIT_DISABLED'):
            self.app().submit('tianyan176_atomic_000')
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_new_calibration_frozen_per_first_write(self):
        app = self.prepared()
        self.fake.configs['tianyan176']['qubit']['T1'] = 35
        self.app().submit('tianyan176_atomic_000')
        intent = hw.read_json(app.root / 'submit/tianyan176_atomic_000.intent.json')
        self.assertEqual(intent['calibration_sha256'], hw.digest(hw.canonical(self.fake.configs['tianyan176'])))
        self.assertNotEqual(intent['calibration_sha256'], app.batch('tianyan176_atomic_000')['calibration_sha256'])

    def test_stale_resource_blocks_write(self):
        self.prepared()
        app = self.app(gate=lambda: {'observed_at': (hw.utc()-timedelta(seconds=16)).isoformat(),
                'passed': True, 'cpu_busy_percent': 1, 'memory_available_bytes': 4*1024**3})
        with self.assertRaisesRegex(hw.ContractError, 'FRESH_RESOURCE_AND_DEVICE_GATE'):
            app.submit('tianyan176_atomic_000')
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_receipt_crash_reconciles_only_raw_ids(self):
        self.prepared()
        app = self.app()
        with mock.patch.object(app, 'persist_ids', side_effect=OSError()):
            with self.assertRaisesRegex(hw.ContractError, 'UNKNOWN_SUBMIT_OUTCOME'):
                app.submit('tianyan176_atomic_000')
        self.assertEqual(self.app().reconcile('tianyan176_atomic_000')['state'], 'QUERY_ID_PERSISTED')
        self.assertEqual(self.fake.calls.count(hw.TianYanPlatform.SUBMIT_EXP_PATH), 1)

    def test_orphan_intent_stops_restart(self):
        app = self.prepared()
        hw.write_once(app.root / 'submit/tianyan176_atomic_000.intent.json', {'fixture': 'CRASH_AFTER_INTENT'})
        with self.assertRaisesRegex(hw.ContractError, 'TARGET_STICKY_OR_CONSUMED'):
            self.app().submit('tianyan176_atomic_001')

    def test_pending_results_and_shots_failure(self):
        self.prepared()
        self.app().submit('tianyan176_atomic_000')
        self.fake.pending = True
        self.assertEqual(self.app().query('tianyan176_atomic_000')['state'], 'PENDING')
        self.fake.pending = False
        self.fake.invalid_shots = True
        with self.assertRaisesRegex(hw.ContractError, 'RESULT_INVALID'):
            self.app().query('tianyan176_atomic_000')
        with self.assertRaisesRegex(hw.ContractError, 'TARGET_STICKY_OR_CONSUMED'):
            self.app().submit('tianyan176_atomic_001')

    def test_tick_observes_waiting_without_submit(self):
        self.fake.status = {t: 1 for t in hw.TARGETS}
        result = self.app().tick()
        self.assertEqual(result['state'], 'TICK_COMPLETE')
        self.assertEqual([row['state'] for row in result['outcomes']], ['WAITING_DEVICE']*2)
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_scheduler_lock_excludes_second_tick(self):
        app = self.app()
        with app.scheduler_lock():
            with self.assertRaisesRegex(hw.ContractError, 'SCHEDULER_ALREADY_RUNNING'):
                self.app().tick()

    def test_unattended_tick_submits_500_free_and_holds_paid_target(self):
        self.fake.toll['tianyan-287'] = 2
        result = self.app().tick()
        inventory = result['inventory']['targets']
        self.assertEqual(inventory['tianyan176']['accepted'], 500)
        self.assertEqual(inventory['tianyan-287']['attempted'], 0)
        self.assertEqual(self.fake.calls.count(hw.TianYanPlatform.SUBMIT_EXP_PATH), 100)
        fee = hw.read_json(Path(self.package['ledger_root']) / 'fee_evidence/tianyan176.json')
        self.assertEqual(fee['basis'], 'SDK_FREE_DEVICE')
        self.assertIsNone(fee['provider_numeric_quota'])
        self.assertEqual(fee['reservation_kind'], 'LOCAL_CAMPAIGN_SHOT_CAP')

    def test_sdk_fee_flag_change_blocks_all_writes(self):
        self.prepared()
        self.fake.toll['tianyan176'] = 2
        with self.assertRaisesRegex(hw.ContractError, 'PROVIDER_FEE_FLAG_CHANGED'):
            self.app().submit('tianyan176_atomic_000')
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_result_calibration_tamper_detected(self):
        app = self.prepared()
        self.app().submit('tianyan176_atomic_000')
        path = app.root / 'submit/tianyan176_atomic_000.calibration.json'
        altered = hw.read_json(path)
        altered['qubit']['T1'] = 99
        hw.replace_json(path, altered)
        with self.assertRaisesRegex(hw.ContractError, 'RESULT_CALIBRATION_BINDING'):
            self.app().query('tianyan176_atomic_000')

    def test_real_preproduction_native_qcis_serialization(self):
        root = Path(__file__).resolve().parents[3]
        pre = root / '04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/hardware_preproduction_v2'
        if not pre.exists():
            self.skipTest('Frozen production package not present on this test host')
        manifest = hw.read_json(pre / 'manifest.json')
        for target in hw.TARGETS:
            selected = [r for r in manifest['target_circuits'] if r['target'] == target][::200][:5]
            batch = {'batch_id': target + '_validation', 'target': target, 'shots': 1024, 'circuits': []}
            for item in selected:
                qcis = hw.read_bytes(pre / item['path']).decode()
                batch['circuits'].append({'circuit_id': item['job_id'], 'qcis': qcis,
                    'measurement_order': hw.cloud.measurement_order(qcis, 6)})
            self.assertEqual(len(hw.serialize(batch)['circuit']), 5)

    def test_bijective_relabel_to_new_active_physical_labels(self):
        cfg = config('tianyan176')
        cfg['overview']['coupler_map'] = {f'G{i}': [f'Q{i+10}', f'Q{i+11}'] for i in range(5)}
        cfg['disabledQubits'] = ','.join(f'Q{i}' for i in range(6))
        source = QCIS.replace('H Q0', 'RZ Q0 0.000000000123456789')
        transformed, mapping = hw.remap_for_live(source, cfg)
        self.assertEqual(set(mapping), set(map(str, range(6))))
        self.assertEqual(len(set(mapping.values())), 6)
        self.assertIn('0.000000000123456789', transformed)
        self.assertEqual(hw.regularity(transformed, cfg), [mapping[str(q)] for q in range(6)])
        reverse = {str(new): int(old) for old, new in mapping.items()}
        self.assertEqual(hw.re.sub(r'\bQ(\d+)\b', lambda m: 'Q'+str(reverse[m[1]]), transformed), source)

    def test_disabled_old_edge_remaps_during_preparation(self):
        self.fake.configs['tianyan176']['disabledCouplers'] = 'G0'
        self.fake.configs['tianyan176']['overview']['coupler_map']['G5'] = ['Q5', 'Q6']
        app = self.prepared()
        frozen = app.batch('tianyan176_atomic_000')
        parent = frozen['parents'][0]
        self.assertNotEqual(parent['parent_qcis_sha256'], parent['qcis_sha256'])
        self.assertEqual(parent['parent_qcis_sha256'], hw.digest(QCIS.encode()))
        hw.regularity(frozen['batch']['circuits'][0]['qcis'], self.fake.configs['tianyan176'])

    def test_insufficient_current_embedding_fails_closed(self):
        cfg = config('tianyan176')
        cfg['disabledQubits'] = 'Q0,Q1'
        with self.assertRaises(hw.ContractError):
            hw.remap_for_live(QCIS, cfg)

    def test_explicit_terminal_failure_binds_original_ids(self):
        app = self.prepared()
        self.app().submit('tianyan176_atomic_000')
        self.fake.query_failure = True
        self.assertEqual(self.app().query('tianyan176_atomic_000')['state'], 'PROVIDER_TERMINAL_FAILURE')
        calls = len(self.fake.calls)
        self.assertEqual(self.app().query('tianyan176_atomic_000')['state'], 'PROVIDER_TERMINAL_FAILURE')
        self.assertEqual(len(self.fake.calls), calls)
        self.assertEqual(app.inventory()['targets']['tianyan176']['terminal_failed'], 5)
        self.assertEqual(app.inventory()['targets']['tianyan176']['terminal_valid'], 0)

    def test_transient_query_read_error_preserves_queryable_ids(self):
        app = self.prepared()
        self.app().submit('tianyan176_atomic_000')
        self.fake.query_transient = True
        with self.assertRaisesRegex(hw.ContractError, 'READ_INTERRUPTED'):
            self.app().query('tianyan176_atomic_000')
        self.assertEqual(app.load_ledger()['batches']['tianyan176_atomic_000']['state'], 'QUERY_ID_PERSISTED')
        self.fake.query_transient = False
        self.assertEqual(self.app().query('tianyan176_atomic_000')['state'], 'COMPLETED')

    def test_authorization_implementation_tamper(self):
        package = dict(self.package)
        package['implementation'] = dict(package['implementation'], sdk_source_sha256='f'*64)
        hw.replace_json(self.package_path, package)
        with self.assertRaisesRegex(hw.ContractError, 'IMPLEMENTATION_OR_SDK_CHANGED'):
            self.app()


if __name__ == '__main__':
    unittest.main()

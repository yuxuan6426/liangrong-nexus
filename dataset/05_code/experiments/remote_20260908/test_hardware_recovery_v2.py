"""Offline v2 acceptance using the v1 circuit/transport fixtures and real SDK."""
from __future__ import annotations

import copy
from datetime import timedelta
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hardware_recovery_v2 as hw
import test_hardware_recovery as v1


INSTRUCTION = 'tianyan287恢复使用对应的287的密钥进行并发推送任务，抓住窗口期，好不容易等到恢复'


class HardwareV2Tests(unittest.TestCase):
    def setUp(self):
        v1.HardwareTests.setUp(self)
        self.parent_package_path = self.package_path
        self.package['max_total_shots'] = 2048000
        for budget in self.package['target_budgets'].values():
            budget.update(max_circuits=1000, max_shots=1024000, max_pending_batches=200)
        hw.replace_json(self.package_path, self.package)
        parent = v1.hw.HardwareRecovery(self.campaign_path, self.package_path, transport=self.fake)
        self.parent_ledger = parent.root / 'ledger.json'
        self.stop_path = self.root / 'stop.json'
        self.stop = {'schema_version': 'qf.hardware-watch-stop-receipt.v1', 'status': 'STOPPED_VERIFIED',
            'campaign_id': self.campaign['campaign_id'], 'parent_package_sha256': parent.package_sha,
            'parent_ledger_sha256': hw.digest(hw.read_bytes(self.parent_ledger)),
            'observed_at': hw.utc().isoformat(), 'registered_job_id': 'offline_previous_watcher',
            'processes': [{'pid': 2147483646, 'start_ticks': 1}, {'pid': 2147483645, 'start_ticks': 1}]}
        hw.write_once(self.stop_path, self.stop)
        self.package = copy.deepcopy(self.package)
        self.package.update(schema_version='qf.hardware-recovery-authorization.v2',
            package_id='E07_hardware_recovery_v2_test', run_id='hardware_recovery_v2_test',
            data_epoch='hardware_recovery_v2_test_epoch', implementation=hw.identity(), max_submit_workers=16,
            ledger_root=str(self.root / 'remote/E07_hardware_recovery_v2_test/ledger'),
            billing_policies={'tianyan176': 'ZERO_COST_ONLY', 'tianyan-287': 'USER_AUTHORIZED_METERED_EXECUTION'},
            paid_window_expires_at=(hw.utc() + timedelta(minutes=10)).isoformat(),
            paid_authorization={'target': 'tianyan-287', 'credential_name': 'TIANYAN287_CONNECTION_KEY',
                'user_instruction': INSTRUCTION, 'instruction_sha256': hw.digest(INSTRUCTION.encode()),
                'authorized_at': self.package['issued_at'], 'max_circuits': 1000, 'max_shots': 1024000,
                'shots_per_circuit': 1024, 'monetary_amount_limit': None},
            succession={'parent_package_path': str(self.parent_package_path),
                'parent_package_sha256': parent.package_sha, 'parent_ledger_path': str(self.parent_ledger),
                'parent_ledger_sha256': self.stop['parent_ledger_sha256'],
                'stop_receipt_path': str(self.stop_path), 'stop_receipt_sha256': hw.digest(hw.read_bytes(self.stop_path))})
        del self.package['incremental_spend_max']
        self.package_path = self.root / 'authorization_v2.json'
        hw.write_once(self.package_path, self.package)
        self.fake.toll['tianyan-287'] = 2
        self.loaded_credentials = []

    def app(self, **kwargs):
        def credential_loader(name):
            self.loaded_credentials.append(name)
            return 'unit-test-memory-credential'
        return hw.HardwareRecovery(self.campaign_path, self.package_path, transport=self.fake,
            credential_loader=credential_loader, gate=kwargs.pop('gate', lambda: {
                'observed_at': hw.utc().isoformat(), 'passed': True, 'cpu_busy_percent': 1,
                'memory_available_bytes': 4*1024**3}), **kwargs)

    def prepared(self, target='tianyan176'):
        observed = self.app().observe_target(target)
        app = self.app()
        self.assertEqual(app.prepare_target(target, observed['observation_path'])['circuits'], 1000)
        if target == 'tianyan-287':
            app.refresh_paid_evidence(observed['observation_path'])
        else:
            app.refresh_free_evidence(observed['observation_path'])
        return app

    def update_stop(self):
        hw.replace_json(self.stop_path, self.stop)
        self.package['succession']['stop_receipt_sha256'] = hw.digest(hw.read_bytes(self.stop_path))
        hw.replace_json(self.package_path, self.package)

    def test_paid_submit_uses_287_key_and_factual_billing_receipt(self):
        app = self.prepared('tianyan-287')
        self.loaded_credentials.clear()
        self.assertEqual(self.app().submit('tianyan-287_atomic_000')['state'], 'QUERY_ID_PERSISTED')
        self.assertEqual(self.loaded_credentials, ['TIANYAN287_CONNECTION_KEY'])
        fee = hw.read_json(app.root / 'submit/tianyan-287_atomic_000.fee.json')
        intent = hw.read_json(app.root / 'submit/tianyan-287_atomic_000.intent.json')
        self.assertEqual(fee['provider_is_toll_observed'], 2)
        self.assertEqual(fee['reserved_campaign_shots'], 1024000)
        self.assertEqual(fee['authorization_sha256'], hw.digest(hw.canonical(self.package['paid_authorization'])))
        self.assertIsNone(fee['monetary_amount_limit'])
        self.assertFalse({'reserved_free_shots', 'fee_per_shot', 'fee_per_circuit'}.intersection(fee))
        self.assertNotIn('zero_cost_evidence_sha256', intent)
        self.assertEqual(intent['billing_policy'], 'USER_AUTHORIZED_METERED_EXECUTION')
        self.assertEqual(intent['cost_authorization_evidence_sha256'], hw.digest(hw.canonical(fee)))
        self.assertNotIn('incremental_spend_max', app.inventory())

    def test_expired_paid_window_blocks_prepare_submit_but_queries_existing_ids(self):
        self.prepared('tianyan-287')
        self.app().submit('tianyan-287_atomic_000')
        future = hw.timestamp(self.package['paid_window_expires_at']) + timedelta(seconds=1)
        with mock.patch.object(hw, 'utc', return_value=future):
            app = self.app()
            self.assertEqual(app.query('tianyan-287_atomic_000')['state'], 'COMPLETED')
            with self.assertRaisesRegex(hw.ContractError, 'PAID_EXECUTION_WINDOW_EXPIRED'):
                self.app().submit('tianyan-287_atomic_001')
            with self.assertRaisesRegex(hw.ContractError, 'PAID_EXECUTION_WINDOW_EXPIRED'):
                self.app().prepare_target('tianyan-287', self.root / 'unused')
            self.app().authorize_target('PREPARE', 'tianyan176')
        self.assertEqual(self.fake.calls.count(hw.TianYanPlatform.SUBMIT_EXP_PATH), 1)

    def test_paid_evidence_mutations_block_before_external_write(self):
        app = self.prepared('tianyan-287')
        path = app.root / 'fee_evidence/tianyan-287.json'
        original = hw.read_json(path)
        for mutation in ({'credential_name': 'TIANYAN176_CONNECTION_KEY'}, {'authorization_sha256': '0'*64},
                         {'reserved_campaign_shots': 5120}, {'fee_per_shot': 0},
                         {'provider_is_toll_observed': 1}, {'monetary_amount_limit': 0}):
            with self.subTest(mutation=mutation):
                hw.replace_json(path, {**original, **mutation})
                with self.assertRaises(hw.ContractError):
                    self.app().submit('tianyan-287_atomic_000')
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_paid_tick_submits_exactly_1000_with_16_worker_capacity(self):
        self.fake.status['tianyan176'] = 1
        app = self.app()
        self.assertIs(type(app.session()), hw.HardwareRecovery)
        self.assertEqual(app.session().package['implementation'], hw.identity())
        with mock.patch.object(hw.os, 'sched_getaffinity', return_value=set(range(8))):
            result = app.tick()
        self.assertEqual(result['workers'], 16)
        self.assertEqual(result['inventory']['targets']['tianyan-287']['accepted'], 1000)
        self.assertEqual(result['inventory']['targets']['tianyan176']['attempted'], 0)
        self.assertEqual(self.fake.calls.count(hw.TianYanPlatform.SUBMIT_EXP_PATH), 200)
        self.assertGreater(self.fake.peak, 1)
        # A later tick queries the persisted IDs and consumes no new submission budget.
        app.tick()
        self.assertEqual(self.fake.calls.count(hw.TianYanPlatform.SUBMIT_EXP_PATH), 200)
        self.assertEqual(app.inventory()['targets']['tianyan-287']['terminal_valid'], 1000)

    def test_both_paid_flags_do_not_enable_176(self):
        self.fake.toll['tianyan176'] = 2
        self.fake.status['tianyan-287'] = 1
        report = self.app().tick()
        self.assertEqual(report['inventory']['targets']['tianyan176']['attempted'], 0)
        self.assertTrue(any(o.get('code') == 'WAITING_ZERO_COST_EVIDENCE' for o in report['outcomes']))
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    def test_predecessor_identity_running_blocks_successor(self):
        identity = hw.process_identity(os.getpid())
        self.stop['processes'][0] = {'pid': os.getpid(), 'start_ticks': identity['start_ticks']}
        self.update_stop()
        with self.assertRaisesRegex(hw.ContractError, 'PREDECESSOR_PROCESS_RUNNING'):
            self.app()

    def test_predecessor_ledger_hash_and_orphan_intent_block_successor(self):
        original = hw.read_json(self.parent_ledger)
        hw.replace_json(self.parent_ledger, {**original, 'read_requests_reserved': 1})
        with self.assertRaisesRegex(hw.ContractError, 'SUCCESSION_SOURCE_CHANGED'):
            self.app()
        hw.replace_json(self.parent_ledger, original)
        hw.write_once(self.parent_ledger.parent / 'submit/orphan.intent.json', {'state': 'SUBMIT_INTENT_DURABLE'})
        with self.assertRaisesRegex(hw.ContractError, 'PREDECESSOR_HAS_SUBMIT_ARTIFACTS'):
            self.app()

    def test_predecessor_nonzero_ledger_rejected_even_with_rebound_sha(self):
        ledger = hw.read_json(self.parent_ledger)
        ledger['query_ids']['known-id'] = {'batch_id': 'old'}
        hw.replace_json(self.parent_ledger, ledger)
        sha = hw.digest(hw.read_bytes(self.parent_ledger))
        self.stop['parent_ledger_sha256'] = sha
        self.package['succession']['parent_ledger_sha256'] = sha
        self.update_stop()
        with self.assertRaisesRegex(hw.ContractError, 'PREDECESSOR_HAS_SUBMISSIONS'):
            self.app()

    def test_predecessor_scheduler_lock_excludes_successor(self):
        parent = v1.hw.HardwareRecovery(self.campaign_path, self.parent_package_path, transport=self.fake)
        with parent.scheduler_lock():
            with self.assertRaisesRegex(hw.ContractError, 'PREDECESSOR_SCHEDULER_RUNNING'):
                self.app().tick()

    def test_paid_unknown_is_sticky_and_never_replayed(self):
        app = self.prepared('tianyan-287')
        self.fake.fail_submit = True
        with self.assertRaisesRegex(hw.ContractError, 'UNKNOWN_SUBMIT_OUTCOME'):
            self.app().submit('tianyan-287_atomic_000')
        with self.assertRaisesRegex(hw.ContractError, 'TARGET_STICKY_OR_CONSUMED'):
            self.app().submit('tianyan-287_atomic_001')
        self.assertEqual(self.fake.calls.count(hw.TianYanPlatform.SUBMIT_EXP_PATH), 1)
        self.assertEqual(app.inventory()['targets']['tianyan-287']['sticky_batches'], ['tianyan-287_atomic_000'])

    def test_paid_changed_device_flag_and_stale_gate_block_write(self):
        self.prepared('tianyan-287')
        self.fake.toll['tianyan-287'] = 1
        with self.assertRaisesRegex(hw.ContractError, 'PROVIDER_FEE_FLAG_CHANGED'):
            self.app().submit('tianyan-287_atomic_000')
        self.fake.toll['tianyan-287'] = 2
        app = self.app(gate=lambda: {'observed_at': (hw.utc()-timedelta(seconds=16)).isoformat(),
            'passed': True, 'cpu_busy_percent': 1, 'memory_available_bytes': 4*1024**3})
        with self.assertRaisesRegex(hw.ContractError, 'FRESH_RESOURCE_AND_DEVICE_GATE'):
            app.submit('tianyan-287_atomic_000')
        self.assertNotIn(hw.TianYanPlatform.SUBMIT_EXP_PATH, self.fake.calls)

    # Preserve focused regressions from the unchanged v1 fixtures under the v2 class.
    test_first_submit_receipt_query_and_no_replay = v1.HardwareTests.test_first_submit_receipt_query_and_no_replay
    test_partial_ids_sticky = v1.HardwareTests.test_partial_ids_sticky
    test_cross_batch_duplicates_sticky = v1.HardwareTests.test_cross_batch_duplicates_sticky
    test_live_disabled_mapping_no_write = v1.HardwareTests.test_live_disabled_mapping_no_write
    test_new_calibration_frozen_per_first_write = v1.HardwareTests.test_new_calibration_frozen_per_first_write
    test_receipt_crash_reconciles_only_raw_ids = v1.HardwareTests.test_receipt_crash_reconciles_only_raw_ids
    test_result_calibration_tamper_detected = v1.HardwareTests.test_result_calibration_tamper_detected
    test_authorization_implementation_tamper = v1.HardwareTests.test_authorization_implementation_tamper


if __name__ == '__main__':
    unittest.main()

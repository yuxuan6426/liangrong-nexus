"""Focused offline raw-shot recovery tests under the frozen v2 package."""
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hardware_result_reconcile_v1 as reconcile
import hardware_recovery_v2 as hw
import test_hardware_recovery_v2 as fixtures


class IndependentProbabilityFake(fixtures.v1.Fake):
    def __init__(self):
        super().__init__()
        self.bad_axis = self.partial_shots = False

    def __call__(self, method, path, headers, body):
        status, raw = super().__call__(method, path, headers, body)
        if path == hw.TianYanPlatform.QUERY_EXP_PATH:
            payload = json.loads(raw)
            rows = payload['data']['experimentResultModelList']
            for row in rows:
                row['probability'] = '{"111111":0.8,"000000":0.2}'
            if self.bad_axis:
                rows[1]['resultStatus'][0] = [1, 0, 2, 3, 4, 5]
            if self.partial_shots:
                rows[1]['resultStatus'].pop()
            return status, hw.canonical(payload)
        return status, raw


class ReconciliationTests(unittest.TestCase):
    app = fixtures.HardwareV2Tests.app
    prepared = fixtures.HardwareV2Tests.prepared

    def setUp(self):
        fixtures.HardwareV2Tests.setUp(self)
        self.fake = IndependentProbabilityFake()
        self.fake.toll['tianyan-287'] = 2
        self.bid = 'tianyan-287_atomic_000'

    def invalid(self):
        self.prepared('tianyan-287')
        self.app().submit(self.bid)
        with self.assertRaisesRegex(hw.ContractError, 'RESULT_INVALID'):
            self.app().query(self.bid)
        app = self.app()
        app.transport = reconcile.offline_only
        app.credential_loader = reconcile.offline_only
        return app

    def test_plan_apply_and_idempotence_preserve_original_identities(self):
        app = self.invalid()
        original_ledger = hw.read_bytes(app.root / 'ledger.json')
        originals = {p: p.read_bytes() for d in ('reads', 'submit', 'batches')
                     for p in (app.root / d).glob('*.json')}
        calls = len(self.fake.calls)
        plan = reconcile.reconcile(app)
        self.assertEqual(plan['raw_shots'], 5120)
        self.assertEqual(hw.read_bytes(app.root / 'ledger.json'), original_ledger)
        self.assertFalse((app.root / 'result_reconciliation_v1').exists())
        report = reconcile.reconcile(app, apply=True)
        self.assertEqual(report['external_requests'], 0)
        row = app.load_ledger()['batches'][self.bid]
        self.assertEqual(row['state'], 'COMPLETED')
        for qid in row['query_ids']:
            result = hw.read_json(app.root / 'results' / (qid + '.json'))
            self.assertEqual(result['counts'], {'111111': 1024})
            self.assertEqual(result['probabilities'], {'111111': 1.0})
            self.assertIsNone(result['provider_probability_columns_left_to_right'])
            aux = hw.read_json(app.root / result['provider_probability_artifact_path'])
            self.assertEqual(aux['raw_value'], '{"111111":0.8,"000000":0.2}')
            self.assertEqual(aux['semantics_status'], 'UNVERIFIED_PROVIDER_PROBABILITY')
        correction = hw.read_json(app.root / 'result_reconciliation_v1' / self.bid / 'intent.json')
        snapshot = app.root / 'result_reconciliation_v1' / correction['prior_ledger_snapshot_path']
        self.assertEqual(snapshot.read_bytes(), original_ledger)
        after = (app.root / 'ledger.json').read_bytes()
        self.assertEqual(reconcile.reconcile(app, apply=True)['batches'][0]['state'], 'ALREADY_COMPLETED')
        self.assertEqual((app.root / 'ledger.json').read_bytes(), after)
        self.assertEqual(len(self.fake.calls), calls)
        for p, raw in originals.items():
            self.assertEqual(p.read_bytes(), raw)

    def test_forged_query_raw_is_rejected(self):
        app = self.invalid()
        path = next(p for p in (app.root / 'reads').glob('*.intent.json') if hw.read_json(p)['action'] == 'QUERY')
        raw_path = path.with_name(path.name.replace('.intent.json', '.raw.json'))
        payload = hw.read_json(raw_path)
        payload['data']['experimentResultModelList'][0]['probability'] = '{"111111":0.7,"000000":0.3}'
        hw.replace_json(raw_path, payload)
        with self.assertRaisesRegex(hw.ContractError, 'RECONCILIATION_QUERY_RECEIPT'):
            reconcile.reconcile(app, apply=True)
        self.assertEqual(app.load_ledger()['batches'][self.bid]['state'], 'RESULT_INVALID')

    def test_wrong_query_intent_endpoint_is_rejected(self):
        app = self.invalid()
        path = next(p for p in (app.root / 'reads').glob('*.intent.json') if hw.read_json(p)['action'] == 'QUERY')
        value = hw.read_json(path)
        value['path'] = '/wrong-query-endpoint'
        hw.replace_json(path, value)
        with self.assertRaisesRegex(hw.ContractError, 'RECONCILIATION_QUERY_BINDING'):
            reconcile.reconcile(app, apply=True)

    def test_second_row_bad_axis_or_partial_shots_is_not_recovered(self):
        for key in ('bad_axis', 'partial_shots'):
            with self.subTest(key=key):
                setattr(self.fake, key, True)
                if key == 'bad_axis':
                    app = self.invalid()
                else:
                    # Another governed read under the same persisted IDs, with a later bound source.
                    self.fake.bad_axis = False
                    app = self.app()
                    app.login('tianyan-287')
                    app.read_request('QUERY', 'POST', hw.TianYanPlatform.QUERY_EXP_PATH,
                                     {'query_ids': app.load_ledger()['batches'][self.bid]['query_ids']})
                    app.transport = reconcile.offline_only
                with self.assertRaises(hw.ContractError):
                    reconcile.reconcile(app, apply=True)
                self.assertEqual(app.load_ledger()['batches'][self.bid]['state'], 'RESULT_INVALID')

    def test_unknown_state_is_never_cleared(self):
        app = self.invalid()
        ledger = app.load_ledger()
        ledger['batches'][self.bid]['state'] = 'UNKNOWN_SUBMIT_OUTCOME'
        app.save_ledger(ledger)
        with self.assertRaisesRegex(hw.ContractError, 'RECONCILIATION_STATE'):
            reconcile.reconcile(app, [self.bid], apply=True)

    def test_crash_after_results_before_ledger_can_resume_from_same_intent(self):
        app = self.invalid()
        with mock.patch.object(app, 'save_ledger', side_effect=OSError('offline crash fixture')):
            with self.assertRaises(OSError):
                reconcile.reconcile(app, apply=True)
        self.assertEqual(app.load_ledger()['batches'][self.bid]['state'], 'RESULT_INVALID')
        path = app.root / 'result_reconciliation_v1' / self.bid / 'intent.json'
        before = path.read_bytes()
        reconcile.reconcile(app, apply=True)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(app.load_ledger()['batches'][self.bid]['state'], 'COMPLETED')

    def test_completed_result_tamper_is_detected_without_overwrite(self):
        app = self.invalid()
        reconcile.reconcile(app, apply=True)
        qid = app.load_ledger()['batches'][self.bid]['query_ids'][0]
        path = app.root / 'results' / (qid + '.json')
        value = hw.read_json(path)
        value['counts'] = {'111111': 1023, '000000': 1}
        hw.replace_json(path, value)
        tampered = path.read_bytes()
        with self.assertRaisesRegex(hw.ContractError, 'COMPLETED_RECONCILIATION_CHANGED'):
            reconcile.reconcile(app, apply=True)
        self.assertEqual(path.read_bytes(), tampered)


if __name__ == '__main__':
    unittest.main()

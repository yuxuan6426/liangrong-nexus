"""Offline scope isolation, original-ledger continuation and watcher lifecycle."""
from datetime import timedelta
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hardware_watch_176_v1 as watcher
import hardware_recovery_v2 as hw
import test_hardware_recovery_v2 as fixtures
from test_hardware_watch import Clock


class AuditFake(fixtures.v1.Fake):
    def __init__(self):
        super().__init__()
        self.submitted_targets, self.queried_ids, self.config_targets = [], [], []

    def __call__(self, method, path, headers, body):
        if path == hw.TianYanPlatform.SUBMIT_EXP_PATH:
            self.submitted_targets.append(json.loads(body)['computerCode'])
        elif path == hw.TianYanPlatform.QUERY_EXP_PATH:
            self.queried_ids.extend(json.loads(body)['query_ids'])
        elif path.startswith(hw.TianYanPlatform.DOWNLOAD_CONFIG_PATH + '/'):
            self.config_targets.append(path.rsplit('/', 1)[1])
        return super().__call__(method, path, headers, body)


class ScopeTests(unittest.TestCase):
    def setUp(self):
        fixtures.HardwareV2Tests.setUp(self)
        self.fake = AuditFake()
        self.fake.toll['tianyan-287'] = 2
        self.scope_path = self.root / 'scope.json'
        instruction = 'UNIT TEST: monitor only tianyan176 and preserve existing tianyan-287 records.'
        self.scope = {'schema_version': 'qf.hardware-watch-scope.v1', 'package_sha256': hw.digest(hw.read_bytes(self.package_path)),
            'allowed_targets': ['tianyan176'], 'user_instruction': instruction,
            'user_instruction_sha256': hw.digest(instruction.encode()), 'wrapper_sha256': hw.digest(watcher.CODE.read_bytes()),
            'issued_at': hw.utc().isoformat(), 'expires_at': self.package['expires_at']}
        hw.write_once(self.scope_path, self.scope)

    def base_app(self):
        return fixtures.HardwareV2Tests.app(self)

    def app(self, **kwargs):
        def credential_loader(name):
            self.loaded_credentials.append(name)
            return 'unit-test-memory-credential'
        return watcher.Hardware176Recovery(self.campaign_path, self.package_path, self.scope_path,
            transport=self.fake, credential_loader=credential_loader,
            gate=kwargs.pop('gate', lambda: {'observed_at': hw.utc().isoformat(), 'passed': True,
                'cpu_busy_percent': 1, 'memory_available_bytes': 6*1024**3}), **kwargs)

    def previous_287(self):
        observed = self.base_app().observe_target('tianyan-287')
        app = self.base_app()
        app.prepare_target('tianyan-287', observed['observation_path'])
        app.refresh_paid_evidence(observed['observation_path'])
        self.base_app().submit('tianyan-287_atomic_000')
        self.base_app().query('tianyan-287_atomic_000')
        self.base_app().submit('tianyan-287_atomic_001')
        self.fake.calls.clear()
        self.fake.submitted_targets.clear()
        self.fake.queried_ids.clear()
        self.fake.config_targets.clear()
        self.loaded_credentials.clear()
        return app

    def test_full_176_tick_preserves_287_results_and_filters_all_requests(self):
        previous = self.previous_287()
        before = previous.load_ledger()
        preserved_rows = copy.deepcopy(before['batches'])
        preserved_ids = copy.deepcopy(before['query_ids'])
        files = {p: p.read_bytes() for p in previous.root.rglob('*.json') if p.name != 'ledger.json'}
        app = self.app()
        self.assertIs(type(app.session()), watcher.Hardware176Recovery)
        self.assertEqual(app.session().scope_sha, app.scope_sha)
        with mock.patch.object(watcher.os, 'sched_getaffinity', return_value=set(range(8))):
            report = app.tick()
        self.assertEqual(report['workers'], 16)
        self.assertEqual(report['active_targets'], ['tianyan176'])
        self.assertEqual(set(report['inventory']['targets']), {'tianyan176'})
        self.assertEqual(report['inventory']['targets']['tianyan176']['accepted'], 1000)
        app.tick()
        ledger = app.load_ledger()
        self.assertEqual(app.inventory()['targets']['tianyan176']['terminal_valid'], 1000)
        self.assertTrue(self.loaded_credentials)
        self.assertEqual(set(self.loaded_credentials), {'TIANYAN176_CONNECTION_KEY'})
        self.assertEqual(self.fake.submitted_targets, ['tianyan176']*200)
        self.assertEqual(set(self.fake.config_targets), {'tianyan176'})
        self.assertEqual(len(self.fake.queried_ids), 1000)
        self.assertTrue(all(ledger['batches'][ledger['query_ids'][qid]['batch_id']]['target'] == 'tianyan176'
                            for qid in self.fake.queried_ids))
        self.assertEqual({k:v for k,v in ledger['batches'].items() if v['target']=='tianyan-287'}, preserved_rows)
        self.assertTrue(all(ledger['query_ids'][qid] == item for qid,item in preserved_ids.items()))
        for p, raw in files.items():
            self.assertEqual(p.read_bytes(), raw, str(p))
        self.assertGreater(self.fake.peak, 1)

    def test_287_entry_points_are_hard_rejected_before_transport(self):
        self.previous_287()
        app = self.app()
        for call in [lambda: app.login('tianyan-287'), lambda: app.discover('tianyan-287'),
            lambda: app.observe_target('tianyan-287'), lambda: app.prepare_target('tianyan-287', 'unused'),
            lambda: app.submit('tianyan-287_atomic_002'), lambda: app.query('tianyan-287_atomic_001'),
            lambda: app.reconcile('tianyan-287_atomic_001'),
            lambda: app.fee_evidence('tianyan-287', {}), lambda: app.refresh_paid_evidence('unused')]:
            with self.subTest(call=call):
                with self.assertRaisesRegex(hw.ContractError, 'TARGET_OUTSIDE_176_SCOPE'):
                    call()
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.loaded_credentials, [])

    def test_direct_read_config_and_query_cannot_cross_scope(self):
        previous = self.previous_287()
        app = self.app()
        app.login()
        calls = len(self.fake.calls)
        with self.assertRaisesRegex(hw.ContractError, 'SCOPED_CONFIG_REQUEST'):
            app.read_request('READ_CONFIG', 'GET', hw.TianYanPlatform.DOWNLOAD_CONFIG_PATH+'/tianyan-287')
        ids = previous.load_ledger()['batches']['tianyan-287_atomic_001']['query_ids']
        with self.assertRaisesRegex(hw.ContractError, 'QUERY_ID_OUTSIDE_176_SCOPE'):
            app.read_request('QUERY', 'POST', hw.TianYanPlatform.QUERY_EXP_PATH, {'query_ids': ids})
        self.assertEqual(len(self.fake.calls), calls)
        self.assertEqual(self.loaded_credentials, ['TIANYAN176_CONNECTION_KEY'])

    def test_scope_target_package_wrapper_and_instruction_bindings(self):
        for mutation in ({'allowed_targets':['tianyan176','tianyan-287']}, {'package_sha256':'0'*64},
                         {'wrapper_sha256':'0'*64}, {'user_instruction_sha256':'0'*64}):
            with self.subTest(mutation=mutation):
                hw.replace_json(self.scope_path, {**self.scope, **mutation})
                with self.assertRaises(hw.ContractError):
                    self.app()
        self.assertEqual(self.fake.calls, [])

    def test_scope_mutation_is_detected_by_existing_session(self):
        app = self.app()
        hw.replace_json(self.scope_path, {**self.scope, 'allowed_targets':['tianyan-287']})
        with self.assertRaisesRegex(hw.ContractError, 'FROZEN_SCOPE_CHANGED'):
            app.observe_target()
        self.assertEqual(self.fake.calls, [])

    def test_waiting_176_never_queries_pending_287(self):
        self.previous_287()
        self.fake.status['tianyan176'] = 1
        report = self.app().tick()
        self.assertEqual([r['target'] for r in report['outcomes']], ['tianyan176'])
        self.assertEqual(report['outcomes'][0]['state'], 'WAITING_DEVICE')
        self.assertEqual(self.fake.queried_ids, [])
        self.assertEqual(self.fake.submitted_targets, [])
        self.assertEqual(self.loaded_credentials, ['TIANYAN176_CONNECTION_KEY'])


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.clock = Clock()
        self.outcomes = []
        self.ticks = 0
        self.package = {'expires_at': (self.clock.now+timedelta(days=30)).isoformat(),
            'target_budgets': {t:{'max_circuits':1000} for t in ('tianyan176','tianyan-287')}}
        outer = self
        class FakeApp:
            def __init__(self, campaign, package, scope):
                self.root = outer.root / 'ledger'
                self.package = outer.package
                self.package_sha = 'a'*64
                self.scope_sha = 'b'*64
                self.scope = {'expires_at': outer.package['expires_at']}
            def tick(self):
                outer.ticks += 1
                result = outer.outcomes.pop(0)
                if isinstance(result, Exception):
                    raise result
                return result
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(watcher, 'Hardware176Recovery', FakeApp).start()
        mock.patch.object(watcher, 'utc', lambda: self.clock.now).start()
        mock.patch.object(watcher.time, 'monotonic', lambda: self.clock.elapsed).start()
        mock.patch.object(watcher.time, 'sleep', self.clock.sleep).start()
        mock.patch('builtins.print').start()

    def report(self, terminal=False):
        return {'inventory': {'targets': {'tianyan176': {'accepted':1000 if terminal else 0,
            'terminal_valid':1000 if terminal else 0, 'terminal_failed':0}}},
            'outcomes':[{'target':'tianyan176','state':'RECOVERED' if terminal else 'WAITING_DEVICE'}]}

    def test_completion_is_only_176_with_dual_target_original_package(self):
        self.outcomes=[self.report(True)]
        watcher.watch('campaign','package','scope',120,self.clock.now+timedelta(hours=1))
        result=hw.read_json(self.root/'watch_176_v1/completion.json')
        self.assertEqual(result['state'],'SCOPE_TERMINAL')
        self.assertEqual(result['active_targets'],['tianyan176'])
        self.assertEqual(self.ticks,1)
        self.assertEqual(self.clock.sleeps,[])
        self.assertFalse((self.root/'watch').exists())

    def test_transient_error_then_continuation_and_deadline(self):
        self.outcomes=[hw.ContractError('READ_INTERRUPTED'),self.report()]
        watcher.watch('campaign','package','scope',120,self.clock.now+timedelta(seconds=150))
        self.assertEqual(self.ticks,2)
        self.assertEqual(self.clock.sleeps,[120,30])
        self.assertEqual(hw.read_json(self.root/'watch_176_v1/status.json')['state'],'WATCH_WINDOW_COMPLETE')

    def test_deadline_respects_original_authorization(self):
        with self.assertRaisesRegex(ValueError,'WATCH_AUTHORIZATION_EXPIRY'):
            watcher.watch('campaign','package','scope',120,self.clock.now+timedelta(days=31))
        self.assertEqual(self.ticks,0)


if __name__ == '__main__':
    unittest.main()

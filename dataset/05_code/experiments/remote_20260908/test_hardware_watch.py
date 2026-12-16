"""Persistent observer lifecycle tests with fake time and isolated evidence files."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import hardware_watch as watcher
from hardware_recovery import ContractError, read_json
from cloud_sdk import measurement_order


class Clock:
    def __init__(self):
        self.now = datetime(2026, 9, 8, tzinfo=timezone.utc)
        self.elapsed = 0
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.elapsed += seconds
        self.now += timedelta(seconds=seconds)


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'hardware_package'
        self.root.mkdir()
        self.clock = Clock()
        self.package = {'expires_at': (self.clock.now+timedelta(days=30)).isoformat(),
                        'target_budgets': {t: {'max_circuits': 1000} for t in ('tianyan176', 'tianyan-287')}}
        self.outcomes = []
        self.ticks = 0
        outer = self

        class FakeApp:
            def __init__(self, campaign, package):
                self.root = outer.root / 'ledger'
                self.package = outer.package
                self.package_sha = 'a'*64

            def tick(self):
                outer.ticks += 1
                value = outer.outcomes.pop(0)
                if isinstance(value, Exception):
                    raise value
                return value

        self.addCleanup(mock.patch.stopall)
        mock.patch.object(watcher, 'HardwareRecovery', FakeApp).start()
        mock.patch.object(watcher, 'utc', lambda: self.clock.now).start()
        mock.patch.object(watcher.time, 'monotonic', lambda: self.clock.elapsed).start()
        mock.patch.object(watcher.time, 'sleep', self.clock.sleep).start()
        mock.patch('builtins.print').start()

    def report(self, terminal=False, targets=('tianyan176', 'tianyan-287')):
        return {'inventory': {'targets': {target: {'prepared': 1000 if terminal else 0,
                    'accepted': 1000 if terminal else 0, 'terminal_valid': 995 if terminal else 0,
                    'terminal_failed': 5 if terminal else 0} for target in targets},
                    'read_requests_reserved': self.ticks},
                'outcomes': [{'target': t, 'state': 'RECOVERED' if terminal else 'WAITING_DEVICE'} for t in targets]}

    def test_transient_observation_error_continues_to_next_tick(self):
        self.outcomes = [ContractError('READ_INTERRUPTED'), self.report(terminal=True)]
        watcher.watch('campaign.json', 'package.json', 120, self.clock.now+timedelta(hours=1))
        self.assertEqual(self.ticks, 2)
        self.assertEqual(self.clock.sleeps, [120])
        self.assertEqual(read_json(self.root / 'watch/status.json')['state'], 'CAMPAIGN_TERMINAL')
        self.assertTrue((self.root / 'watch/completion.json').exists())
        self.assertFalse((self.root / 'watch/expiry.json').exists())

    def test_deadline_caps_sleep_and_exits_without_extra_tick(self):
        self.outcomes = [self.report(), self.report()]
        watcher.watch('campaign.json', 'package.json', 120, self.clock.now+timedelta(seconds=150))
        self.assertEqual(self.ticks, 2)
        self.assertEqual(self.clock.sleeps, [120, 30])
        self.assertEqual(read_json(self.root / 'watch/expiry.json')['tick_count'], 2)
        self.assertEqual(read_json(self.root / 'watch/status.json')['state'], 'WATCH_WINDOW_COMPLETE')
        self.assertFalse((self.root / 'watch/completion.json').exists())

    def test_all_targets_terminal_exit_immediately(self):
        self.outcomes = [self.report(terminal=True)]
        watcher.watch('campaign.json', 'package.json', 120, self.clock.now+timedelta(hours=1))
        self.assertEqual(self.ticks, 1)
        self.assertEqual(self.clock.sleeps, [])
        record = read_json(self.root / 'watch/completion.json')
        self.assertEqual(record['state'], 'CAMPAIGN_TERMINAL')
        self.assertEqual(set(record['inventory']['targets']), set(self.package['target_budgets']))

    def test_missing_target_cannot_claim_campaign_completion(self):
        self.outcomes = [self.report(terminal=True, targets=('tianyan176',)), self.report(terminal=True)]
        watcher.watch('campaign.json', 'package.json', 120, self.clock.now+timedelta(hours=1))
        self.assertEqual(self.ticks, 2)
        self.assertEqual(self.clock.sleeps, [120])

    def test_watch_deadline_cannot_exceed_authorization(self):
        with self.assertRaisesRegex(ValueError, 'WATCH_AUTHORIZATION_EXPIRY'):
            watcher.watch('campaign.json', 'package.json', 120, self.clock.now+timedelta(days=31))
        self.assertEqual(self.ticks, 0)

    def test_six_high_physical_labels_use_count_limit(self):
        labels = [10, 19, 31, 55, 104, 176]
        qcis = 'H Q104\n' + ''.join(f'M Q{q}\n' for q in labels)
        self.assertEqual(measurement_order(qcis, 6), labels)
        with self.assertRaisesRegex(ContractError, 'QUBIT_LIMIT_OR_MEASUREMENT'):
            measurement_order(qcis+'M Q177\n', 6)


if __name__ == '__main__':
    unittest.main()

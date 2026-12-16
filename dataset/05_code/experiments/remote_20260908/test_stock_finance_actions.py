"""Corporate share quantities, causal pending exits, inherited choices and budgets."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import stock_finance as base
import stock_finance_actions as a
from research_common import digest, write_json


def event():
    return {'schema_version': 'qf.corporate-action-events.v1', 'data_epoch': 'fixture-actions-v2',
        'parent_data_manifest_sha256': 'parent', 'events': [{
            'event_id': 'fixture_exchange', 'event_type': 'SHARE_EXCHANGE',
            'source_asset': '600837.SH', 'target_asset': '601211.SH',
            'ratio_numerator': 62, 'ratio_denominator': 100, 'record_date': '20250303',
            'delisting_date': '20250304', 'registration_completed_date': '20250313',
            'announcement_date': '20250314', 'known_by': '20250314_CLOSE',
            'effective_open_date': '20250317', 'conversion_availability': 'NEW_A_SHARES_LISTING_OPEN',
            'holdings_basis': 'ORDINARY_UNRESTRICTED_A_SHARES',
            'fractional_share_policy': 'CONTINUOUS_FRACTIONAL_RESEARCH_POSITION'}]}


def market():
    dates = ['20250204', '20250205', '20250303', '20250304', '20250313', '20250314', '20250317', '20250318', '20250319']
    prices = np.array([[10., 2., 5.]] * len(dates))
    prices[2:, 0] = np.nan
    factors = np.array([[2., 5., 1.]] * len(dates))
    factors[3:, 0] = 99.  # A later factor cannot change the record-date share basis.
    return base.prepare_market({'dates': np.array(dates), 'assets': np.array(['600837.SH', '601211.SH', 'OTHER']),
        'open': prices, 'close': prices.copy(), 'adj_factor': factors,
        'vol': np.ones_like(prices) * 1000, 'up_limit': np.array([[11., 3., 6.]] * len(dates)),
        'down_limit': np.array([[9., 1., 4.]] * len(dates))})


class ActionTests(unittest.TestCase):
    def test_exact_quantity_chain_merge_and_pending(self):
        m = market()
        actions = a.CorporateActions(event(), m)
        positions, cash, pending, rows = actions.apply_open(6, {0: .03, 1: .04}, .5, {0: 2, 1: 4})
        added = .03 * 2 * .62 / 5
        self.assertNotIn(0, positions)
        self.assertAlmostEqual(positions[1], .04 + added)
        self.assertEqual(cash, .5)
        self.assertEqual(pending, {1: 2})
        self.assertEqual(rows[0]['source_factor_date'], '20250303')
        self.assertEqual(rows[0]['conversion_cost'], 0)
        self.assertAlmostEqual(rows[0]['conversion_revaluation_value'], added * 10 - .03 * 20)
        second = actions.apply_open(6, positions, cash, pending)
        self.assertEqual(second, (positions, cash, pending, []))

    def test_signal_exclusion_precedes_open_bar_and_is_information_causal(self):
        m = market()
        actions = a.CorporateActions(event(), m)
        pending, _ = actions.pending_for_signal(4, {0: .03, 1: .04}, {0: 2})
        self.assertNotIn(1, pending)  # 03-13, before the known-by close.
        visible, _ = actions.pending_for_signal(5, {0: .03, 1: .04}, {0: 2})
        self.assertEqual(visible[1], 2)
        m['vol'][6, 1] = 0
        m['open'][6, 1] = np.nan
        self.assertEqual(actions.pending_for_signal(5, {0: .03, 1: .04}, {0: 2})[0], visible)

    def test_conversion_occurs_on_seventeenth_not_fourteenth(self):
        m = market()
        actions = a.CorporateActions(event(), m)
        self.assertEqual(actions.apply_open(5, {0: .03}, .5, {0: 2}), ({0: .03}, .5, {0: 2}, []))
        self.assertEqual(actions.apply_open(6, {0: .03}, .5, {0: 2})[3][0]['status'], 'CONVERTED')

    def test_merged_security_full_exit_and_real_trade_fee(self):
        m = market()
        actions = a.CorporateActions(event(), m)
        positions, cash, pending, row = a.execute_event_open(actions, m, 6, {0: .03, 1: .04}, .5, [1], {0: 2}, .001, 5)
        value = (.04 + .03 * 2 * .62 / 5) * 10
        self.assertFalse(positions)
        self.assertFalse(pending)
        self.assertAlmostEqual(cash, .5 + value * .999)
        self.assertAlmostEqual(row['cost'], value * .001)
        self.assertEqual(len(row['trades']), 1)
        self.assertEqual(row['trades'][0]['asset_index'], 1)

    def test_blocked_merged_target_retains_one_slot_and_earliest_pending(self):
        m = market()
        m['vol'][6, 1] = 0
        positions, cash, pending, row = a.execute_event_open(a.CorporateActions(event(), m), m, 6,
            {0: .01, 1: .04}, .5, [2], {0: 2, 1: 4}, .001, 2)
        self.assertEqual(pending, {1: 2})
        self.assertEqual(set(positions), {1, 2})
        self.assertEqual(row['locked_names'], [1])
        self.assertEqual(row['delayed_exits'][0]['first_failed_exit_index'], 2)
        self.assertGreaterEqual(cash, 0)
        self.assertAlmostEqual(sum(h['weight'] for h in row['holdings']) + row['cash_weight'], 1)

    def test_missing_available_factor_fails_before_unit_conversion(self):
        m = market()
        m['adj_factor'][6, 1] = np.nan
        positions = {0: .03}
        with self.assertRaisesRegex(ValueError, 'AVAILABLE_OPEN_TARGET'):
            a.CorporateActions(event(), m).apply_open(6, positions, .5, {0: 2})
        self.assertEqual(positions, {0: .03})

    def test_no_source_position_and_late_entry_are_explicit(self):
        m = market()
        actions = a.CorporateActions(event(), m)
        result = actions.apply_open(6, {2: .1}, .5, {})
        self.assertEqual(result[3][0]['status'], 'SOURCE_POSITION_ABSENT')
        self.assertIn(0, actions.pending_for_signal(7, {}, {})[0])

    def test_full_path_cost_compounding_and_delayed_exit_resolves(self):
        m = market()
        def planner(index, positions, pending, nav, values):
            wanted = [0] if index == 0 else [1, 2]
            return {'priority_global': [q for q in wanted if q not in pending]}
        result = a.simulate_path(m, list(range(7)), planner, .001, event(), k=2)
        self.assertEqual(result['summary']['conversion_count'], 1)
        self.assertFalse(result['remaining_positions_after_observed_tail'])
        self.assertAlmostEqual(np.prod([1 + r['net_return'] for r in result['interval_records']]), result['summary']['terminal_nav'])
        self.assertAlmostEqual(sum(r['cost_value'] for r in result['interval_records']), result['summary']['primary_cost_value'])
        event_row = next(r for r in result['opening_records'] if r['date'] == '20250317')
        self.assertFalse(event_row['pending_exit_names'])
        self.assertLess(event_row['corporate_action_revaluation_value'], 0)
        self.assertNotIn(0, [h['asset_index'] for h in event_row['holdings']])

    def test_no_effect_before_event_matches_original_numeric_path(self):
        m = market()
        def planner(index, positions, pending, nav, values):
            return {'priority_global': [2]}
        original = base.simulate_path(m, [0, 1], planner, .001, k=2)
        revised = a.simulate_path(m, [0, 1], planner, .001, event(), k=2)
        np.testing.assert_array_equal(original['nav_path'], revised['nav_path'])
        for key in original['summary']:
            self.assertEqual(original['summary'][key], revised['summary'][key])

    def test_event_contract_rejects_future_known_by_or_bad_parent(self):
        doc = event()
        a.event_contract(doc, 'parent')
        with self.assertRaisesRegex(ValueError, 'DATA_PARENT'):
            a.event_contract(doc, 'other')
        doc['events'][0]['known_by'] = '20250318_CLOSE'
        with self.assertRaisesRegex(ValueError, 'CALENDAR_ORDER'):
            a.event_contract(doc, 'parent')

    def test_path_output_is_readable_by_frozen_statistical_loader(self):
        import stock_report
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy, stock, data, output = [root / p for p in ['legacy', 'stock', 'data', 'actions']]
            write_json(legacy / 'freeze.json', {'fixture': True})
            write_json(stock / 'freeze.json', {'fixture': True})
            write_json(data / 'manifest.json', {'fixture': True})
            write_json(legacy / 'partition.json', {'fixture': True})
            parent_selection = legacy / 'selection_E07.json'
            write_json(parent_selection, {'lambda': 10, 'block': {'length': 40}})
            events = event()
            events['parent_data_manifest_sha256'] = digest(data / 'manifest.json')
            write_json(root / 'events.json', events)
            j = {'job_id': 'ca_v2__fixture', 'group': 'E07', 'phase': 'test', 'method': 'full', 'seed': 1701,
                 'cost': .001, 'signal_indices': [0, 1], 'solver_jobs': 2, 'solver_cpu_cap': 1,
                 'overhead_cpu_seconds': 30, 'cpu_seconds_cap': 32, 'memory_mib_cap': 1024}
            doc = {'schema_version': a.SCHEMA, 'implementation': [], 'data_epoch': 'fixture-actions-v2',
                'task_id': 'fixture', 'campaign_id': 'fixture', 'source_commit': 'fixture', 'jobs': [j],
                'history_observations_min': 60, 'execution_mode': 'CLASSICAL_FROZEN_PREDICTIONS',
                'stock_freeze_sha256': digest(stock / 'freeze.json'), 'data_manifest_sha256': digest(data / 'manifest.json'),
                'legacy_finance_root': str(legacy), 'legacy_finance_freeze_sha256': digest(legacy / 'freeze.json'),
                'event_manifest_path': str(root / 'events.json'), 'event_manifest_sha256': digest(root / 'events.json'),
                'inherited_selections': {'E07': {'path': str(parent_selection), 'sha256': digest(parent_selection), 'lambda': 10, 'block_length': 40}},
                'reused_prediction_partition': {'path': str(legacy / 'partition.json'), 'sha256': digest(legacy / 'partition.json')}}
            write_json(output / 'freeze.json', doc)
            write_json(output / 'selection_E07.json', {'finance_freeze_sha256': digest(output / 'freeze.json'),
                'parent_selection_sha256': digest(parent_selection), 'lambda': 10, 'block': {'length': 40}})
            m = market()
            pred = {'date_indices': np.array([0, 1]), 'assets': np.array([m['assets'], m['assets']]),
                    'mu': np.array([[.01, .02, .03]] * 2)}
            graph = {'assets': m['assets'], 'asset_indices': np.arange(3), 'Sigma': np.eye(3) * .01,
                     'feature_valid': np.ones(3, bool), 'history_observations': np.ones(3, int) * 100}
            with patch.object(base, 'read_prediction', return_value=(pred, {'sha256': 'fixture'})), \
                 patch.object(base, 'load_finance_panels', return_value=m), \
                 patch.object(base, 'graph_lookup', return_value={0: {'sha256': 'day0'}, 1: {'sha256': 'day1'}}), \
                 patch.object(base, 'read_graph', return_value=graph), \
                 patch.object(base, 'solve', return_value=(np.array([0, 0, 1]), {'solver': 'FIXTURE'})):
                result = a.run_path(stock, data, output, j['job_id'])
            self.assertEqual(result['status'], 'COMPLETE')
            returned, records = stock_report.load_paths(output, 'E07', 'test')
            self.assertEqual(len(records), 1)
            self.assertEqual(returned['data_epoch'], 'fixture-actions-v2')
            self.assertEqual(records[0]['resource']['solver_jobs'], 2)
            self.assertEqual(records[0]['result']['event_manifest_sha256'], doc['event_manifest_sha256'])

    def test_legacy_actual_and_reserved_accounting(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy = root / 'finance_v1'
            legacy.mkdir()
            state = {'command': ['/python', '-B', '/snapshot/stock_finance.py', 'run-path',
                                 '--finance-root', str(legacy), '--job-id', 'old'],
                     'state': 'COMPLETED', 'finished_at': '2026-09-08', 'cpu_seconds': 8}
            write_json(root / 'jobs/sanitized/state.json', state)
            write_json(legacy / 'paths/old/resource_ledger.json', {'used': {'cpu_seconds': 5}})
            charges = a.legacy_budget(legacy, {'seeds': [], 'jobs': [
                {'job_id': 'old', 'group': 'E04', 'cpu_seconds_cap': 500},
                {'job_id': 'future', 'group': 'E04', 'cpu_seconds_cap': 400}]}, root / 'jobs')
            self.assertEqual(charges['E04'][0]['cpu_seconds_charged_or_reserved'], 8)
            self.assertEqual(charges['E04'][1]['cpu_seconds_charged_or_reserved'], 400)
            self.assertEqual(charges['E04'][1]['rule'], 'ORIGINAL_UNIT_CAP_RESERVED')

    def test_freeze_inherits_all_115_paths_and_same_selection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy, stock, data, out = [root / x for x in ['finance_v1', 'stock_v1', 'data', 'finance_actions_v2']]
            write_json(stock / 'freeze.json', {'fixture': True})
            write_json(data / 'manifest.json', {'dates': ['20230103', '20230104', '20250314', '20250317', '20250318', '20250319']})
            jobs, groups = [], {}
            for group, costs in [('E04', [0, .0005, .001, .002, .005]), ('E07', [.001])]:
                for method in base.METHODS[group]:
                    for seed in range(1701, 1706):
                        for cost in costs:
                            jobs.append({'job_id': f'{group}_{method}_{seed}_{cost}', 'group': group, 'phase': 'test',
                                'method': method, 'seed': seed, 'cost': cost, 'lambda': 'VALIDATION_SELECTED',
                                'signal_indices': [2, 3], 'solver_jobs': 2, 'solver_cpu_cap': 1,
                                'overhead_cpu_seconds': 2, 'cpu_seconds_cap': 4, 'memory_mib_cap': 1024})
                count = sum(j['group'] == group for j in jobs)
                groups[group] = {'total_cpu_seconds_cap': 172800, 'solver_contract': {'cost_levels': costs, 'final_jobs': 2 * count}}
            original = {'implementation': [], 'stock_freeze_sha256': digest(stock / 'freeze.json'),
                'data_manifest_sha256': digest(data / 'manifest.json'), 'development_indices': [0, 1],
                'data_epoch': 'original', 'seeds': list(range(1701, 1706)), 'jobs': jobs, 'groups': groups}
            write_json(legacy / 'freeze.json', original)
            oldsha = digest(legacy / 'freeze.json')
            for group in groups:
                write_json(legacy / ('selection_' + group + '.json'), {'finance_freeze_sha256': oldsha, 'lambda': 10, 'block': {'length': 40}})
            write_json(legacy / 'prediction_partitions/manifest.json', {'finance_freeze_sha256': oldsha})
            for seed in original['seeds']:
                write_json(legacy / 'risk_heads' / ('seed' + str(seed)) / 'manifest.json', {'finance_freeze_sha256': oldsha})
            ev = event()
            ev['parent_data_manifest_sha256'] = digest(data / 'manifest.json')
            write_json(root / 'events.json', ev)
            event_sha = digest(root / 'events.json')
            result = a.freeze(stock, data, legacy, root / 'events.json', root / 'jobs', out, event_sha)
            self.assertEqual(result['path_jobs'], 115)
            revised = json.loads((out / 'freeze.json').read_text())
            self.assertEqual(revised['data_epoch'], 'fixture-actions-v2')
            self.assertEqual({g: revised['groups'][g]['path_jobs'] for g in groups}, {'E04': 100, 'E07': 15})
            self.assertEqual(revised['groups']['E07']['solver_contract']['cpu_seconds_cap_per_job'], 1)
            self.assertTrue(all(j['job_id'].startswith('ca_v2__') for j in revised['jobs']))
            selected = json.loads((out / 'selection_E04.json').read_text())
            self.assertEqual(selected['lambda'], 10)
            self.assertEqual(selected['block']['length'], 40)
            self.assertEqual(digest(legacy / 'freeze.json'), oldsha)
            infeasible = {'E04': [{'cpu_seconds_charged_or_reserved': 200000}], 'E07': []}
            rejected = root / 'rejected'
            with patch.object(a, 'legacy_budget', return_value=infeasible):
                with self.assertRaisesRegex(ValueError, 'BUDGET_INFEASIBLE:E04'):
                    a.freeze(stock, data, legacy, root / 'events.json', root / 'jobs', rejected, event_sha)
            self.assertFalse(rejected.exists())
            with self.assertRaises(FileExistsError):
                a.freeze(stock, data, legacy, root / 'events.json', root / 'jobs', out, event_sha)


if __name__ == '__main__':
    unittest.main()

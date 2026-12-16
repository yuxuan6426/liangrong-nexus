"""Fixture-only checks for resource views, identities and cloud evidence accounting."""
import json
from pathlib import Path
import tempfile
import unittest

import campaign_resource_report as r


def put(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + '\n')
    return r.sha(path.read_bytes())


def ledger(root, name, cpu=2., **counters):
    used = {'cpu_seconds': cpu, **counters}
    return put(root, name, {'used': used, 'caps': {k: max(100., v) for k, v in used.items()},
                           'active': {}, 'phase_used': {'same_work': used},
                           'cpu_accounting': 'PROCESS_SELF_INCLUDING_THREADS_SINGLE_PROCESS_LEDGER'})


def job(root, name, script, args, cpu=5., state='COMPLETED'):
    value = {'job_id': name, 'command': ['/python', '-B', '/original/implementation/' + script, *args],
             'script_sha256': 'a' * 64, 'implementation_commit': 'b' * 40,
             'state': state, 'exit_code': 0 if state == 'COMPLETED' else 1,
             'cpu_seconds_cap': 100, 'memory_mib': 512, 'peak_observed_rss_bytes': 16 * 1048576}
    if cpu is not None:
        value['cpu_seconds'] = cpu
    return put(root, 'jobs/' + name + '/state.json', value)


def cloud_batch(root, package, state='COMPLETED', bid='sw_000', qid='2097013365101760513', saved=True):
    base = package + '/ledger/'
    package_sha, request_sha = 'd' * 64, 'e' * 64
    frozen = {'package_sha256': package_sha, 'request_sha256': request_sha,
              'batch': {'target': 'tianyan_sw', 'shots': 1024, 'circuits': [{'circuit_id': 'X0'}]}}
    frozen_sha = put(root, base + 'batches/' + bid + '.json', frozen)
    ids = [qid] if state in {'COMPLETED', 'PENDING', 'RESULT_INVALID'} else []
    row = {'state': state, 'target': 'tianyan_sw', 'circuit_count': 1, 'circuit_ids': ['X0'],
           'shots': 1024, 'freeze_sha256': frozen_sha, 'request_sha256': request_sha, 'query_ids': ids}
    if state != 'PREPARED':
        put(root, base + 'submit/' + bid + '.intent.json', {'request_sha256': request_sha, 'package_sha256': package_sha})
    if state not in {'PREPARED', 'NOT_SENT_RESOURCE_EXPIRED', 'SUBMIT_INTENT_DURABLE'}:
        rawsha = put(root, base + 'submit/' + bid + '.raw.json', {'code': 0})
        put(root, base + 'submit/' + bid + '.response.json', {'request_sha256': request_sha, 'response_sha256': rawsha})
    if ids:
        put(root, base + 'submit/' + bid + '.receipt.json', {'package_sha256': package_sha,
            'query_ids': ids, 'request_sha256': request_sha})
    result = {'query_id': qid, 'circuit_id': 'X0', 'shots': 1024,
              'measurement_order': [0, 1], 'bitstring_columns_left_to_right': [0, 1], 'counts': {'10': 1024}}
    if saved and ids:
        row['result_sha256'] = {qid: put(root, base + 'results/' + qid + '.json', result)}
    doc = {'schema_version': 'qf.cloud-sdk-ledger.v1', 'campaign_id': 'fixture',
           'package_sha256': package_sha, 'read_requests_reserved': 3,
           'batches': {bid: row}, 'query_ids': {q: {'batch_id': bid} for q in ids}}
    ledger_sha = put(root, base + 'ledger.json', doc)
    return base, doc, result, ledger_sha


class ResourceTests(unittest.TestCase):
    def test_two_cpu_views_and_summary_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            job(root, 'E05_example', 'quantum_search.py', ['run-unit', '--runs', '/original/quantum_units', '--job-id', 'e05_case'])
            ledger(root, 'quantum_units/e05_case/resource_ledger.json', shots=5376, analytic_evolutions=101)
            put(root, 'e05_summary.json', {'resources': {'unit_cpu_seconds': 2, 'shots': 5376}})
            ledger(root, 'e05_summary.json.budget/resource_ledger.json', cpu=.2)
            out = r.build_report(root, '/original')
            self.assertEqual(out['groups']['E05']['supervisor_cpu_seconds_including_imports_observed_sum'], 5)
            self.assertAlmostEqual(out['groups']['E05']['internal_counters_used_sum']['cpu_seconds'], 2.2)
            self.assertEqual(out['groups']['E05']['internal_counters_used_sum']['shots'], 5376)
            self.assertEqual(out['supervisor_jobs'][0]['execution_job_id'], 'e05_case')
            self.assertEqual(out['internal_records'][1]['supervisor_job_ids'], ['E05_example'])

    def test_original_canonical_finance_id_and_shared_cpu(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            key = 'E04_development_factor_s1701_l0.1_c001000'
            job(root, key.replace('.', '_'), 'stock_finance.py', ['run-path', '--finance-root', '/original/finance_v1', '--job-id', key])
            ledger(root, 'finance_v1/paths/' + key + '/resource_ledger.json', solver_jobs=100)
            job(root, 'partition', 'stock_finance.py', ['partition', '--finance-root', '/original/finance_v1'])
            ledger(root, 'finance_v1/prediction_partitions/resource_ledger.json')
            out = r.build_report(root, '/original')
            self.assertEqual(out['groups']['E04']['supervisor_job_count'], 1)
            self.assertEqual(out['groups']['E04_E07_SHARED']['supervisor_job_count'], 1)
            row = next(x for x in out['internal_records'] if '/paths/' in x['source']['path'])
            self.assertEqual(row['supervisor_job_ids'], [key.replace('.', '_')])

    def test_running_and_unknown_are_explicit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            job(root, 'running', 'run_e01.py', [], None, 'RUNNING')
            job(root, 'unclassified', 'new_module.py', [], 1)
            out = r.build_report(root, '/original')
            self.assertEqual(out['status'], 'PARTIAL_RUNNING_SNAPSHOT')
            self.assertEqual(out['totals']['supervisor_cpu_missing_job_ids'], ['running'])
            self.assertEqual(out['unknown_job_ids'], ['unclassified'])
            self.assertIsNone(next(x for x in out['supervisor_jobs'] if x['job_id'] == 'running')['cpu_seconds_including_imports'])

    def test_graph_worker_manifest_is_counted_once(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            job(root, 'graph', 'stock_task.py', ['build', '--output', '/original/stock_v1'], 13)
            put(root, 'stock_v1/graph_manifest.json', {'cpu_seconds': 10, 'records': [{'cpu_seconds': 5}, {'cpu_seconds': 5}]})
            put(root, 'stock_v1/graph_progress.json', {'cpu_seconds': 10})
            out = r.build_report(root, '/original')
            self.assertEqual(out['groups']['E03']['internal_counters_used_sum']['cpu_seconds'], 10)
            self.assertEqual(out['groups']['E03']['supervisor_cpu_seconds_including_imports_observed_sum'], 13)

    def test_failed_call_correction_does_not_recharge_reused_success(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old = 'tianyan176__qaoa_0062'
            sp = 'jobs/failed/state.json'
            sh = job(root, 'failed', 'quantum_preproduction.py', ['compile-unit', '--runs', '/original/target_units', '--job-id', old], 5.8, 'PROCESS_FAILED')
            lp = 'target_units/' + old + '/resource_ledger.json'
            lh = put(root, lp, {'used': {'cpu_seconds': .02, 'sdk_calls': 0}, 'caps': {'cpu_seconds': 30, 'sdk_calls': 1},
                               'active': {'compile': {'worst': {'cpu_seconds': 29, 'sdk_calls': 1}}}})
            ledger(root, 'target_units/previous_success/resource_ledger.json', cpu=1, sdk_calls=1)
            ledger(root, 'target_units_v2/v2__' + old + '/resource_ledger.json', cpu=1.5, sdk_calls=1)
            put(root, 'recovery_v2.json', {'schema_version': 'qf.preproduction-numeric-export-recovery.v2',
                'original_units': [{'job_id': old, 'state': 'PROCESS_FAILED', 'sdk_calls': 1,
                    'resource_path': '/original/' + lp, 'resource_sha256': lh,
                    'supervisor_path': '/original/' + sp, 'supervisor_sha256': sh}],
                'reused': [{'job_id': 'previous_success'}], 'jobs': [{'job_id': 'v2__' + old}],
                'original_target_cpu_seconds_charged': 99999, 'production_sdk_calls_expected': 3001})
            out = r.build_report(root, '/original')
            self.assertEqual(out['groups']['E07']['internal_counters_used_sum']['sdk_calls'], 2)
            self.assertEqual(out['groups']['E07']['internal_active_worst_reservations_sum']['sdk_calls'], 1)
            self.assertEqual(out['failed_validation_call_corrections'][0]['additional_consumed_sdk_calls'], 1)
            self.assertAlmostEqual(out['groups']['E07']['internal_counters_used_sum']['cpu_seconds'], 2.52)
            self.assertEqual(out['preproduction_reconciliation']['evidence_accounted_production_sdk_calls'], 3)

    def test_cloud_submission_acceptance_and_terminal_axes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for i, state in enumerate(['COMPLETED', 'PREPARED', 'NOT_SENT_RESOURCE_EXPIRED',
                                       'UNKNOWN_SUBMIT_OUTCOME', 'SUBMIT_INTENT_DURABLE']):
                cloud_batch(root, 'package' + str(i), state)
            out = r.build_report(root)
            total = out['cloud']['totals']
            self.assertEqual(total['reserved_shots_all_prepared_batches'], 5 * 1024)
            self.assertEqual(total['observed_write_requests_lower_bound'], 2)
            self.assertEqual(total['possible_write_requests_upper_bound'], 3)
            self.assertEqual(total['accepted_unique_query_id_count'], 1)
            self.assertEqual(total['validated_terminal_unique_shots'], 1024)
            self.assertEqual(total['unknown_submission_retained_shots'], 2048)

    def test_duplicate_query_id_is_counted_once_and_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cloud_batch(root, 'a')
            cloud_batch(root, 'b')
            out = r.build_report(root)
            self.assertEqual(out['cloud']['totals']['validated_terminal_unique_shots'], 1024)
            self.assertTrue(any(x['code'] == 'QUERY_ID_REUSED_ACROSS_RECEIPTS' for x in out['issues']))

    def test_read_only_corrected_result_preserves_original_sticky_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base, doc, result, parent_sha = cloud_batch(root, 'package', 'RESULT_INVALID', saved=False)
            rawpath = base + 'reads/000006.raw.json'
            rawsha = put(root, rawpath, {'data': {'fixture': 'provider response'}})
            correction = {'batch_id': 'sw_000', 'original_ledger_state': 'RESULT_INVALID',
                          'prepared_sha256': doc['batches']['sw_000']['freeze_sha256'],
                          'request_sha256': doc['batches']['sw_000']['request_sha256'],
                          'raw_path': '/original/' + rawpath, 'raw_response_sha256': rawsha,
                          'results': {result['query_id']: result}}
            cs = put(root, 'sdk_reference/parsed_existing_v2/sw_000.json', correction)
            put(root, 'sdk_reference/parsed_existing_v2/inspection.json', {'network_calls': 0,
                'original_ledger_modified': False, 'parent_ledger_sha256': parent_sha,
                'records': [{'path': 'sw_000.json', 'sha256': cs}]})
            before = (root / base / 'ledger.json').read_bytes()
            out = r.build_report(root, '/original')
            self.assertEqual(out['cloud']['totals']['validated_terminal_unique_shots'], 1024)
            self.assertEqual(out['cloud']['batches'][0]['original_state'], 'RESULT_INVALID')
            self.assertTrue(out['cloud']['batches'][0]['sticky_state_preserved'])
            self.assertEqual(before, (root / base / 'ledger.json').read_bytes())

    def test_invalid_counts_retain_reservation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base, doc, result, _ = cloud_batch(root, 'package')
            qid = result['query_id']
            result['counts']['10'] = 1023
            doc['batches']['sw_000']['result_sha256'][qid] = put(root, base + 'results/' + qid + '.json', result)
            put(root, base + 'ledger.json', doc)
            out = r.build_report(root)
            self.assertEqual(out['cloud']['totals']['validated_terminal_unique_shots'], 0)
            self.assertEqual(out['cloud']['totals']['invalid_evidence_retained_shots'], 1024)
            self.assertEqual(out['cloud']['totals']['observed_write_requests_lower_bound'], 1)
            self.assertEqual(out['status'], 'REQUIRES_REVIEW')

    def test_scope_rebase_and_immutable_output(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'source'
            root.mkdir()
            put(root, 'data/raw/resource_ledger.json', {'should': 'not be read'})
            (root / '.env').write_text('never-read')
            (root / 'linked').symlink_to(root / 'data', target_is_directory=True)
            sources = r.Sources(root, '/original')
            with self.assertRaisesRegex(ValueError, 'OUTSIDE'):
                sources.local('/elsewhere/record.json')
            with self.assertRaisesRegex(ValueError, 'SYMLINK'):
                sources.local('linked/raw/resource_ledger.json')
            with self.assertRaisesRegex(ValueError, 'FORBIDDEN'):
                sources.local('.env')
            report = r.build_report(root)
            self.assertFalse(report['source_files'])
            target = Path(td) / 'reports/report.json'
            r.write_report(target, report)
            with self.assertRaises(FileExistsError):
                r.write_report(target, report)
            with self.assertRaisesRegex(ValueError, 'DEDICATED'):
                r.write_report(root / 'state.json', report)

    def test_terminal_hash_mismatch_keeps_write_and_budget(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base, _, result, _ = cloud_batch(root, 'package')
            put(root, base + 'results/' + result['query_id'] + '.json', {'changed': True})
            out = r.build_report(root)
            totals = out['cloud']['totals']
            self.assertEqual(totals['observed_write_requests_lower_bound'], 1)
            self.assertEqual(totals['validated_terminal_unique_shots'], 0)
            self.assertEqual(totals['invalid_evidence_retained_shots'], 1024)

    def test_declared_caps_and_unmatched_import_accounting(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            job(root, 'recovery_freeze', 'quantum_preproduction_recovery.py',
                ['freeze', '--out', '/original/recovery_v2.json'], 101)
            ledger(root, 'recovery_v2.json.budget/resource_ledger.json', cpu=.5)
            out = r.build_report(root, '/original')
            self.assertEqual(out['groups']['E07']['internal_counters_used_sum']['cpu_seconds'], .5)
            self.assertEqual(out['groups']['E07']['supervisor_cpu_seconds_including_imports_observed_sum'], 101)
            self.assertTrue(any(x['code'] == 'SUPERVISOR_CPU_CAP_EXCEEDED' for x in out['issues']))

    def test_corporate_action_paths_statistics_and_shared_preparation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            output = '/original/finance_actions_v2'
            job(root, 'actions_freeze', 'stock_finance_actions.py', ['freeze', '--output', output], 3)
            ledger(root, 'finance_actions_v2/preparation_budget/resource_ledger.json', cpu=.5)
            # A freeze repeats the two conservative 500-second group planning
            # allocations. These are not measured process work in this report.
            put(root, 'finance_actions_v2/freeze.json', {'groups': {
                'E04': {'new_preparation_cpu_seconds_reserved': 500},
                'E07': {'new_preparation_cpu_seconds_reserved': 500}}})
            for group in ['E04', 'E07']:
                key = 'ca_v2__' + group + '_test_factor_s1701_lselected_c001000'
                job(root, key, 'stock_finance_actions.py', ['run-path', '--finance-root', output, '--job-id', key], 8)
                ledger(root, 'finance_actions_v2/paths/' + key + '/resource_ledger.json', cpu=5, solver_jobs=485)
                job(root, 'actions_report_' + group, 'stock_report.py', ['report-finance', '--finance-root', output, '--group', group], 4)
                ledger(root, 'finance_actions_v2/report_' + group + '.budget/resource_ledger.json', cpu=2)
            out = r.build_report(root, '/original')
            self.assertFalse(out['unknown_job_ids'])
            self.assertFalse(out['unknown_internal_sources'])
            for group in ['E04', 'E07']:
                self.assertEqual(out['groups'][group]['supervisor_cpu_seconds_including_imports_observed_sum'], 12)
                self.assertEqual(out['groups'][group]['internal_counters_used_sum']['cpu_seconds'], 7)
                self.assertEqual(out['groups'][group]['internal_counters_used_sum']['solver_jobs'], 485)
                self.assertFalse(out['groups'][group]['unlinked_internal_sources'])
                self.assertIn(group + '_FINANCE_ACTIONS_V2', out['groups'][group]['components'])
                self.assertIn(group + '_STATISTICS_ACTIONS_V2', out['groups'][group]['components'])
            shared = out['groups']['E04_E07_SHARED']
            self.assertEqual(shared['supervisor_cpu_seconds_including_imports_observed_sum'], 3)
            self.assertEqual(shared['internal_counters_used_sum']['cpu_seconds'], .5)
            self.assertEqual(out['totals']['supervisor_cpu_seconds_including_imports_observed_sum'], 27)
            self.assertEqual(out['totals']['internal_counters_used_sum']['cpu_seconds'], 14.5)

    def test_unlinked_corporate_action_ledgers_keep_correct_groups(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ledger(root, 'finance_actions_v2/preparation_budget/resource_ledger.json', cpu=.5)
            ledger(root, 'finance_actions_v2/paths/ca_v2__E04_test_fixture/resource_ledger.json', cpu=5)
            ledger(root, 'finance_actions_v2/report_E07.budget/resource_ledger.json', cpu=2)
            out = r.build_report(root)
            self.assertFalse(out['unknown_internal_sources'])
            self.assertEqual(out['groups']['E04']['internal_counters_used_sum']['cpu_seconds'], 5)
            self.assertEqual(out['groups']['E07']['internal_counters_used_sum']['cpu_seconds'], 2)
            self.assertEqual(out['groups']['E04_E07_SHARED']['internal_counters_used_sum']['cpu_seconds'], .5)
            self.assertEqual(len(out['totals']['unlinked_internal_sources']), 3)

    def test_materialization_and_failed_import_keep_disjoint_actual_charges(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            job(root, 'hardware_qcis_materialization_v1', 'materialize_hardware_package.py',
                ['--root', '/original', '--output', '/original/hardware_preproduction_v2'], .817379)
            for key, cpu, state in [('preproduction_recovery_freeze_v2', 4.792881, 'PROCESS_FAILED'),
                                    ('preproduction_recovery_freeze_v2_runtime1', 5.37485, 'COMPLETED')]:
                job(root, key, 'quantum_preproduction_recovery.py', ['freeze', '--out', '/original/recovery_v2.json'], cpu, state)
            ledger(root, 'recovery_v2.json.budget/resource_ledger.json', cpu=.3)
            out = r.build_report(root, '/original')
            self.assertFalse(out['unknown_job_ids'])
            self.assertEqual(out['groups']['E07']['terminal_states'], {'COMPLETED': 2, 'PROCESS_FAILED': 1})
            self.assertAlmostEqual(out['groups']['E07']['supervisor_cpu_seconds_including_imports_observed_sum'], .817379 + 4.792881 + 5.37485)
            self.assertEqual(out['groups']['E07']['internal_counters_used_sum']['cpu_seconds'], .3)
            self.assertAlmostEqual(out['preproduction_reconciliation']['supervisor_cpu_seconds_including_imports_observed_sum'], .817379 + 4.792881 + 5.37485)
            self.assertTrue(any(i['code'] == 'INTERNAL_LEDGER_LINKS_MULTIPLE_SUPERVISORS' for i in out['issues']))


if __name__ == '__main__':
    unittest.main()

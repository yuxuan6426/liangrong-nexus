"""Software 2.1.0 public parameter and actual-calculation observation acceptance."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
import pandas as pd
import pytest
from qf_algorithm import RunConfig, run_pipeline, run_topic
from qf_algorithm import api, quantum
from qf_algorithm.legacy import quantum_search as frozen_quantum
from qf_algorithm.legacy.bridge import objective, qubo, ising

ROOT = Path(__file__).resolve().parents[4]
ACCEPTANCE = ROOT / '90_checks/competition_v2/software/acceptance_20260909T050032Z'


@pytest.fixture(scope='module')
def instance():
    return json.loads((ROOT / '04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/quantum_freeze.json').read_text())['instances'][0]


@pytest.mark.parametrize('risk_lambda', [0, .1, 1, 10])
@pytest.mark.parametrize('cost', [0, .001, .005])
def test_all64_direct_qubo_ising(instance, risk_lambda, cost):
    current = dict(instance, **{'lambda': risk_lambda, 'cost': cost})
    _, values, penalized, optimum, penalty = quantum.energies(current)
    mu, sigma, previous = map(np.asarray, [current['mu'], current['sigma'], current['previous']])
    direct = np.array([objective(x, mu, sigma, 3, risk_lambda, cost, previous) for x in quantum.BIT_MATRIX])
    np.testing.assert_allclose(values, direct, atol=1e-14, rtol=1e-12)
    q, offset = qubo(mu, sigma, 3, risk_lambda, cost, previous, penalty)
    h, j, shift = ising(q, offset)
    x, z = quantum.BIT_MATRIX, 1-2*quantum.BIT_MATRIX
    np.testing.assert_allclose(np.einsum('bi,ij,bj->b', x, q, x)+offset, penalized, atol=1e-14)
    np.testing.assert_allclose(z@h+np.einsum('bi,ij,bj->b', z, j, z)+shift, penalized, atol=1e-14)
    assert optimum == min(values[quantum.FEASIBLE])


def test_defaults_frozen_kernel_six_candidate_parity(instance):
    for new, previous in zip(quantum.energies(instance), frozen_quantum.energies(instance)):
        np.testing.assert_array_equal(new, previous)
    _, values, penalized, optimum, _ = quantum.energies(instance)
    for candidate in quantum.candidate_catalog()[:6]:
        qcis = quantum.qaoa_qcis(instance, candidate, [.6, .25])
        original = frozen_quantum.qaoa_qcis(instance, candidate, [.6, .25])
        assert qcis == original
        _, ideal = quantum.sdk_probabilities(qcis)
        _, previous = frozen_quantum.sdk_probabilities(original)
        np.testing.assert_array_equal(ideal, previous)
        noisy = quantum.noisy_probabilities(qcis, quantum.noise_catalog()[1])
        old_noisy = frozen_quantum.noisy_probabilities(original, frozen_quantum.noise_catalog()[1])
        np.testing.assert_array_equal(noisy, old_noisy)
        counts = np.random.default_rng(37).multinomial(128, noisy)
        old_counts = np.random.default_rng(37).multinomial(128, old_noisy)
        np.testing.assert_array_equal(counts, old_counts)
        mapping = {f'{i:06b}': int(n) for i, n in enumerate(counts)}
        assert quantum.count_metrics(mapping, values, penalized, optimum) == frozen_quantum.count_metrics(mapping, values, penalized, optimum)


def test_gamma_beta_physical_effect_and_unbounded_internal_angles(instance):
    one, two = quantum.candidate_catalog()[0], quantum.candidate_catalog()[10]
    def probabilities(candidate, angles):
        return quantum.sdk_probabilities(quantum.qaoa_qcis(instance, candidate, angles))[1]
    p = probabilities(one, [.6, .25])
    assert quantum.qaoa_qcis(instance, one, [.6, .25]) != quantum.qaoa_qcis(instance, one, [1.2, .25])
    assert np.max(abs(p-probabilities(one, [1.2, .25]))) < 1e-12
    assert np.max(abs(p-probabilities(one, [.6, .8]))) > .01
    assert np.max(abs(probabilities(two, [.6, .25, .6, .25])-probabilities(two, [.6, .25, 1.2, .25]))) > 1e-5
    assert np.isclose(probabilities(one, [8, -7]).sum(), 1)


@pytest.mark.parametrize('name', ['risk_lambda', 'cost', 'qaoa_gamma', 'qaoa_beta'])
@pytest.mark.parametrize('bad', [True, False, float('nan'), float('inf'), -float('inf'), '1', None])
def test_finite_real_validation(name, bad):
    with pytest.raises(ValueError, match='CONFIG_'):
        RunConfig.from_mapping({name: bad})


@pytest.mark.parametrize('name,bad', [('risk_lambda', -.01), ('risk_lambda', 100.01), ('cost', -.001), ('cost', .01001),
                                    ('qaoa_gamma', -np.pi-.01), ('qaoa_gamma', np.pi+.01),
                                    ('qaoa_beta', -np.pi-.01), ('qaoa_beta', np.pi+.01),
                                    ('qaoa_mode', True), ('qaoa_mode', 'sample')])
def test_public_parameter_ranges(name, bad):
    with pytest.raises(ValueError, match='CONFIG_'):
        RunConfig.from_mapping({name: bad})


def test_existing_config_and_valid_boundaries():
    old = RunConfig.from_mapping({'schemaVersion': 'qf.run-config.v2', 'shots': 128})
    assert (old.risk_lambda, old.cost, old.qaoa_gamma, old.qaoa_beta, old.qaoa_mode) == (1., .001, .6, .25, 'optimize')
    RunConfig(risk_lambda=100, cost=.01, qaoa_gamma=-np.pi, qaoa_beta=np.pi, qaoa_mode='fixed').validate()


@pytest.mark.parametrize('topic,mode,kwargs', [
    ('data', 'compute', {'risk_lambda': .1}), ('risk', 'compute', {'cost': .001}),
    ('results', 'compute', {'qaoa_beta': .25}), ('bridge', 'compute', {'qaoa_gamma': .6}),
    ('bridge', 'compute', {'qaoa_mode': 'fixed'}), ('qaoa', 'review', {'qaoa_mode': 'fixed'}),
    ('bridge', 'review', {'risk_lambda': 1.}), ('qas', 'review', {'cost': 0})])
def test_compute_only_parameters_are_explicit(topic, mode, kwargs):
    with pytest.raises(ValueError, match='PARAMETERS_NOT_APPLICABLE'):
        run_topic(topic, mode, **kwargs)


def test_optimizer_trace_records_actual_evaluations(instance):
    _, _, penalized, _, _ = quantum.energies(instance)
    candidate = quantum.candidate_catalog()[0]
    for mode in ['fixed', 'optimize']:
        _, ideal, trace = quantum.evaluate_candidate(instance, candidate, penalized, .9, -.2, mode)
        assert trace['nfev'] == len(trace['evaluations'])
        assert trace['nfev'] == (18 if mode == 'optimize' else 0)
        assert trace['objective'] == pytest.approx(float(ideal@penalized), abs=1e-12)
        assert trace['initial_parameters'] == [.9, -.2]
        if mode == 'optimize':
            assert [r['evaluation'] for r in trace['evaluations']] == list(range(1, 19))
            assert trace['status'] is not None and trace['message']


def test_topic_default_and_nondefault_cli(tmp_path, instance):
    bundle = run_topic('qaoa', data_root=ROOT, output_dir=tmp_path, run_id='topic_default', shots=128)
    current = json.loads((bundle.output_dir / 'result.json').read_text())
    assert current['configuration']['risk_lambda'] == .1
    assert current['configuration']['cost'] == .001
    assert bundle.summary['qaoa_mode'] == 'fixed' and len(bundle.table('distribution')) == 64
    _, old_values, _, _, _ = frozen_quantum.energies(instance)
    old_qcis = frozen_quantum.qaoa_qcis(instance, frozen_quantum.candidate_catalog()[0], [.6, .25])
    assert (bundle.output_dir / 'qas_00.qcis').read_text() == old_qcis
    _, old_probabilities = frozen_quantum.sdk_probabilities(old_qcis)
    np.testing.assert_allclose(bundle.table('distribution').probability, old_probabilities, atol=1e-15)
    np.testing.assert_allclose(bundle.table('distribution').objective, old_values, atol=1e-15)
    assert api._load_bundle(bundle.output_dir).summary == bundle.summary
    assert run_topic('qaoa', data_root=ROOT, output_dir=tmp_path, run_id='topic_default', shots=128).summary == bundle.summary
    with pytest.raises(FileExistsError):
        run_topic('qaoa', data_root=ROOT, output_dir=tmp_path, run_id='topic_default', shots=128, risk_lambda=1)
    process = subprocess.run([sys.executable, '-m', 'qf_algorithm', 'demo', '--topic', 'qaoa',
        '--data-root', str(ROOT), '--output-dir', str(tmp_path), '--run-id', 'topic_cli', '--shots', '128',
        '--risk-lambda', '10', '--cost', '.005', '--qaoa-gamma', '.9', '--qaoa-beta', '-.2', '--qaoa-mode', 'optimize'],
        capture_output=True, text=True, check=True)
    cli = json.loads(process.stdout)
    assert cli['summary']['risk_lambda'] == 10 and cli['summary']['cost'] == .005
    traced = json.loads((Path(cli['output_dir']) / 'optimization_trace.json').read_text())
    assert traced['candidates'][0]['nfev'] == 18


def test_pipeline_default_saved_values_and_observations(tmp_path):
    result = run_pipeline(output_dir=tmp_path, run_id='pipeline_default', shots=128)
    out = Path(result['output_dir'])
    previous = ACCEPTANCE / 'methods/installed_1'
    previous_result = json.loads((previous / 'result.json').read_text())
    for key, value in previous_result['summary'].items():
        if key != 'classical':
            assert result['summary'][key] == value
    new_records = json.loads((out / 'quantum_results.json').read_text())
    for new, old in zip(new_records, json.loads((previous / 'quantum_results.json').read_text())):
        for key, value in old.items():
            assert new[key] == value
    for i in range(6):
        assert (out / f'qas_{i:02d}.qcis').read_bytes() == (previous / f'qas_{i:02d}.qcis').read_bytes()
    with np.load(out / 'feature_trace.npz') as f:
        n = len(f['train_indices'])
        np.testing.assert_allclose(f['train_mean'], f['aggregated_features'][:n].mean((0, 1)))
        np.testing.assert_allclose(f['train_scale'], np.maximum(f['aggregated_features'][:n].std((0, 1)), 1e-8))
        np.testing.assert_allclose(f['angles'], np.clip((f['aggregated_features']-f['train_mean'])/f['train_scale'], -3, 3)*np.pi/3)
        np.testing.assert_array_equal(f['all_indices'], np.r_[f['train_indices'], f['evaluation_indices']])
    with np.load(out / 'quantum_probabilities.npz') as p:
        assert p['ideal'].shape == p['noisy'].shape == (6, 64)
        assert p['candidate_names'].tolist() == [r['candidate'] for r in new_records]
        np.testing.assert_allclose(p['ideal'].sum(1), 1, atol=1e-12)
        np.testing.assert_allclose(p['noisy'].sum(1), 1, atol=1e-12)
    traces = json.loads((out / 'optimization_trace.json').read_text())['candidates']
    assert all(t['nfev'] == len(t['evaluations']) == r['optimizer_evaluations'] == 18 for t, r in zip(traces, new_records))
    audit = pd.read_csv(out / 'candidate_audit.csv')
    assert audit.split.tolist() == ['train']*4+['heldout']*2
    assert sorted(audit['rank']) == list(range(1, 7)) and audit.selected.sum() == 5
    assert audit.sort_values('rank').candidate[:5].tolist() == result['summary']['selected_candidates']
    solution = json.loads((out / 'portfolio_solution.json').read_text())
    assert solution['exhaustive_basket'] == result['summary']['exact_basket']
    assert solution['exhaustive_components']['objective'] == result['summary']['exact_objective']
    assert solution['chosen_components']['objective'] == pytest.approx(result['summary']['classical']['objective'])
    assert 'quantum.py' in result['implementation']


def test_pipeline_nondefault_cli_and_config(tmp_path):
    config = tmp_path / 'run-config.json'
    config.write_text(json.dumps({'schemaVersion': 'qf.run-config.v2', 'risk_lambda': .1, 'cost': 0,
                                 'qaoa_gamma': .9, 'qaoa_beta': -.2, 'qaoa_mode': 'fixed', 'epochs': 2, 'shots': 64}))
    process = subprocess.run([sys.executable, '-m', 'qf_algorithm', 'run', '--config', str(config),
        '--output-dir', str(tmp_path), '--run-id', 'pipeline_cli', '--risk-lambda', '10', '--cost', '.005'],
        capture_output=True, text=True, check=True)
    cli = json.loads(process.stdout)
    out = Path(cli['output_dir'])
    result = json.loads((out / 'result.json').read_text())
    instance = json.loads((out / 'bridge_instance.json').read_text())
    assert instance['lambda'] == result['configuration']['risk_lambda'] == 10
    assert instance['cost'] == result['configuration']['cost'] == .005
    request = json.loads((out / 'candidate_request.json').read_text())
    assert request['configuration']['qaoa_mode'] == 'fixed'
    assert request['implementation_sha256'] == result['configuration']['implementation_sha256']
    assert all(r['parameters'] == [.9, -.2] and r['optimizer_evaluations'] == 0 for r in json.loads((out / 'quantum_results.json').read_text()))
    _, values, penalized, optimum, _ = quantum.energies(instance)
    with np.load(out / 'quantum_probabilities.npz') as p:
        assert all(row['density_expected_gap'] == pytest.approx(float(p['noisy'][i]@penalized-optimum))
                   for i, row in enumerate(json.loads((out / 'quantum_results.json').read_text())))


def test_topic_bridge_effective_cost_and_exact_reference(tmp_path):
    bundle = run_topic('bridge', data_root=ROOT, output_dir=tmp_path, run_id='bridge_cost', risk_lambda=10, cost=.005)
    table = bundle.table('objective_states')
    assert len(table) == 64
    np.testing.assert_allclose(table.objective, table.qubo, atol=1e-14)
    np.testing.assert_allclose(table.objective, table.ising, atol=1e-14)
    solution = json.loads((bundle.output_dir / 'portfolio_solution.json').read_text())
    assert solution['configuration'] == {'risk_lambda': 10, 'cost': .005, 'k': 3}
    for key in ['chosen_components', 'exhaustive_components']:
        c = solution[key]
        assert c['risk_penalty'] == 10*c['variance']
        assert c['transaction_cost'] == .005*c['turnover']
        assert c['objective'] == pytest.approx(c['negative_return']+c['risk_penalty']+c['transaction_cost'])
    assert bundle.summary['exact_objective'] == solution['exhaustive_components']['objective']


def test_topic_cli_defaults_equal_python_and_old_bundle_read(tmp_path):
    process = subprocess.run([sys.executable, '-m', 'qf_algorithm', 'demo', '--topic', 'qaoa',
        '--data-root', str(ROOT), '--output-dir', str(tmp_path), '--run-id', 'topic_cli_default'],
        capture_output=True, text=True, check=True)
    cli = json.loads(process.stdout)
    direct = run_topic('qaoa', data_root=ROOT, output_dir=tmp_path, run_id='topic_api_default')
    assert cli['summary'] == direct.summary
    pd.testing.assert_frame_equal(pd.read_csv(Path(cli['output_dir']) / 'distribution.csv', dtype={'bitstring_q5_q0': str}), direct.table('distribution'))
    old_candidates = list((ACCEPTANCE / 'compat').glob('**/qaoa/result.json'))
    if old_candidates:
        old = api._load_bundle(old_candidates[0].parent)
        assert old.topic == 'qaoa' and 'distribution' in old.tables


def test_legacy_and_source_software_bytes_preserved():
    baseline = json.loads((ROOT / '00_admin/competition_v4/baseline.json').read_text())
    for row in baseline['software_copies']:
        assert hashlib.sha256((ROOT / row['source']).read_bytes()).hexdigest() == row['source_sha256']
        if '/legacy/' in row['target']:
            assert hashlib.sha256((ROOT / row['target']).read_bytes()).hexdigest() == row['copy_sha256']

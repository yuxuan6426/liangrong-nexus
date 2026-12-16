"""Development-only sensitivity planning for frozen paired temporal comparisons."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import numpy as np
from research_common import cvar95, digest, write_json, utc
from stock_finance import phase_budget
from stock_report import (load_paths, matrix_for, financial_contrasts,
                          prediction_collection)

GRID = [126, 252, 485, 756]
REPLICATES = 2000
SEED = 2026090802


def resample_indices(rng, source_n, target_n, block_length):
    indices = np.empty(target_n, int)
    position = 0
    while position < target_n:
        start = int(rng.integers(source_n))
        size = min(int(rng.geometric(1 / block_length)), target_n - position)
        indices[position:position + size] = (start + np.arange(size)) % source_n
        position += size
    return indices


def effective_mean_n(values):
    """Initial-positive-sequence ACF diagnostic for the paired daily mean proxy."""
    x = np.asarray(values, float)
    x = x - x.mean()
    variance = float(x @ x)
    if variance <= 1e-28:
        return {'n': len(x), 'effective_n': None, 'scope': 'CONSTANT_DAILY_DIFFERENCE'}
    total = 0.
    for lag in range(1, min(len(x) // 4, 81)):
        correlation = float(x[:-lag] @ x[lag:] / variance)
        if correlation <= 0:
            break
        total += correlation
    return {'n': len(x), 'effective_n': len(x) / (1 + 2 * total),
            'scope': 'PAIRED_DAILY_MEAN_ACF_PROXY', 'positive_acf_sum': total}


def planning(a, b, length, endpoint, family_size, replicates=REPLICATES, grid=GRID):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.shape != b.shape or a.ndim != 2 or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError('PAIRED_DEVELOPMENT_ARRAY')
    score = (lambda x: float(cvar95(x, axis=0).mean())) if endpoint == 'cvar95' else (lambda x: float(x.mean()))
    baseline = score(b)
    scale = abs(baseline) if abs(baseline) > 1e-8 else max(float(b.mean(axis=1).std(ddof=1)), 1e-8)
    delta = .05 * scale
    alpha = .05 / family_size
    rng = np.random.default_rng(SEED)
    rows = []
    for n in grid:
        estimates = np.empty(replicates)
        for i in range(replicates):
            index = resample_indices(rng, len(a), n, length)
            estimates[i] = score(a[index]) - score(b[index])
        centered = estimates - estimates.mean()
        degenerate = bool(float(estimates.std(ddof=1)) <= 1e-14)
        critical = float(np.quantile(np.abs(centered), 1 - alpha))
        shifted = centered - delta
        power = None if degenerate else float(np.mean(np.abs(shifted) > critical))
        effect_grid = np.linspace(0., max(4 * critical, 4 * delta, 1e-12), 401)
        powers = np.array([np.mean(np.abs(centered - effect) > critical) for effect in effect_grid])
        crossings = np.flatnonzero(powers >= .8)
        rows.append({'n_dates': n, 'bootstrap_replicates': replicates,
            'planning_status': 'DEGENERATE_PAIRED_VARIATION' if degenerate else 'CONDITIONAL_SENSITIVITY_ESTIMATED',
            'centered_interval95': np.quantile(centered, [.025, .975]).tolist(),
            'interval95_width': float(np.quantile(centered, .975) - np.quantile(centered, .025)),
            'standard_error': float(estimates.std(ddof=1)),
            'critical_absolute_effect': critical, 'family_planning_alpha': alpha,
            'power_at_design_improvement': power,
            'power_monte_carlo_standard_error': None if degenerate else float(np.sqrt(power * (1 - power) / replicates)),
            'grid_mde80': float(effect_grid[crossings[0]]) if len(crossings) and not degenerate else None,
            'mde_grid_step': float(effect_grid[1]),
            'tail_mass_per_seed': n * .05 if endpoint == 'cvar95' else None})
    return {'development_n': len(a), 'n_seeds': a.shape[1], 'baseline_endpoint': baseline,
        'development_difference': score(a) - baseline, 'design_effect_absolute': delta,
        'design_scale_rule': '5% absolute reference endpoint; magnitude <=1e-8 uses daily reference standard deviation floored at1e-8',
        'block_length': length, 'endpoint': endpoint, 'family_size': family_size,
        'effective_n_diagnostic': effective_mean_n((a - b).mean(axis=1)), 'sample_length_grid': rows,
        'scope': 'LOCAL_DEVELOPMENT_RESAMPLING_LOCATION_SHIFT_APPROXIMATION',
        'centering': 'bootstrap mean at each target length; accounts for target-length plug-in centering',
        'multiplicity': 'Bonferroni planning threshold; frozen result analysis applies Holm',
        'interpretation': 'conditional on development dependence and tail shape; finite observed paired variation defines sensitivity'}


def run(root, group):
    root = Path(root)
    out = root / 'power_diagnostics' / group
    budget = phase_budget(out, {'cpu_seconds': 1000})
    budget.admit('development_planning', 'work', {'cpu_seconds': 999})
    doc = json.loads((root / 'freeze.json').read_text())
    bindings = []
    if group == 'E03':
        selection = root / 'selection_E03_stats.json'
        s = json.loads(selection.read_text())
        values, counts, bindings, dates = prediction_collection(root, 'development', doc['seeds'])
        contrasts = [('local_message_vs_validation_classical', 'classical_validation_graph'),
                     ('directional_vs_self', 'selected_self'), ('directional_vs_reverse', 'selected_reverse'),
                     ('directional_vs_random', 'selected_random')]
        pairs = [(name, values['selected_directional']['mae'], values[ref]['mae']) for name, ref in contrasts]
        endpoint = 'mean'
        timing = 'DEVELOPMENT_ONLY_DIAGNOSTIC_COMPUTED_AFTER_FROZEN_E03_TEST_REPORT'
    else:
        selection = root / ('selection_' + group + '.json')
        s = json.loads(selection.read_text())
        doc, records = load_paths(root, group, 'development')
        pairs = []
        for name, method, reference in financial_contrasts(group):
            a, ar = matrix_for(records, method, doc['seeds'], doc['primary_cost'], s['lambda'])
            b, br = matrix_for(records, reference, doc['seeds'], doc['primary_cost'], s['lambda'])
            pairs.append((name, a, b))
            bindings.extend({'job_id': row['job']['job_id'], 'result_sha256': row['result_sha256']} for row in ar + br)
        endpoint = 'cvar95'
        timing = 'DEVELOPMENT_ONLY_DIAGNOSTIC_BEFORE_FINANCIAL_TEST_EXECUTION'
        if any((root / 'paths' / j['job_id'] / 'intent.json').exists() for j in doc['jobs'] if j['group'] == group and j['phase'] == 'test'):
            raise ValueError('FINANCIAL_TEST_ALREADY_STARTED')
    results = [dict(comparison=name, **planning(a, b, s['block']['length'], endpoint, len(pairs))) for name, a, b in pairs]
    budget.finish('development_planning', {})
    record = {'schema_version': 'qf.development-power-diagnostics.v1', 'experiment': group,
        'created_at': utc(), 'implementation_sha256': digest(__file__),
        'finance_freeze_sha256': digest(root / 'freeze.json'), 'selection_sha256': digest(selection),
        'data_phase': '2023_DEVELOPMENT', 'computation_timing': timing, 'source_bindings': bindings,
        'resampling_seed': SEED, 'comparisons': results, 'budget_sha256': digest(budget.path),
        'scientific_status': 'LOCAL_VERIFIED', 'usage': 'SAMPLE_SENSITIVITY_AND_FUTURE_SAMPLE_PLANNING'}
    write_json(out / 'result.json', record)
    print(json.dumps({'group': group, 'result_sha256': digest(out / 'result.json')}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--finance-root', type=Path, required=True)
    p.add_argument('--group', choices=['E03', 'E04', 'E07'], required=True)
    args = p.parse_args()
    run(args.finance_root, args.group)

"""Continuous development-loss sensitivity for the frozen independent E02 task."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from research_common import Budget, digest, write_json, utc, select_block_length
from run_e02 import load_task, transform, fit_predict, classical_kernel
from quantum_features import states, fidelity_kernel
from power_diagnostics import planning


def execute(data, original, output):
    freeze = json.loads((original / 'freeze.json').read_text())
    selection = json.loads((original / 'selection.json').read_text())
    if selection['freeze_sha256'] != digest(original / 'freeze.json'):
        raise ValueError('E02_PARENT_FREEZE')
    code_root = Path(__file__).resolve().parent
    if digest(code_root / 'run_e02.py') != freeze['implementation_sha256'] or digest(code_root / 'quantum_features.py') != freeze['quantum_features_sha256']:
        raise ValueError('E02_FROZEN_METHOD_IMPLEMENTATION')
    implementation = {name: digest(code_root / name) for name in ['mapping_diagnostics.py', 'run_e02.py', 'quantum_features.py', 'power_diagnostics.py', 'research_common.py', 'stock_finance.py', 'stock_report.py']}
    for row in freeze['source_files']:
        if digest(data / Path(row['path']).name) != row['sha256']:
            raise ValueError('E02_DATA_PARENT')
    frame, features, target = load_task(data)
    keys = pd.DataFrame(freeze['folds'][2]['train_keys'], columns=['date', 'asset'])
    train = keys.merge(frame, on=['date', 'asset'], validate='one_to_one')
    valid = frame.loc[(frame.date >= '2022-01-01') & (frame.label_end < '2022-07-01')].sort_values(['date', 'asset']).reset_index(drop=True)
    if not len(valid) or train.label_end.max() >= valid.date.min():
        raise ValueError('DEVELOPMENT_CHRONOLOGY')
    n_calls = 2 * (len(train) + len(valid))
    budget = Budget(output, {'cpu_seconds': 1000, 'analytic_calls': n_calls, 'shots': 0},
                    {'diagnostic': {'cpu_seconds': 1000, 'analytic_calls': n_calls, 'shots': 0}})
    write_json(output / 'freeze.json', {'parent_freeze_sha256': digest(original / 'freeze.json'),
        'parent_selection_sha256': digest(original / 'selection.json'), 'source_files': freeze['source_files'],
        'training_keys': train[['date', 'asset']].values.tolist(), 'development_keys': valid[['date', 'asset']].values.tolist(),
        'created_at': utc(), 'implementation': implementation, 'implementation_sha256': digest(__file__), 'cpu_seconds_cap': 1000,
        'analytic_calls_cap': n_calls, 'hold_sessions': 5, 'seeds': freeze['head']['final_seeds'],
        'purpose': 'POST_EXECUTION_DEVELOPMENT_SENSITIVITY_WITH_FROZEN_MODEL_DEFINITIONS',
        'selection_scope': 'conditional on selected map; includes dates used by map selection; informs future design'})
    budget.admit('continuous_development', 'diagnostic', {'cpu_seconds': 999, 'analytic_calls': n_calls, 'shots': 0})
    x, v, scaler = transform(train, valid, features)
    anchors = np.linspace(0, len(train) - 1, freeze['anchors']).astype(int)
    arrays = {}
    rows = valid[['date', 'asset', target]].copy()
    for arm, spec in [('selected', selection['selected']), ('fixed', selection['fixed']), ('classical', None)]:
        if spec:
            vector = states(np.concatenate([x, v]), spec)
            kernel = fidelity_kernel(vector, vector[anchors])
        else:
            kernel = classical_kernel(np.concatenate([x, v]), x[anchors])
        pred = np.column_stack([fit_predict(kernel[:len(train)], train[target].to_numpy(), kernel[len(train):], seed)
                                for seed in freeze['head']['final_seeds']])
        errors = pd.DataFrame(np.abs(pred - valid[target].to_numpy()[:, None]))
        errors['date'] = valid.date.to_numpy()
        arrays[arm] = errors.groupby('date').mean().to_numpy()
        for j, seed in enumerate(freeze['head']['final_seeds']):
            rows[f'{arm}_seed{seed}'] = pred[:, j]
    block = select_block_length(arrays['classical'].mean(axis=1), holding_sessions=5)
    contrasts = [dict(comparison='selected_vs_' + ref, **planning(arrays['selected'], arrays[ref], block['length'], 'mean', 2))
                 for ref in ['fixed', 'classical']]
    rows.to_csv(output / 'development_predictions.csv', index=False)
    budget.finish('continuous_development', {'analytic_calls': n_calls, 'shots': 0})
    result = {'experiment': 'E02', 'data_epoch': freeze['data_epoch'], 'target': target, 'hold_sessions': 5,
        'created_at': utc(), 'freeze_sha256': digest(output / 'freeze.json'), 'comparisons': contrasts,
        'continuous_development_dates': len(arrays['classical']), 'block_from_development_prediction_loss': block,
        'original_report_block_from_development_labels': freeze['block_length_freeze']['length'],
        'computation_timing': 'AFTER_E02_TEST_REPORT_USING_2022_DEVELOPMENT_ONLY',
        'usage': 'FUTURE_DESIGN_SENSITIVITY', 'predictions_sha256': digest(output / 'development_predictions.csv'),
        'resource_ledger_sha256': digest(budget.path), 'analytic_calls': n_calls, 'shots': 0, 'scientific_status': 'LOCAL_VERIFIED'}
    write_json(output / 'result.json', result)
    print(json.dumps({'experiment': 'E02', 'sha256': digest(output / 'result.json')}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--original', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    execute(a.data, a.original, a.output)

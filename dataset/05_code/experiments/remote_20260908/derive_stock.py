"""Construct the remote monthly-snapshot stock task before model comparisons."""
from __future__ import annotations
import argparse
import calendar
import json
from pathlib import Path
import time
import numpy as np
import pandas as pd
from research_common import digest, identity, write_json, utc, select_block_length

FEATURES = ['return_5', 'return_20', 'downside_5', 'downside_20', 'volatility_20', 'amount_change20']


def checked_table(data, record):
    path = data / record['path']
    if record['status'] != 'SUCCESS' or digest(path) != record['sha256']:
        raise ValueError('ACQUIRED_TABLE_INTEGRITY:' + record['spec_id'])
    obj = json.loads(path.read_text())
    for parent in obj['parents']:
        if digest(data / 'raw' / obj['api'] / parent['raw_name']) != parent['sha256']:
            raise ValueError('RAW_PARENT_INTEGRITY')
    df = pd.DataFrame(obj['rows'])
    if len(df) and 'ts_code' in df and 'trade_date' in df:
        if df.duplicated(['ts_code', 'trade_date']).any():
            raise ValueError('DUPLICATE_ASSET_DATE:' + record['spec_id'])
    return df


def derive(data, output):
    cpu = time.process_time()
    coverage = json.loads((data / 'universe_coverage.json').read_text())
    if coverage['months_complete'] != coverage['months_requested']:
        raise ValueError('MONTHLY_UNIVERSE_COVERAGE')
    market = json.loads((data / 'market_index.json').read_text())
    reference = json.loads((data / 'universe_index.json').read_text())
    calendar_record = next(x for x in reference['records'] if x['spec_id'] == 'calendar')
    cal = checked_table(data, calendar_record)
    dates = sorted(cal.loc[cal.is_open == 1, 'cal_date'].astype(str).unique())
    assets = coverage['union_assets']
    shape = (len(dates), len(assets))
    date_to_index = {v: i for i, v in enumerate(dates)}
    asset_to_index = {v: i for i, v in enumerate(assets)}
    fields = ['open', 'high', 'low', 'close', 'pre_close', 'vol', 'amount', 'adj_factor', 'up_limit', 'down_limit']
    arrays = {f: np.full(shape, np.nan) for f in fields}
    table_audit = []
    for record in market['records']:
        df = checked_table(data, record)
        if not len(df):
            raise ValueError('EMPTY_REQUIRED_MARKET_TABLE:' + record['spec_id'])
        asset = str(df.ts_code.iloc[0])
        if set(df.ts_code) != {asset}:
            raise ValueError('ASSET_TABLE_IDENTITY')
        df = df.loc[df.trade_date.astype(str).isin(dates)].copy()
        ii = np.array([date_to_index[str(x)] for x in df.trade_date])
        jj = asset_to_index[asset]
        for field in fields:
            if field in df and not (record['api'] == 'stk_limit' and field == 'pre_close'):
                arrays[field][ii, jj] = pd.to_numeric(df[field], errors='coerce')
        table_audit.append({'spec_id': record['spec_id'], 'sha256': record['sha256'], 'rows': len(df)})
    expected = len(assets) * 3
    if len(table_audit) != expected:
        raise ValueError('MARKET_TABLE_SET')
    active = np.zeros(shape, dtype=bool)
    snapshots = {m['month']: m for m in coverage['monthly_snapshots']}
    for i, date in enumerate(dates):
        year, month = int(date[:4]), int(date[4:6])
        prior = f'{year - 1}12' if month == 1 else f'{year}{month - 1:02d}'
        if prior in snapshots:
            active[i, [asset_to_index[a] for a in snapshots[prior]['assets']]] = True
    price_valid = np.isfinite(arrays['open']) & (arrays['open'] > 0) & np.isfinite(arrays['close']) & (arrays['close'] > 0)
    tradable_bar = price_valid & (arrays['vol'] > 0)
    factor_valid = np.isfinite(arrays['adj_factor']) & (arrays['adj_factor'] > 0)
    adjusted_close = arrays['close'] * arrays['adj_factor']
    adjusted_open = arrays['open'] * arrays['adj_factor']
    # Forward filling only carries historically observed marks, with availability retained separately.
    marked_close = pd.DataFrame(adjusted_close).ffill().to_numpy()
    returns = np.full(shape, np.nan)
    returns[1:] = marked_close[1:] / marked_close[:-1] - 1
    frame = pd.DataFrame(returns)
    feature = np.full((*shape, len(FEATURES)), np.nan, dtype=np.float32)
    for j, lag in enumerate([5, 20]):
        feature[lag:, :, j] = marked_close[lag:] / marked_close[:-lag] - 1
    for j, lag in [(2, 5), (3, 20)]:
        feature[:, :, j] = np.sqrt(pd.DataFrame(np.minimum(returns, 0)**2).rolling(lag, min_periods=lag).mean().to_numpy())
    feature[:, :, 4] = frame.rolling(20, min_periods=20).std(ddof=1).to_numpy()
    mean_amount = pd.DataFrame(arrays['amount']).rolling(20, min_periods=20).mean().to_numpy()
    feature[:, :, 5] = np.divide(arrays['amount'], mean_amount, out=np.full(shape, np.nan), where=mean_amount > 0) - 1
    labels = np.full(shape, np.nan)
    labels[:-2] = adjusted_open[2:] / adjusted_open[1:-1] - 1
    label_valid = np.zeros(shape, dtype=bool)
    label_valid[:-2] = tradable_bar[1:-1] & tradable_bar[2:] & factor_valid[1:-1] & factor_valid[2:]
    feature_valid = np.isfinite(feature).all(axis=2) & tradable_bar & factor_valid
    limit_valid = np.isfinite(arrays['up_limit']) & np.isfinite(arrays['down_limit']) & (arrays['up_limit'] > 0) & (arrays['down_limit'] > 0)
    relevant = active & np.array(['20160101' <= d <= '20251231' for d in dates])[:, None]
    missing_factors = int((relevant & price_valid & ~factor_valid).sum())
    missing_limits = int((relevant & tradable_bar & ~limit_valid).sum())
    output.mkdir(parents=True, exist_ok=True)
    quality = {'schema_version': 'qf.stock-task-coverage.v1', 'created_at': utc(), 'models_evaluated': 0,
        'identity': 'STOCK_MONTHLY_300_NEXT_MONTH_VISIBLE', 'assets_union': len(assets),
        'active_asset_dates': int(relevant.sum()), 'required_factor_gaps': missing_factors,
        'required_limit_gaps': missing_limits, 'common_prediction_label_rows': int((relevant & feature_valid & label_valid).sum()),
        'signal_bar_unavailable': int((relevant & ~tradable_bar).sum()),
        'scope_gate': 'PASS' if missing_factors == 0 and missing_limits == 0 else 'COVERAGE_REVIEW',
        'source_index_sha256': digest(data / 'market_index.json'), 'source_universe_sha256': digest(data / 'universe_coverage.json'),
        'daily_price_execution_model': 'POSITIVE_VOLUME_DAILY_BAR_AND_OPEN_STRICTLY_INSIDE_REPORTED_PRICE_LIMITS',
        'intraday_scope': 'Daily-bar executable-price proxy; open auction queue and partial intraday suspension durations are outside this observation granularity.',
        'corporate_action_return_model': 'Provider-adjustment-factor total-return proxy; corporate-action transformations share the same factor axis.',
        'storage': 'REMOTE_RAW_CLEAN_FEATURE_PANELS', 'feature_order': FEATURES}
    write_json(output / 'coverage.json', quality)
    if quality['scope_gate'] != 'PASS':
        return quality
    source_hash = identity(table_audit)
    shards = []
    for year in range(2015, 2027):
        for month in range(1, 13):
            prefix = f'{year}{month:02d}'
            idx = np.array([i for i, d in enumerate(dates) if d.startswith(prefix)], dtype=int)
            if not len(idx):
                continue
            path = output / 'panels' / (prefix + '.npz')
            path.parent.mkdir(exist_ok=True)
            if path.exists():
                raise FileExistsError('NEW_DERIVATION_ID_REQUIRED')
            np.savez_compressed(path, dates=np.array(dates)[idx], assets=np.array(assets), active=active[idx],
                features=feature[idx], feature_valid=feature_valid[idx], labels=labels[idx], label_valid=label_valid[idx],
                returns=returns[idx], tradable=tradable_bar[idx], **{f: arrays[f][idx] for f in fields})
            if path.stat().st_size > 8388608:
                raise ValueError('PANEL_SHARD_LIMIT')
            shards.append({'path': str(path.relative_to(output)), 'sha256': digest(path), 'bytes': path.stat().st_size,
                           'date_first': dates[idx[0]], 'date_last': dates[idx[-1]], 'parent_tables_sha256': source_hash})
    dev_idx = np.array(['20160101' <= d <= '20221231' for d in dates])
    dev_mean = np.nanmean(np.where(active[dev_idx], returns[dev_idx], np.nan), axis=1)
    block = select_block_length(dev_mean[np.isfinite(dev_mean)])
    manifest = {'schema_version': 'qf.remote-stock-panels.v1', 'data_epoch': 'stock-monthly-300-20260908-v1',
        'source_manifest_sha256': source_hash, 'coverage_sha256': digest(output / 'coverage.json'),
        'parents': table_audit, 'assets': assets, 'dates': dates, 'shards': shards, 'features': FEATURES,
        'signal_entry_exit': ['T_CLOSE', 'T_PLUS_1_OPEN', 'T_PLUS_2_OPEN'], 'horizon_sessions': 1,
        'target': 'SIMPLE_ADJUSTED_OPEN_TO_OPEN_RETURN', 'universe_visibility': 'PREVIOUS_MONTH_SNAPSHOT',
        'development': ['20160101', '20221231'], 'validation': ['20230101', '20231231'], 'test': ['20240101', '20251231'],
        'block_length_freeze': block, 'models_evaluated': 0, 'implementation_sha256': digest(__file__),
        'cpu_seconds': time.process_time() - cpu, 'created_at': utc()}
    write_json(output / 'manifest.json', manifest)
    print(json.dumps({k: quality[k] for k in ['scope_gate', 'assets_union', 'active_asset_dates', 'common_prediction_label_rows']}), flush=True)
    return quality


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not str(args.output.resolve()).startswith('/home/admin/.local/share/qf-remote-experiments/campaigns/'):
        parser.error('Remote derived-data output required')
    derive(args.data, args.output)

"""Run a registered hardware campaign observer with a bounded lifetime."""
from pathlib import Path
import argparse
import fcntl
import json
import os
import time
from hardware_recovery_v2 import HardwareRecovery, ContractError, timestamp, utc
from research_common import write_json, digest

PARENT_IMPLEMENTATION_SHA256 = '0173bc15594863e2b4cabff53d26dabbb0b88a28a338db805f52a2c1d9bd010a'


def watch(campaign, package, interval, deadline):
    if interval < 60 or deadline <= utc():
        raise ValueError('BOUNDED_WATCH_INTERVAL_AND_DEADLINE')
    app = HardwareRecovery(campaign, package)
    if deadline > timestamp(app.package['expires_at']):
        raise ValueError('WATCH_AUTHORIZATION_EXPIRY')
    root = app.root.parent / 'watch'
    root.mkdir(exist_ok=True)
    fd = os.open(root / '.watch.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        tick_count, previous = 0, None
        while utc() < deadline:
            begun = time.monotonic()
            try:
                report = HardwareRecovery(campaign, package).tick()
                inventory = report['inventory']
                summary = {'state': 'WATCHING', 'observed_at': utc().isoformat(),
                    'tick_count': tick_count + 1, 'inventory': inventory,
                    'target_observations': [r for r in report['outcomes'] if 'batch_id' not in r],
                    'implementation_sha256': digest(__file__), 'package_sha256': app.package_sha,
                    'interval_seconds': interval, 'deadline': deadline.isoformat()}
            except Exception as error:
                summary = {'state': 'OBSERVATION_ATTENTION', 'observed_at': utc().isoformat(),
                    'tick_count': tick_count + 1, 'code': error.code if isinstance(error, ContractError) else type(error).__name__,
                    'package_sha256': app.package_sha, 'interval_seconds': interval,
                    'deadline': deadline.isoformat()}
            tick_count += 1
            write_json(root / 'status.json', summary, replace=True)
            # Console output records material changes; detailed ticks remain in the ledger.
            compact = {k: v for k, v in summary.items() if k not in {'observed_at', 'tick_count', 'target_observations'}}
            if 'inventory' in compact:
                compact['inventory'] = {k: v for k, v in compact['inventory'].items() if k != 'read_requests_reserved'}
            compact['target_observations'] = [{k: r[k] for k in ('target', 'state', 'code') if k in r}
                for r in summary.get('target_observations', [])]
            if compact != previous:
                print(json.dumps(summary, ensure_ascii=False), flush=True)
                previous = compact
            inventory = summary.get('inventory', {}).get('targets', {})
            if set(inventory) == set(app.package['target_budgets']) and all(v.get('accepted', 0) == app.package['target_budgets'][t]['max_circuits']
                    and v.get('terminal_valid', 0) + v.get('terminal_failed', 0) == v['accepted']
                    for t, v in inventory.items()):
                completion = {'state': 'CAMPAIGN_TERMINAL', 'completed_at': utc().isoformat(),
                    'inventory': summary['inventory'], 'package_sha256': app.package_sha}
                write_json(root / 'completion.json', completion)
                write_json(root / 'status.json', {**summary, **completion}, replace=True)
                return
            pause = min(interval - (time.monotonic() - begun), (deadline - utc()).total_seconds())
            if pause > 0:
                time.sleep(pause)
        expiry = {'state': 'WATCH_WINDOW_COMPLETE', 'observed_at': utc().isoformat(),
            'package_sha256': app.package_sha, 'tick_count': tick_count}
        write_json(root / 'expiry.json', expiry)
        write_json(root / 'status.json', {**(summary if tick_count else {}), **expiry}, replace=True)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--campaign', type=Path, required=True)
    p.add_argument('--package', type=Path, required=True)
    p.add_argument('--interval', type=int, default=120)
    p.add_argument('--deadline', required=True)
    args = p.parse_args()
    watch(args.campaign, args.package, args.interval, timestamp(args.deadline))

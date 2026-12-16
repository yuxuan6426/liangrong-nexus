"""Scope the existing hardware package and ledger to tianyan176 observation/execution.

The immutable scope binds the user's instruction, this wrapper and the original
package. Existing tianyan-287 records retain their bytes and are outside the
active observation, query and submission scope.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import time

import hardware_recovery_v2 as hw
from research_common import write_json

CODE = Path(__file__).resolve()
TARGET = 'tianyan176'
TARGETS = (TARGET,)
utc = hw.utc
timestamp = hw.timestamp


class Hardware176Recovery(hw.HardwareRecovery):
    def __init__(self, campaign_path, package_path, scope_path, **kwargs):
        self.scope_path = Path(scope_path).resolve()
        hw.require(self.scope_path.suffix == '.json', 'SCOPE_JSON_REQUIRED')
        self.scope_bytes = hw.read_bytes(self.scope_path)
        self.scope_sha = hw.digest(self.scope_bytes)
        self.scope = json.loads(self.scope_bytes)
        super().__init__(campaign_path, package_path, **kwargs)

    def verify_scope(self):
        s = self.scope
        required = {'schema_version', 'package_sha256', 'allowed_targets', 'user_instruction',
                    'user_instruction_sha256', 'wrapper_sha256', 'issued_at', 'expires_at'}
        hw.require(isinstance(s, dict) and required <= set(s), 'SCOPE_FIELDS')
        hw.require(hw.digest(hw.read_bytes(self.scope_path)) == self.scope_sha, 'FROZEN_SCOPE_CHANGED')
        hw.require(s['schema_version'] == 'qf.hardware-watch-scope.v1'
                   and s['package_sha256'] == self.package_sha and s['allowed_targets'] == [TARGET]
                   and s['wrapper_sha256'] == hw.digest(hw.read_bytes(CODE)), 'SCOPE_IDENTITY')
        hw.require(isinstance(s['user_instruction'], str) and s['user_instruction'].strip()
                   and s['user_instruction_sha256'] == hw.digest(s['user_instruction'].encode('utf-8')),
                   'SCOPE_USER_INSTRUCTION')
        hw.require(timestamp(self.package['issued_at']) <= timestamp(s['issued_at']) <= utc()
                   <= timestamp(s['expires_at']) <= timestamp(self.package['expires_at']), 'SCOPE_AUTHORIZATION_EXPIRED')

    def authorize(self, action):
        super().authorize(action)
        self.verify_scope()

    def target_guard(self, target):
        self.verify_scope()
        hw.require(target == TARGET, 'TARGET_OUTSIDE_176_SCOPE')

    def authorize_target(self, action, target):
        self.target_guard(target)
        return super().authorize_target(action, target)

    def session(self):
        return Hardware176Recovery(self.campaign_path, self.package_path, self.scope_path,
            transport=self.transport, credential_loader=self.credential_loader, gate=self.gate, active=self._active)

    def login(self, target=TARGET):
        self.target_guard(target)
        self._scope_login_target = TARGET
        return super().login(target)

    def read_request(self, action, method, path, data=None, *, form=False):
        self.verify_scope()
        hw.require(getattr(self, '_scope_login_target', None) == TARGET, 'SCOPED_LOGIN_REQUIRED')
        if action == 'LOGIN':
            hw.require(method == 'POST' and path == hw.TianYanPlatform.LOGIN_PATH
                       and isinstance(data, dict) and self.credential is not None
                       and data.get('openId') == self.credential, 'SCOPED_LOGIN_REQUEST')
        elif action == 'DISCOVER':
            hw.require(method == 'GET' and path == hw.TianYanPlatform.MACHINE_LIST_PATH, 'SCOPED_DEVICE_REQUEST')
        elif action == 'READ_CONFIG':
            hw.require(method == 'GET' and path == hw.TianYanPlatform.DOWNLOAD_CONFIG_PATH + '/' + TARGET,
                       'SCOPED_CONFIG_REQUEST')
        elif action == 'QUERY':
            hw.require(method == 'POST' and path == hw.TianYanPlatform.QUERY_EXP_PATH
                       and isinstance(data, dict) and isinstance(data.get('query_ids'), list)
                       and data['query_ids'], 'SCOPED_QUERY_REQUEST')
            ledger = self.load_ledger()
            for qid in data['query_ids']:
                item = ledger['query_ids'].get(qid)
                hw.require(item is not None and ledger['batches'][item['batch_id']]['target'] == TARGET,
                           'QUERY_ID_OUTSIDE_176_SCOPE')
        else:
            raise hw.ContractError('READ_ACTION_OUTSIDE_176_SCOPE')
        return super().read_request(action, method, path, data, form=form)

    def discover(self, target):
        self.target_guard(target)
        return super().discover(target)

    def observe_target(self, target=TARGET, config=True):
        self.target_guard(target)
        return super().observe_target(target, config=config)

    def prepare_target(self, target, observation_path):
        self.target_guard(target)
        return super().prepare_target(target, observation_path)

    def batch(self, bid):
        frozen = super().batch(bid)
        self.target_guard(frozen['batch']['target'])
        return frozen

    def submit(self, bid):
        self.batch(bid)
        return super().submit(bid)

    def query(self, bid):
        self.batch(bid)
        return super().query(bid)

    def persist_ids(self, bid, ids):
        self.batch(bid)
        return super().persist_ids(bid, ids)

    def fee_evidence(self, target, device):
        self.target_guard(target)
        return super().fee_evidence(target, device)

    def refresh_free_evidence(self, observation_path):
        self.target_guard(hw.read_json(observation_path)['target'])
        return super().refresh_free_evidence(observation_path)

    def refresh_paid_evidence(self, observation_path):
        raise hw.ContractError('TARGET_OUTSIDE_176_SCOPE')

    def inventory(self):
        self.verify_scope()
        value = super().inventory()
        value['targets'] = {TARGET: value['targets'][TARGET]}
        value['billing_policies'] = {TARGET: 'ZERO_COST_ONLY'}
        value['monetary_amount_limit'] = 0
        value.pop('paid_window_expires_at', None)
        value.update(active_targets=[TARGET], scope_sha256=self.scope_sha,
                     wrapper_sha256=hw.digest(hw.read_bytes(CODE)))
        return value

    def tick(self):
        with self.scheduler_lock():
            self.authorize('DISCOVER')
            outcomes = []
            snapshot = self.gate()
            hw.require(snapshot.get('passed') is True and hw.age_ok(snapshot['observed_at'], 15), 'RESOURCE_GATE')
            memory_workers = max(1, (snapshot['memory_available_bytes'] - 512 * 1024 ** 2) // (64 * 1024 ** 2))
            workers = min(self.package['max_submit_workers'], max(1, len(os.sched_getaffinity(0)) * 2), memory_workers)
            eligible = set()
            try:
                with self.lock():
                    ledger = self.load_ledger()
                    sticky = bool(self.hazards(ledger, TARGET))
                if sticky:
                    outcomes.append({'target': TARGET, 'state': 'STICKY_STOP'})
                else:
                    observed = self.session().observe_target(TARGET)
                    outcomes.append(observed)
                    if observed['state'] == 'RECOVERED':
                        full = hw.read_json(observed['observation_path'])
                        if type(full['device'].get('isToll')) is int and full['device']['isToll'] == 1:
                            outcomes.append(self.refresh_free_evidence(observed['observation_path']))
                        self.fee_evidence(TARGET, full['device'])
                        if not any(r['target'] == TARGET for r in ledger['batches'].values()):
                            outcomes.append(self.prepare_target(TARGET, observed['observation_path']))
                        eligible.add(TARGET)
            except Exception as error:
                outcomes.append({'target': TARGET, 'state': 'WAITING_GATE',
                    'code': error.code if isinstance(error, hw.ContractError) else type(error).__name__})
            ledger = self.load_ledger()
            query_jobs = [(bid, r['target']) for bid, r in ledger['batches'].items()
                          if r['target'] == TARGET and r['state'] in {'QUERY_ID_PERSISTED', 'PENDING'}]
            outcomes.extend(self.run_pool(query_jobs[:self.package['max_query_batches_per_tick']], 'query', workers))
            ledger = self.load_ledger()
            jobs = [(bid, r['target']) for bid, r in ledger['batches'].items()
                    if r['state'] == 'PREPARED' and r['target'] == TARGET and r['target'] in eligible]
            jobs.sort(key=lambda item: item[0].rsplit('_', 1)[-1])
            outcomes.extend(self.run_pool(jobs[:self.package['max_submit_batches_per_tick']], 'submit', workers))
            result = {'state': 'TICK_COMPLETE', 'observed_at': utc().isoformat(), 'workers': workers,
                'active_targets': [TARGET], 'scope_sha256': self.scope_sha,
                'wrapper_sha256': hw.digest(hw.read_bytes(CODE)), 'outcomes': outcomes, 'inventory': self.inventory()}
            hw.write_once(self.root / 'ticks_176_v1' / (str(time.time_ns()) + '.json'), result)
            return result


def watch(campaign, package, scope, interval, deadline):
    if interval < 60 or deadline <= utc():
        raise ValueError('BOUNDED_WATCH_INTERVAL_AND_DEADLINE')
    app = Hardware176Recovery(campaign, package, scope)
    if deadline > min(timestamp(app.package['expires_at']), timestamp(app.scope['expires_at'])):
        raise ValueError('WATCH_AUTHORIZATION_EXPIRY')
    root = app.root.parent / 'watch_176_v1'
    root.mkdir(exist_ok=True)
    fd = os.open(root / '.watch.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        tick_count, previous = 0, None
        while utc() < deadline:
            begun = time.monotonic()
            try:
                report = Hardware176Recovery(campaign, package, scope).tick()
                summary = {'state': 'WATCHING', 'observed_at': utc().isoformat(), 'tick_count': tick_count + 1,
                    'inventory': report['inventory'], 'active_targets': [TARGET],
                    'target_observations': [r for r in report['outcomes'] if 'batch_id' not in r],
                    'implementation_sha256': hw.digest(hw.read_bytes(CODE)), 'scope_sha256': app.scope_sha,
                    'package_sha256': app.package_sha, 'interval_seconds': interval, 'deadline': deadline.isoformat()}
            except Exception as error:
                summary = {'state': 'OBSERVATION_ATTENTION', 'observed_at': utc().isoformat(), 'tick_count': tick_count + 1,
                    'code': error.code if isinstance(error, hw.ContractError) else type(error).__name__,
                    'active_targets': [TARGET], 'scope_sha256': app.scope_sha, 'package_sha256': app.package_sha,
                    'interval_seconds': interval, 'deadline': deadline.isoformat()}
            tick_count += 1
            write_json(root / 'status.json', summary, replace=True)
            compact = {k: v for k, v in summary.items() if k not in {'observed_at', 'tick_count', 'target_observations'}}
            if 'inventory' in compact:
                compact['inventory'] = {k: v for k, v in compact['inventory'].items() if k != 'read_requests_reserved'}
            compact['target_observations'] = [{k: r[k] for k in ('target', 'state', 'code') if k in r}
                                              for r in summary.get('target_observations', [])]
            if compact != previous:
                print(json.dumps(summary, ensure_ascii=False), flush=True)
                previous = compact
            state = summary.get('inventory', {}).get('targets', {}).get(TARGET)
            if state is not None and state.get('accepted', 0) == app.package['target_budgets'][TARGET]['max_circuits'] \
                    and state.get('terminal_valid', 0) + state.get('terminal_failed', 0) == state['accepted']:
                completion = {'state': 'SCOPE_TERMINAL', 'completed_at': utc().isoformat(), 'active_targets': [TARGET],
                    'inventory': summary['inventory'], 'scope_sha256': app.scope_sha, 'package_sha256': app.package_sha}
                write_json(root / 'completion.json', completion)
                write_json(root / 'status.json', {**summary, **completion}, replace=True)
                return
            pause = min(interval - (time.monotonic() - begun), (deadline - utc()).total_seconds())
            if pause > 0:
                time.sleep(pause)
        expiry = {'state': 'WATCH_WINDOW_COMPLETE', 'observed_at': utc().isoformat(), 'active_targets': [TARGET],
                  'scope_sha256': app.scope_sha, 'package_sha256': app.package_sha, 'tick_count': tick_count}
        write_json(root / 'expiry.json', expiry)
        write_json(root / 'status.json', {**(summary if tick_count else {}), **expiry}, replace=True)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--campaign', type=Path, required=True)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--scope', type=Path, required=True)
    parser.add_argument('--interval', type=int, default=120)
    parser.add_argument('--deadline', required=True)
    args = parser.parse_args()
    watch(args.campaign, args.package, args.scope, args.interval, timestamp(args.deadline))

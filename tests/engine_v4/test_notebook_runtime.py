"""Notebook state transitions, applicability, artifact identity and widget actions."""
from __future__ import annotations
import json
from pathlib import Path
import threading
import uuid
import ipywidgets as widgets
import pandas as pd
import pytest

from qf_algorithm.api import digest
from qf_algorithm.notebook_audit import RunView
from qf_algorithm.notebook_runtime import NotebookSession
from qf_algorithm import notebook_runtime as runtime

ROOT = Path(__file__).resolve().parents[4]


@pytest.mark.parametrize('topic', [f'{i:02d}' for i in range(8)])
def test_all_topics_real_local_calculation(topic, tmp_path):
    rendered = []
    session = NotebookSession(topic, ROOT, tmp_path, renderer=lambda view, topic, selection=None: rendered.append(view.run_id))
    options = {'epochs': 2, 'shots': 32, 'qaoa_mode': 'fixed'} if topic in {'00', '02', '05', '07'} else {}
    view = session.run(options)
    assert isinstance(view, RunView)
    assert session.current is view and session.history == [view]
    assert session.status == 'COMPLETE' and not session.busy
    assert rendered == [view.run_id]
    assert view.result['scientificStatus'] == 'LOCAL_VERIFIED'
    assert (view.directory/'result.sha256').read_text().split()[0] == digest(view.directory/'result.json')
    assert view.result['notebook']['wall_seconds'] > 0
    assert view.result['notebook']['request_sha256'] == digest(view.directory/'notebook_request.json')
    request = view.documents['notebook_request']
    assert str(uuid.UUID(request['request_id'])) == request['request_id']
    assert 'notebook_runtime.py' in request['implementation']
    assert request['external_calls'] == 0 and request['configuration'] == dict(session.default_config, **options)
    for row in view.result['artifacts']:
        assert digest(view.directory/row['path']) == row['sha256']
    if topic == '01':
        assert 'input' in view.documents and view.summary['assets'] == 6
    elif topic == '02':
        assert view.configuration['risk_mode'] == 'quantum_specific'
        assert 'specific_risk_model' in view.arrays
    elif topic == '06':
        assert len(view.tables['comparisons']) == 15
        assert view.summary['maximum_numeric_error'] <= 1e-12
        pd.testing.assert_frame_equal(view.tables['comparisons'], view.tables['primary_statistics'])
    elif topic == '07':
        assert view.result['executionMode'] == 'LOCAL_FROZEN_INPUT_INTEGRATION'
    session.close()


@pytest.mark.parametrize('topic', [f'{i:02d}' for i in range(8)])
def test_controls_default_applicability_and_pending_only(topic, tmp_path):
    rendered = []
    session = NotebookSession(topic, ROOT, tmp_path, renderer=lambda *args, **kwargs: rendered.append(args))
    assert isinstance(session.controls(), widgets.VBox)
    assert isinstance(session.comparison_controls(), widgets.VBox)
    assert session.controls() is session.controls()
    assert isinstance(session.interactive_output, widgets.Output)
    assert session.history == [] and rendered == []
    assert session.current is None
    if topic in {'01', '06'}:
        assert session.default_config == {}
        assert not {'shots', 'seed', 'risk_lambda', 'qaoa_gamma'} & set(session._widgets)
        with pytest.raises(ValueError, match='NOT_APPLICABLE'):
            session.run({'cost': 0})
    else:
        if topic in {'03', '04'}:
            assert session.default_config['risk_lambda'] == .1
        if topic == '03':
            assert 'shots' not in session._widgets and 'qaoa_mode' not in session._widgets
        session._widgets['cost_bps'].value = 50
        assert session.current_config['cost'] == .005
        assert session.status == 'PENDING' and '待运行配置已更新' in session.status_message
        assert rendered == [] and session.history == []
        if 'qaoa_mode' in session._widgets:
            session._widgets['qaoa_mode'].value = 'fixed'
            assert '固定值' in session._widgets['qaoa_gamma'].description
            session._widgets['qaoa_mode'].value = 'optimize'
            assert '初值' in session._widgets['qaoa_beta'].description
        session._widgets['default'].click()
        assert session.current_config == session.default_config
        assert session.status == 'PENDING' and '默认配置已恢复' in session.status_message
    session.close()


def test_background_double_click_snapshot_and_filters(tmp_path, monkeypatch):
    rendered, received = [], []
    session = NotebookSession('04', ROOT, tmp_path, renderer=lambda view, topic, selection=None: rendered.append(selection))
    session.controls()
    started, release = threading.Event(), threading.Event()
    def calculate(config):
        received.append(dict(config))
        started.set()
        assert release.wait(10)
        return RunView(tmp_path, {'runId': 'completed', 'configuration': config},
                       documents={'bridge_instance': {'asset_order': ['A', 'B']}},
                       tables={'metrics': pd.DataFrame({'candidate': ['qas_00']})})
    monkeypatch.setattr(session, '_calculate', calculate)
    session._widgets['run'].click()
    assert started.wait(10)
    future = session.pending_future
    assert session.busy and session._widgets['run'].disabled
    session._widgets['risk_lambda'].value = 10
    assert session.status == 'RUNNING' and '下次配置已更新' in session.status_message
    session._widgets['run'].click()
    assert session.pending_future is future
    assert len(received) == 1 and received[0]['risk_lambda'] == .1
    release.set()
    future.result(10)
    assert len(session.history) == 1 and session.current_config['risk_lambda'] == 10
    assert session.current.configuration['risk_lambda'] == .1
    assert session.status == 'PENDING' and '待运行配置已更新' in session.status_message
    session._widgets['asset'].value = 'A'
    assert rendered[-1]['asset'] == 'A'
    session._widgets['candidate'].value = 'qas_00'
    assert rendered[-1]['candidate'] == 'qas_00'
    session.close()


@pytest.mark.parametrize('topic, expected', [('02', ['2026-01-02', '2026-01-03']),
                                            ('00', ['2026-01-01', '2026-01-02', '2026-01-03'])])
def test_date_controls_follow_current_topic_observation_dates(topic, expected, tmp_path, monkeypatch):
    rendered = []
    session = NotebookSession(topic, ROOT, tmp_path,
                              renderer=lambda view, topic, selection=None: rendered.append(selection))
    session.controls()
    view = RunView(tmp_path, {'runId': 'date_control', 'configuration': session.default_config},
                   documents={'input': {'dates': ['2026-01-01', '2026-01-02', '2026-01-03']},
                              'risk_artifact': {'train_dates': ['2026-01-02'],
                                                'evaluation_dates': ['2026-01-03']}})
    monkeypatch.setattr(session, '_calculate', lambda config: view)
    session.run()
    assert list(session._widgets['date'].options) == [('全部日期', None)] + [(date, date) for date in expected]
    session._widgets['date'].value = expected[0]
    assert rendered[-1]['date'] == expected[0]
    session.close()


def test_serial_batch_limits_and_history_comparison(tmp_path, monkeypatch):
    session = NotebookSession('03', ROOT, tmp_path, renderer=lambda *args, **kwargs: None)
    session.comparison_controls()
    assert session._comparison_widgets['batch'].layout.width == '230px'
    assert session._comparison_widgets['compare'].layout.width == '230px'
    calls = []
    active = 0
    def calculate(config):
        nonlocal active
        active += 1
        assert active == 1
        calls.append(dict(config))
        path = tmp_path/str(len(calls))
        path.mkdir()
        result = {'runId': str(len(calls)), 'configuration': config, 'summary': {'exact_objective': -len(calls)}}
        (path/'result.json').write_text(json.dumps(result))
        active -= 1
        return RunView(path, result)
    monkeypatch.setattr(session, '_calculate', calculate)
    with pytest.raises(ValueError, match='ONE_TO_THREE'):
        session.run_batch([{}]*4)
    assert calls == []
    session._comparison_widgets['preset'].value = 'risk'
    session._comparison_widgets['batch'].click()
    session.pending_future.result(10)
    assert [c['risk_lambda'] for c in calls] == [.1, 1, 10]
    assert len(session.history) == 3
    assert session._comparison_widgets['history'].value == ('2', '3')
    assert not session._comparison_widgets['compare'].disabled
    session._comparison_widgets['compare'].click()
    session._comparison_widgets['preset'].value = 'custom'
    session._comparison_widgets['custom_1'].value = '{"cost": 0.005}'
    session._comparison_widgets['custom_2'].value = ''
    session._comparison_widgets['custom_3'].value = ''
    session._comparison_widgets['batch'].click()
    session.pending_future.result(10)
    assert len(calls) == 4 and calls[-1]['cost'] == .005
    session.close()


def test_failed_run_preserves_current_and_records_frozen_request(tmp_path, monkeypatch):
    session = NotebookSession('00', ROOT, tmp_path, renderer=lambda *args, **kwargs: None)
    current = session.run({'epochs': 2, 'shots': 32, 'qaoa_mode': 'fixed'})
    expected_sha = digest(current.directory/'result.json')
    def fail(**kwargs):
        raise RuntimeError('INJECTED_LOCAL_CALCULATION_FAILURE')
    monkeypatch.setattr(runtime, 'run_pipeline', fail)
    with pytest.raises(RuntimeError, match='INJECTED'):
        session.run({'risk_lambda': 10})
    assert session.current is current and session.history == [current]
    assert digest(current.directory/'result.json') == expected_sha
    assert session.status == 'FAILED' and not session.busy
    assert session.last_error['suggestion']
    failure_path = tmp_path/'_requests'/(session.last_request['run_id']+'.failure.json')
    receipt = json.loads(failure_path.read_text())
    request_path = failure_path.with_name(session.last_request['run_id']+'.json')
    assert receipt['request_sha256'] == digest(request_path)
    assert json.loads(request_path.read_text())['configuration']['risk_lambda'] == 10
    session.close()

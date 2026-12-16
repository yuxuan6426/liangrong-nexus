"""Pending edits and complete, collision-free history comparisons."""
from pathlib import Path
import json
import threading

import pytest

from qf_algorithm.api import digest
from qf_algorithm.notebook_audit import RunView, compare_runs
from qf_algorithm.notebook_runtime import NotebookSession
from qf_algorithm import notebook_display as presentation

ROOT = Path(__file__).resolve().parents[4]


def completed_view(directory, index=0, risk_lambda=.1):
    directory.mkdir(parents=True, exist_ok=True)
    result = {'runId': 'notebook_run_'+str(index)+'_'+'a'*64,
              'configuration': {'shots': 1024, 'risk_lambda': risk_lambda},
              'summary': {'shots': 6144, 'selected_candidates': ['candidate_'+str(i) for i in range(40)],
                          **{'metric_'+str(i): i+.25 for i in range(30)}},
              'notebook': {'wall_seconds': 1.25}}
    (directory/'result.json').write_text(json.dumps(result))
    return RunView(directory, result)


def test_completed_result_survives_pending_edit_and_reset(tmp_path, monkeypatch):
    session = NotebookSession('04', ROOT, tmp_path/'runs', renderer=lambda *args, **kwargs: None)
    original = completed_view(tmp_path/'original')
    checksum = digest(original.directory/'result.json')
    monkeypatch.setattr(session, '_calculate', lambda config: original)
    session.controls()
    session.comparison_controls()
    session.run_default()
    assert session.status == 'COMPLETE'
    session._widgets['shots'].value = 128
    assert session.status == 'PENDING' and '待运行配置已更新' in session._widgets['status'].value
    assert '待运行配置已更新' in session._comparison_widgets['status'].value
    assert session.current is original and session.history == [original]
    session._widgets['default'].click()
    assert session.status == 'PENDING' and session.current_config == session.default_config
    assert '默认配置已恢复' in session._widgets['status'].value
    assert digest(original.directory/'result.json') == checksum
    session.close()


def test_reset_during_run_preserves_snapshot_and_next_state(tmp_path, monkeypatch):
    session = NotebookSession('04', ROOT, tmp_path/'runs', renderer=lambda *args, **kwargs: None)
    entered, release = threading.Event(), threading.Event()
    received = []
    def calculate(config):
        received.append(dict(config))
        entered.set()
        assert release.wait(10)
        return completed_view(tmp_path/'result')
    monkeypatch.setattr(session, '_calculate', calculate)
    session.controls()
    session._widgets['risk_lambda'].value = 10
    session._widgets['run'].click()
    assert entered.wait(10)
    session._widgets['default'].click()
    assert session.busy and session.status == 'RUNNING'
    assert '下次配置已更新' in session._widgets['status'].value
    assert session.current_config == session.default_config
    assert received[0]['risk_lambda'] == 10
    release.set()
    session.pending_future.result(10)
    assert session.status == 'PENDING' and not session.busy and len(session.history) == 1
    session.close()


def test_invalid_widget_value_preserves_valid_pending_snapshot(tmp_path):
    session = NotebookSession('04', ROOT, tmp_path, renderer=lambda *args, **kwargs: None)
    session.controls()
    expected = session.current_config
    session._widgets['cost_bps'].value = float('nan')
    assert session.current_config == expected and session.history == []
    assert '请核对配置字段' in session._widgets['status'].value
    session._widgets['cost_bps'].value = 50
    assert session.current_config['cost'] == .005 and session.status == 'PENDING'
    session.close()


@pytest.mark.parametrize('count', [2, 3])
def test_comparison_keeps_all_namespaced_values_and_full_identifiers(count, tmp_path, monkeypatch):
    views = [completed_view(tmp_path/str(i), i, risk_lambda=float(i+1)) for i in range(count)]
    frame = compare_runs(views)
    assert frame['配置.shots'].tolist() == [1024]*count
    assert frame['结果.shots'].tolist() == [6144]*count
    assert json.loads(frame['结果.selected_candidates'][0])[-1] == 'candidate_39'
    captured = []
    monkeypatch.setattr(presentation, 'display', lambda value: captured.append(value.data))
    displayed = presentation.show_comparison(views)
    assert displayed.equals(frame)
    shown = '\n'.join(captured)
    for title in ['共同条件', '变化参数', '计算结果', '运行身份与来源']:
        assert title in shown
    for view in views:
        assert view.run_id in shown and digest(view.directory/'result.json') in shown
    for index in range(30):
        assert '结果.metric_'+str(index) in shown
    assert 'candidate_39' in shown and '6144' in shown and '1024' in shown
    assert '配置'+chr(64+count) in shown
    assert '...' not in shown
    assert shown.count('style="table-layout:fixed;"') == 4
    assert shown.count('<col style="width:25%;">') == (4 * (count + 1) if count == 3 else 4)
    expected_width = 75 / count
    assert f'<col style="width:{expected_width:g}%;">' in shown
    captured.clear()
    presentation.table([{'ordinary': 'value'}])
    assert 'table-layout:fixed' not in captured[0] and '<colgroup>' not in captured[0]

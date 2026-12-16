"""Complete source expansion and portable byte-identical page links."""
from pathlib import Path
from urllib.parse import unquote
import hashlib
import json
import pytest
from qf_algorithm import notebook_display as display_module
from qf_algorithm.notebook_audit import source_functions


@pytest.mark.parametrize('topic', [f'{i:02}' for i in range(8)])
def test_source_records_are_complete_exact_definitions_and_constants(topic):
    records = source_functions(topic)
    names = [row['function'] for row in records]
    assert len(names) == len(set(names))
    for row in records:
        path = Path(row['file'])
        lines = path.read_text().splitlines(keepends=True)
        if row.get('kind') == 'MODULE_CONTEXT':
            expected = '\n'.join(''.join(lines[first-1:last]) for first, last in row['line_ranges'])
        else:
            expected = ''.join(lines[row['first_line']-1:row['last_line']])
        assert expected == row['source']
        assert hashlib.sha256(expected.encode()).hexdigest() == row['source_sha256']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row['file_sha256']
    if topic in {'00', '02', '04', '05', '07'}:
        assert {'qf_algorithm.quantum.evaluate_candidate', 'qf_algorithm.legacy.local_noise.simulate',
                'qf_algorithm.legacy.local_noise._kraus', 'qf_algorithm.legacy.local_noise._conjugate',
                'qf_algorithm.legacy.local_noise._matrix', 'qf_algorithm.legacy.local_noise._readout'} <= set(names)
    if topic in {'00', '02', '05', '07'}:
        assert {'qf_algorithm.legacy.quantum_features.circuit_for', 'qf_algorithm.legacy.graph_head.GraphHead',
                'qf_algorithm.legacy.quantum_worker.qas30_protocol._ridge_fit',
                'qf_algorithm.legacy.quantum_worker.qas30_protocol._ridge_predict',
                'qf_algorithm.legacy.quantum_worker.qas30_protocol._select_ridge_alpha'} <= set(names)
    if topic == '06':
        assert {'qf_algorithm.legacy.research_common.paired_inference', 'qf_algorithm.legacy.research_common.cvar95',
                'qf_algorithm.legacy.research_common.holm', 'qf_algorithm.legacy.quantum_search.paired_problem_bootstrap',
                'qf_algorithm.notebook_measurements.load_paired_measurements',
                'qf_algorithm.notebook_measurements._load_section', 'qf_algorithm.notebook_measurements._check'} <= set(names)
    if topic == '03':
        assert {'qf_algorithm.legacy.stock_finance.prepare_market',
                'qf_algorithm.legacy.stock_finance.simulate_path'} <= set(names)


def test_portable_file_links_copy_exact_bytes_and_keep_existing_snapshot(tmp_path, monkeypatch):
    asset_root = tmp_path/'portable assets'
    monkeypatch.setenv('QF_NOTEBOOK_ASSET_ROOT', str(asset_root))
    original = tmp_path/'original table.csv'
    original.write_bytes(b'x,y\n1,2\n')
    link, record = display_module.portable_asset(original, '03')
    assert link.startswith('../notebook_assets/03/')
    target = asset_root/unquote(link.removeprefix('../notebook_assets/'))
    assert target.read_bytes() == original.read_bytes()
    assert record['source_sha256'] == record['snapshot_sha256']
    assert display_module.portable_asset(original, '03') == (link, record)
    original.write_bytes(b'x,y\n3,4\n')
    changed_link, _ = display_module.portable_asset(original, '03')
    assert changed_link != link and target.read_bytes() == b'x,y\n1,2\n'


def test_source_table_links_are_clickable_and_other_text_is_escaped(tmp_path, monkeypatch):
    monkeypatch.setenv('QF_NOTEBOOK_ASSET_ROOT', str(tmp_path/'assets'))
    monkeypatch.setattr(display_module, '_CURRENT_TOPIC', '01')
    output = []
    monkeypatch.setattr(display_module, 'display', output.append)
    source = tmp_path/'example.py'
    source.write_text('value = 1\n')
    display_module.table([{'file': str(source), 'caption': '<script>fixture</script>'}])
    markup = output[-1].data
    assert 'href="../notebook_assets/01/' in markup
    assert '&lt;script&gt;fixture&lt;/script&gt;' in markup
    assert '<script>fixture</script>' not in markup

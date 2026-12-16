"""Archived paired records retain their identity and are rechecked without writes."""
import json
from pathlib import Path
import shutil
import pytest
from qf_algorithm.api import digest
from qf_algorithm.notebook_measurements import ACCEPTED_RELATIVE, load_paired_measurements

ROOT = Path(__file__).resolve().parents[4]


def test_actual_archived_paired_records_and_checks():
    result = load_paired_measurements(ROOT)
    assert len(result['hardware']['records']) == 1000
    assert len(result['cloud']['records']) == 999
    assert result['cloud']['records'].family.value_counts().to_dict() == {'message': 500, 'qaoa': 499}
    for name in ['hardware', 'cloud']:
        part = result[name]
        assert part['available'] and set(part['checks'].status) == {'PASS'}
        assert part['records'].hardware_query_id.map(type).eq(str).all()
        assert all(digest(row['path']) == row['sha256'] for row in part['sources'])
    assert set(result['paired_checks'].status) == {'PASS'}
    assert result['external_calls'] == 0


def test_optional_archives_missing_is_explicit(tmp_path):
    result = load_paired_measurements(ROOT, acceptance_root=tmp_path)
    assert not result['hardware']['available'] and not result['cloud']['available']
    assert result['hardware']['records'].empty and result['cloud']['records'].empty


@pytest.fixture
def archive_copy(tmp_path):
    source = ROOT/ACCEPTED_RELATIVE
    for name in ['output_manifest.json', 'hardware_full/analysis.json', 'hardware_full/per_circuit.csv',
                 'cloud_paired/summary.json', 'cloud_paired/per_circuit.csv']:
        target = tmp_path/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source/name, target)
    return tmp_path


def test_present_archive_hash_mismatch_fails_closed(archive_copy):
    path = archive_copy/'hardware_full/per_circuit.csv'
    path.write_bytes(path.read_bytes()+b'\n')
    with pytest.raises(ValueError, match='SHA256'):
        load_paired_measurements(ROOT, acceptance_root=archive_copy)


def test_resealed_inconsistent_point_estimate_is_detected(archive_copy):
    path = archive_copy/'hardware_full/analysis.json'
    document = json.loads(path.read_text())
    document['family_results']['message']['metrics']['hardware_vs_ideal_tv']['mean'] += .01
    path.write_text(json.dumps(document))
    manifest_path = archive_copy/'output_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    for row in manifest['files']:
        if row['path'] == 'hardware_full/analysis.json':
            row['sha256'] = digest(path)
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='hardware_vs_ideal_tv/mean'):
        load_paired_measurements(ROOT, acceptance_root=archive_copy)

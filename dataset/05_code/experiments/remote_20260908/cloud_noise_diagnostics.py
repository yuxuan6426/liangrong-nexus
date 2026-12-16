"""Freeze three bounded cloud-noise interface controls from the official SDK guide."""
from pathlib import Path
import argparse
import hashlib
import json
from research_common import write_json, utc, digest

SOURCE_COMMIT = '0d07e80a87fa65b461ec74a033f11f34150d5b1c'
SOURCE_URL = 'https://gitee.com/cq-lib/cqlib/blob/' + SOURCE_COMMIT + '/docs/guides/04-cloud-platform.ipynb'


def freeze(out, guide):
    document = json.loads(guide.read_text())
    tutorial = ''.join(document['cells'][52]['source'])
    assert '"noise_type": "bitflip"' in tutorial and '"noise_type": "phaseflip"' in tutorial
    bodies = [
        ('official_4q_bit_phase', ''.join(f'H Q{i}\nX Q{i}\n' for i in range(4)) +
         ''.join(f'M Q{i}\n' for i in range(4)), list(range(4)),
         [{'id': 0, 'noise_type': 'bitflip', 'data': {'prob': .1}},
          {'id': 1, 'noise_type': 'phaseflip', 'data': {'prob': .1}}],
         [{'noise_id': 0, 'add_type': 0, 'gates': ['h', 'x'], 'qubits': [1, 2]},
          {'noise_id': 1, 'add_type': 0, 'gates': ['x'], 'qubits': [2]}]),
        ('minimal_1q_depolarizing', 'X Q0\nM Q0\n', [0],
         [{'id': 0, 'noise_type': 'depolarizing', 'data': {'prob': .2, 'num_qubits': 1}}],
         [{'noise_id': 0, 'add_type': 0, 'gates': ['x'], 'qubits': [0]}]),
        ('minimal_1q_zero_channel', 'H Q0\nM Q0\n', [0], [], [])]
    rows = []
    for name, qcis, order, noise, rules in bodies:
        batch = {'batch_id': name, 'target': 'tianyan_swn', 'shots': 1024,
                 'circuits': [{'circuit_id': name, 'qcis': qcis, 'measurement_order': order}],
                 'noise': noise, 'rules': rules}
        path = out / 'batches' / (name + '.json')
        write_json(path, batch)
        rows.append({'batch_id': name, 'path': str(path.relative_to(out)), 'sha256': digest(path)})
    write_json(out / 'diagnostic_freeze.json', {
        'schema_version': 'qf.cloud-noise-interface-diagnostics.v1', 'created_at': utc(),
        'package_id': 'E07_sdk_noise_diagnostic_v3', 'batches': rows,
        'source_url': SOURCE_URL, 'source_commit': SOURCE_COMMIT, 'guide_sha256': digest(guide),
        'source_cells': [49, 50, 52], 'implementation_sha256': digest(__file__),
        'selection_basis': 'Official four-qubit example, single-gate depolarizing, and zero-channel service control.',
        'shots_per_circuit': 1024, 'circuits': 3, 'total_shots': 3072,
        'submit_requests': 3, 'concurrency': 1, 'query_cadence_seconds': 60,
        'purpose': 'Provider interface and execution diagnosis',
        'stopping_rule': 'Each frozen request is sent once. Preserve known terminal failures and unknown outcomes under their original identities.'})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--guide', type=Path, required=True)
    a = p.parse_args()
    freeze(a.output, a.guide)

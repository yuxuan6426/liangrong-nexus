"""Rebuild seven frozen controls with cqlib; no network operations."""
from pathlib import Path
import json
import math
from cqlib import Circuit
from cqlib.simulator import StatevectorSimulator
import cloud_sdk as sdk


def compile_controls(cloud, output):
    definitions = [
        ('controls', 'control_x', [('x', 0)], 1),
        ('controls', 'control_rx', [('rx', 0, math.pi)], 1),
        ('controls', 'control_ry', [('ry', 0, math.pi)], 1),
        ('controls', 'control_rz', [('rz', 0, 0.0)], 1),
        ('controls', 'control_cz', [('cz', 0, 1)], 2),
        ('controls', 'control_cz_spectator', [('x', 2), ('cz', 0, 1)], 3),
        ('diagnostic_v2', 'explicit_x', [('x', 0)], 1),
    ]
    batches, evidence, expected = [], [], {}
    for parent, bid, instructions, qubits in definitions:
        path = cloud / parent / 'batches' / (bid + '.json')
        batch = sdk.read_json(path)
        original = batch['circuits'][0]
        circuit = Circuit(qubits)
        for name, *args in instructions:
            getattr(circuit, name)(*args)
        circuit.measure(list(range(qubits)))
        qcis = circuit.qcis.rstrip('\r\n')
        sdk.require(Circuit.load(qcis).qcis == qcis, 'OFFICIAL_QCIS_ROUNDTRIP')
        # Decimal spelling may vary (0 vs 0.0); ordered operations must not.
        def normalized(text):
            rows = []
            for line in text.splitlines():
                tokens = line.split()
                rows.append([float(t) if i and not t.startswith('Q') else t
                             for i, t in enumerate(tokens)])
            return rows
        sdk.require(normalized(qcis) == normalized(original['qcis']), 'ORDERED_GATE_OR_ANGLE_CHANGED')
        sdk.require(sdk.measurement_order(qcis, 6) == original['measurement_order'], 'RECOMPILE_MEASUREMENT_ORDER')
        before = StatevectorSimulator(Circuit.load(original['qcis']), omp_threads=1).probs()
        after = StatevectorSimulator(Circuit.load(qcis), omp_threads=1).probs()
        error = max(abs(before[k] - after[k]) for k in before)
        sdk.require(error <= 1e-12, 'RECOMPILE_IDEAL_EQUIVALENCE')
        revised = json.loads(json.dumps(batch))
        revised['circuits'][0]['qcis'] = qcis
        sdk.require(revised['noise'] == batch['noise'] and revised['rules'] == batch['rules'], 'NOISE_LOCATION_CHANGED')
        batches.append(revised)
        expected[original['circuit_id']] = sdk.read_json(cloud / parent / 'manifest.json')['control_expected_probabilities'][original['circuit_id']]
        evidence.append({'batch_id': bid, 'parent_batch_path': str(path), 'parent_batch_sha256': sdk.digest(path.read_bytes()),
                         'circuit_id': original['circuit_id'], 'logical_instructions': instructions,
                         'parent_qcis_sha256': sdk.digest(original['qcis'].encode()), 'qcis_sha256': sdk.digest(qcis.encode()),
                         'qcis': qcis, 'byte_identical_to_parent': qcis == original['qcis'],
                         'measurement_order': original['measurement_order'], 'ideal_max_error': float(error),
                         'ordered_gates_and_noise_unchanged': True, 'terminal_newline': False})
    result = {'schema_version': 'qf.control-recompilation.v1', 'status': 'PASS', 'created_at': sdk.utc().isoformat(),
              'compiler': 'cqlib.Circuit gate construction and Circuit.load(qcis).qcis roundtrip',
              'sdk': sdk.sdk_identity(), 'compiler_sha256': sdk.digest(Path(__file__).read_bytes()),
              'circuits': evidence, 'compiled_count': 7, 'external_calls': 0,
              'conclusion': 'No demonstrated compilation defect; fresh SDK compilation preserves ordered gate and noise semantics.'}
    sdk.write_once(output, result)
    return batches, expected, result

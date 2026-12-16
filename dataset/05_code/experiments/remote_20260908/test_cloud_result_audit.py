import unittest
import hashlib
import json
from pathlib import Path
import tempfile
from cloud_result_audit import count_vector, terminal_failures, canonical, TianYanPlatform


class AxisTests(unittest.TestCase):
    def test_asymmetric_permuted_measurement_axis(self):
        actual = count_vector({'bitstring_columns_left_to_right': [2, 0, 1],
            'counts': {'100': 7, '011': 3}, 'shots': 10}, [2, 1, 0])
        self.assertEqual(actual.tolist(), [0, 0, 0, 3, 7, 0, 0, 0])

    def test_shots_change_is_detected(self):
        with self.assertRaises(AssertionError):
            count_vector({'bitstring_columns_left_to_right': [0], 'counts': {'0': 4}, 'shots': 5}, [0])

    def test_bad_axis_or_nonpositive_shots_is_rejected(self):
        for columns, axis, shots in [([0, 1], [0, 0], 2), ([0], [0, 0], 2), ([0], [0], 0), ([0], [0], True)]:
            with self.subTest(columns=columns, axis=axis, shots=shots):
                with self.assertRaises(AssertionError):
                    count_vector({'bitstring_columns_left_to_right': columns, 'counts': {'0'*len(columns): 2}, 'shots': shots}, axis)


class FailureLineageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'reads').mkdir()
        self.ids = ['2097053935614459905', '2097053936168108033']
        self.package = 'a'*64
        self.write(self.root / 'ledger.json', {'package_sha256': self.package, 'batches': {
            'swn_fixture': {'query_ids': self.ids, 'state': 'QUERY_ID_PERSISTED', 'shots': 2048}}})
        self.raw = self.root / 'reads/000001.raw.json'
        self.write(self.raw, {'code': 1, 'msg': ','.join(self.ids)+'运行失败'})

    @staticmethod
    def write(path, value):
        path.write_bytes(canonical(value))

    def bind(self, request_sha=None):
        expected = hashlib.sha256(canonical({'query_ids': self.ids})).hexdigest()
        intent = {'action': 'QUERY', 'request_sha256': request_sha or expected,
                  'path': TianYanPlatform.QUERY_EXP_PATH, 'package_sha256': self.package}
        self.write(self.root / 'reads/000001.intent.json', intent)
        self.write(self.root / 'reads/000001.receipt.json', dict(intent, http_status=200,
            response_sha256=hashlib.sha256(self.raw.read_bytes()).hexdigest()))

    def test_failure_requires_exact_query_intent_not_message_only(self):
        self.assertEqual(terminal_failures(self.root), [])
        self.bind(request_sha='b'*64)
        self.assertEqual(terminal_failures(self.root), [])
        self.bind()
        rows = terminal_failures(self.root)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['query_ids'], self.ids)
        self.assertEqual(rows[0]['result_shots'], 0)

    def test_bound_failure_rejects_modified_raw_bytes(self):
        self.bind()
        self.write(self.raw, {'code': 1, 'msg': ','.join(self.ids)+'运行失败 altered'})
        with self.assertRaises(AssertionError):
            terminal_failures(self.root)


if __name__ == '__main__':
    unittest.main()

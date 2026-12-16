import hashlib
from pathlib import Path
import tempfile
import unittest
from materialize_hardware_package import extract_qcis


class MaterializeHardwareTests(unittest.TestCase):
    def test_preserves_exponent_and_final_newline_bytes(self):
        text = 'RY Q0 8.456760841760356e-10\nM Q0\n'
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'circuit.qcis'
            row = extract_qcis({'qcis': text}, p, hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(p.read_bytes(), text.encode())
            self.assertEqual(row['bytes'], len(text.encode()))
            with self.assertRaises(FileExistsError):
                extract_qcis({'qcis': text}, p, row['sha256'])

    def test_rejects_parent_payload_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'circuit.qcis'
            with self.assertRaises(ValueError):
                extract_qcis({'qcis': 'X Q0\n'}, p, '0' * 64)
            self.assertFalse(p.exists())


if __name__ == '__main__':
    unittest.main()

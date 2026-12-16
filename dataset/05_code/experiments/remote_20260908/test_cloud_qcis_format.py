"""Regression coverage for cloud QCIS line endings and CX-to-CZ semantics."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cloud_native import cx_to_cz
from quantum_search import sdk_probabilities


class CloudQcisFormatTests(unittest.TestCase):
    def test_cloud_payload_has_no_terminal_empty_line(self):
        instructions = "X Q0\nM Q0"
        for ending in ("", "\n", "\n\n", "\r\n", "\r\n\r\n"):
            with self.subTest(ending=repr(ending)):
                result = cx_to_cz(instructions + ending)
                self.assertEqual(result, instructions)
                self.assertFalse(result.endswith(("\r", "\n")))

    def test_native_zero_removes_only_line_ending_and_keeps_both_noisy_x_gates(self):
        original = ("\n".join(f"RZ Q{q} 0" for q in range(6)) +
                    "\nX Q0\nX Q0\n" + "\n".join(f"M Q{q}" for q in range(6)) + "\n")
        result = cx_to_cz(original)
        self.assertEqual(result, original[:-1])
        self.assertEqual(result.splitlines().count("X Q0"), 2)
        self.assertEqual(result.splitlines()[-6:], [f"M Q{q}" for q in range(6)])

    def test_cx_expansion_preserves_control_target_gate_order_and_numeric_text(self):
        original = ("RZ Q5 8.456760841760356e-10\nX Q0\nCX Q5 Q0\n"
                    "RZ Q0 -0.0\nCX Q0 Q5\nX Q0\nM Q5\nM Q0\n")
        expected = ("RZ Q5 8.456760841760356e-10\nX Q0\n"
                    "H Q0\nCZ Q5 Q0\nH Q0\nRZ Q0 -0.0\n"
                    "H Q5\nCZ Q0 Q5\nH Q5\nX Q0\nM Q5\nM Q0")
        self.assertEqual(cx_to_cz(original), expected)

    def test_crlf_normalization_and_repeated_conversion_are_stable(self):
        original = "H Q0\r\nCX Q0 Q1\r\nM Q0\r\nM Q1\r\n\r\n"
        expected = "H Q0\nH Q1\nCZ Q0 Q1\nH Q1\nM Q0\nM Q1"
        result = cx_to_cz(original)
        self.assertEqual(result, expected)
        self.assertEqual(cx_to_cz(result), result)
        self.assertNotIn("\r", result)

    def test_sdk_probabilities_match_before_and_after_cx_conversion(self):
        bodies = (
            "H Q0\nCX Q0 Q1\n",
            "RY Q5 0.371\nRX Q0 -0.42\nCX Q5 Q0\nRZ Q0 0.283\n"
            "H Q5\nCX Q0 Q5\n",
            "X Q0\nX Q0\nRY Q0 0.713\nH Q1\nCX Q0 Q1\nRY Q1 -0.317\n"
            "CX Q1 Q0\n",
        )
        # The production reference helper requires the complete logical Q0..Q5 axis.
        prefix = "".join(f"RZ Q{q} 0\n" for q in range(6))
        for number, body in enumerate(bodies):
            with self.subTest(circuit=number):
                order = reversed(range(6)) if number == 1 else range(6)
                original = prefix + body + "".join(f"M Q{q}\n" for q in order)
                converted = cx_to_cz(original)
                _, before = sdk_probabilities(original)
                _, after = sdk_probabilities(converted)
                np.testing.assert_allclose(after, before, rtol=0, atol=1e-12)
                self.assertFalse(converted.endswith(("\r", "\n")))


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path
import numpy as np
from bridge import qubo, ising, solve, exhaustive
from research_common import Budget, cvar95, paired_inference, holm


class ScientificContractTests(unittest.TestCase):
    def test_two_asset_closed_form_objective(self):
        mu = np.array([.03, .01]); sigma = np.diag([.04, .01]); previous = np.array([1., 0.])
        q, offset = qubo(mu, sigma, 1, .5, .001, previous)
        h, j, shift = ising(q, offset)
        for x, expected in [(np.array([1., 0.]), -.01), (np.array([0., 1.]), -.003)]:
            self.assertAlmostEqual(x @ q @ x + offset, expected)
            z = 1 - 2*x
            self.assertAlmostEqual(h @ z + z @ j @ z + shift, expected)

    def test_all_untradable_yields_cash(self):
        x, meta = solve(np.zeros(6), np.eye(6), 3, 1, .001, np.zeros(6), eligible=np.zeros(6, dtype=bool))
        self.assertEqual(x.sum(), 0)
        self.assertEqual(meta['cash_slots'], 3)

    def test_fractional_cvar_mass(self):
        self.assertAlmostEqual(cvar95(np.arange(21.)), (20 + .05*19)/1.05)
        self.assertAlmostEqual(cvar95(np.arange(100.)), 97.)

    def test_paired_seed_endpoint_order(self):
        a = np.zeros((100, 2)); a[-5:, 0] = 2; a[:5, 1] = 2
        b = np.zeros_like(a)
        result = paired_inference(a, b, 5, 'cvar95', replicates=99)
        self.assertEqual(result['effect'], 2.)
        self.assertEqual(result['n_dates'], 100)
        self.assertEqual(result['n_seeds'], 2)
        family = holm([{'p_raw': .01}, {'p_raw': .03}, {'p_raw': .2}])
        self.assertEqual([r['p_holm'] for r in family], [.03, .06, .2])

    def test_development_cannot_consume_final_reservation(self):
        with tempfile.TemporaryDirectory() as temporary:
            budget = Budget(Path(temporary), {'cpu_seconds': 100, 'analytic_calls': 10},
                {'development': {'cpu_seconds': 20, 'analytic_calls': 2}, 'final': {'cpu_seconds': 80, 'analytic_calls': 8}})
            with self.assertRaisesRegex(ValueError, 'PHASE_BUDGET'):
                budget.admit('candidate', 'development', {'cpu_seconds': 1, 'analytic_calls': 3})
            budget.admit('final', 'final', {'cpu_seconds': 1, 'analytic_calls': 8})
            budget.finish('final', {'analytic_calls': 8})


if __name__ == '__main__':
    unittest.main()

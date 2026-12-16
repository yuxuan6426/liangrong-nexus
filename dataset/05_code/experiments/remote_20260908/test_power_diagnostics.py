import unittest
import numpy as np
from power_diagnostics import planning, resample_indices


class PowerDiagnosticsTests(unittest.TestCase):
    def test_resampling_uses_source_axis_for_longer_planning_horizon(self):
        index = resample_indices(np.random.default_rng(17), 13, 756, 5)
        self.assertEqual(len(index), 756)
        self.assertTrue(np.all((index >= 0) & (index < 13)))

    def test_identical_paths_have_zero_paired_variation(self):
        x = np.random.default_rng(19).normal(.001, .02, (240, 5))
        r = planning(x, x, 5, 'cvar95', 3, replicates=100, grid=[126])
        row = r['sample_length_grid'][0]
        self.assertEqual(row['standard_error'], 0)
        self.assertIsNone(row['power_at_design_improvement'])
        self.assertIsNone(row['grid_mde80'])
        self.assertEqual(row['planning_status'], 'DEGENERATE_PAIRED_VARIATION')
        self.assertAlmostEqual(row['tail_mass_per_seed'], 6.3)
        self.assertEqual(r['effective_n_diagnostic']['effective_n'], None)

    def test_scale_and_shift_are_development_bound(self):
        rng = np.random.default_rng(23)
        b = abs(rng.normal(.02, .01, (240, 5)))
        a = b + rng.normal(0, .003, b.shape)
        r = planning(a, b, 5, 'mean', 4, replicates=100, grid=[126, 252])
        self.assertAlmostEqual(r['design_effect_absolute'], .05 * b.mean())
        self.assertEqual(r['sample_length_grid'][0]['family_planning_alpha'], .0125)
        self.assertTrue(all(0 <= row['power_at_design_improvement'] <= 1 for row in r['sample_length_grid']))


if __name__ == '__main__':
    unittest.main()

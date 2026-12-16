"""Figure interface checks using synthetic analysis fixtures only."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import plot_hardware_matched as plot


def fixture(cloud=True):
    keys=['finite_vs_ideal_tv','hardware_vs_ideal_tv','hardware_vs_local_noise_tv']
    if cloud:
        keys+=['cloud_noise_vs_local_noise_tv']
    metrics={k:{'mean':.2,'conditional_ci95':[.15,.25]} for k in keys}
    qaoa=dict(metrics)
    for name in ['ideal','finite','local_noise','cloud_noise','hardware']:
        qaoa[name+'_feasible_k3']={'mean':.7,'conditional_ci95':[.65,.75]}
    return {'state':'COMPLETED','circuit_count':1000,
        'scope':'HARDWARE_LOCAL_AND_CLOUD' if cloud else 'HARDWARE_AND_LOCAL_ONLY',
        'family_results':{'message':{'metrics':metrics},'qaoa':{'metrics':qaoa}},
        'records':[{'family':'message' if i<500 else 'qaoa',
                    'compiled_two_qubit_count':29 if i<500 else 180,'hardware_vs_ideal_tv':.2}
                   for i in range(1000)]}


class PlotTests(unittest.TestCase):
    def test_cloud_metric_included_and_missing_cloud_summary_rejected(self):
        data=fixture()
        self.assertIn('cloud_noise_vs_local_noise_tv',plot.comparison_series(data)[0])
        self.assertEqual(len(plot.comparison_series(fixture(False))[0]),3)
        del data['family_results']['qaoa']['metrics']['cloud_noise_vs_local_noise_tv']
        with self.assertRaises(AssertionError):plot.comparison_series(data)

    def test_cloud_figures_use_explicit_paths_and_preserve_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'synthetic_analysis.json'
            source.write_text(json.dumps(fixture()))
            before=source.read_bytes()
            output=root/'figures'
            with contextlib.redirect_stdout(io.StringIO()):
                manifest=plot.plot_analysis(source,output)
            self.assertEqual(source.read_bytes(),before)
            self.assertEqual(len(manifest['files']),6)
            self.assertTrue(manifest['includes_cloud_comparison'])
            self.assertIn('Cloud noise / local density',(output/'matched_distances.svg').read_text())
            self.assertIn('Cloud noise',(output/'qaoa_feasible_probability.svg').read_text())
            for name,digest in manifest['files'].items():
                self.assertEqual(hashlib.sha256((output/name).read_bytes()).hexdigest(),digest)
            with self.assertRaises(FileExistsError):plot.plot_analysis(source,output)


if __name__=='__main__':unittest.main()

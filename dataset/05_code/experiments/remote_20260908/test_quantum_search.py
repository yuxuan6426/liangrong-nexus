"""Small deterministic mathematical and local SDK contracts; no research run or network."""
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from scipy.linalg import expm
import quantum_search as q


def problem():
    rng = np.random.default_rng(208)
    load = rng.normal(size=(6, 3))*.03
    return dict(mu=[.02,.03,.01,.04,.02,-.01], sigma=(load@load.T+np.eye(6)*.001).tolist(),
                previous=[1/3]*3+[0.]*3, k=3, cost=.001, **{'lambda':1.})


def reference_qaoa(instance, spec, angles):
    """Independent dense XY Hamiltonians and diagonal original objective, only six qubits."""
    _, costs, _, _, _ = q.energies(instance)
    state = np.zeros(64, complex); state[7] = 1
    scale = max(np.ptp(costs[q.FEASIBLE]), 1e-12)
    for layer in range(spec['depth']):
        gamma, beta = angles[2*layer:2*layer+2]
        state *= np.exp(-1j*gamma*costs/scale)
        for i,j in spec['mixer_edges']:
            hxy = np.zeros((64,64))
            for b in range(64):
                if ((b>>i)&1) != ((b>>j)&1):
                    hxy[b^(1<<i)^(1<<j), b] = 1
            state = expm(-1j*beta*hxy)@state
    return abs(state)**2


class SearchTests(unittest.TestCase):
    def test_bridge_all_64_and_penalty(self):
        _, c, penalized, optimum, penalty = q.energies(problem())
        self.assertEqual(int(q.FEASIBLE.sum()),20)
        self.assertTrue((penalized[~q.FEASIBLE] > optimum).all())
        self.assertGreater(penalty, 0)
        np.testing.assert_array_equal(c[q.FEASIBLE],penalized[q.FEASIBLE])

    def test_sdk_qaoa_matches_independent_hamiltonian(self):
        for index in [0,13]:
            spec=q.candidate_catalog()[index]
            angles=np.arange(2*spec['depth'])*.21+.38
            _,p=q.sdk_probabilities(q.qaoa_qcis(problem(),spec,angles))
            np.testing.assert_allclose(p,reference_qaoa(problem(),spec,angles),atol=2e-12)
            self.assertLess(p[~q.FEASIBLE].sum(),1e-12)

    def test_ideal_density_matches_actual_sdk(self):
        c=q.qaoa_qcis(problem(),q.candidate_catalog()[0],[.3,.7])
        _,p=q.sdk_probabilities(c)
        d=q.noisy_probabilities(c,q.noise_catalog()[0])
        np.testing.assert_allclose(p,d,atol=1e-12)

    def test_sdk_bit_order_and_sampling(self):
        sim,p=q.sdk_probabilities('X Q0\nM Q0\nM Q1\nM Q2\nM Q3\nM Q4\nM Q5\n')
        self.assertEqual(p[1],1)
        self.assertEqual(q.sample_sdk(sim,256,17),{'000001':256})
        sim,p=q.sdk_probabilities('RZ Q5 0\nX Q0\nM Q0\nM Q1\nM Q2\nM Q3\nM Q4\nM Q5\n')
        self.assertEqual(p[1],1)
        self.assertEqual(q.sample_sdk(sim,256,17),{'000001':256})

    def test_noisy_distribution_and_zero_feasible_samples(self):
        c=q.qaoa_qcis(problem(),q.candidate_catalog()[0],[.3,.7])
        d=q.noisy_probabilities(c,q.noise_catalog()[-1])
        self.assertAlmostEqual(d.sum(),1)
        self.assertGreater(d[~q.FEASIBLE].sum(),0)
        _,v,p,o,_=q.energies(problem())
        m=q.count_metrics({'000000':1024},v,p,o)
        self.assertIsNone(m['conditional_feasible_gap'])
        self.assertGreater(m['penalized_expected_gap'],0)

    def test_optimizer_actual_sdk_evaluation_cap(self):
        theta,record=q.optimize(problem(),q.candidate_catalog()[0],1701,cpu_limit=10)
        self.assertEqual(len(theta),2)
        self.assertLessEqual(record['analytic_evolutions'],100)
        self.assertTrue(np.isfinite(record['normalized_training_gap']))

    def test_candidate_id_and_graph_connectivity(self):
        catalog=q.candidate_catalog()
        self.assertEqual(len({x['candidate_id'] for x in catalog}),30)
        self.assertEqual(len({q.identity(x) for x in catalog}),30)
        for row in catalog:
            seen={0}
            for _ in range(6):
                for a,b in row['mixer_edges']:
                    if a in seen or b in seen: seen.update([a,b])
            self.assertEqual(seen,set(range(6)))

    def test_actual_five_window_time_boundary(self):
        dates=pd.bdate_range('2019-01-01',periods=200).strftime('%Y-%m-%d').tolist()
        assets=[f'A{i}' for i in range(6)]
        rows=[]
        for index in range(190):
            for a,asset in enumerate(assets):
                for day in range(1,6):
                    rows.append(dict(signal_date=dates[index],asset_id=asset,trade_date=dates[index+day],
                        entry_date=dates[index+1],exit_date=dates[index+5],return_fixed_contract=.001*(a+1),ts_code=asset+'FIXED'))
        bases=q.base_instances(pd.DataFrame(rows),assets)
        self.assertEqual(len(bases),9)
        for base in bases:
            self.assertEqual(base['history_observations'],126)
            self.assertLessEqual(base['latest_history_exit'],base['anchor_date'])
            np.testing.assert_allclose(base['mu'],[(1+.001*(a+1))**5-1 for a in range(6)],atol=1e-12)

    def test_bad_counts_and_parameters_fail(self):
        _,v,p,o,_=q.energies(problem())
        with self.assertRaises(ValueError): q.count_metrics({'000000':True},v,p,o)
        with self.assertRaises(ValueError): q.qaoa_qcis(problem(),q.candidate_catalog()[0],[np.nan,1])

    def test_bootstrap_identity_and_holm(self):
        values=np.arange(8,dtype=float)
        r=q.paired_problem_bootstrap(values,values)
        self.assertEqual(r['effect'],0)
        self.assertEqual(r['p_raw'],1)
        self.assertEqual(r['n_problem_units'],8)

    def test_protocol_resource_arithmetic(self):
        self.assertEqual(27*3*5*sum(q.SHOTS),2177280)
        self.assertEqual((30*3+8*3*5*5)*4*1024,2826240)
        self.assertLessEqual(405*180+13500,24*3600)
        self.assertLessEqual(690*240+7200,48*3600)

    def test_real_sdk_unit_receipt_and_single_directory_owner(self):
        instance=dict(problem(),instance_id='FIXTURE',base_id='F0')
        job={'job_id':'fixture_e05','experiment':'E05','instance_id':'FIXTURE','depth':1,'seed':1701,
             'cpu_seconds_cap':180,'quantum_shots_cap':5376,'classical_draws_cap':5376}
        doc={'schema_version':'qf.e05-e06-freeze.v1','implementation':[],'packages':{},'jobs':[job],
             'instances':[instance],'candidate_catalog':q.candidate_catalog(),'campaign_id':'LOCAL_CONTRACT_FIXTURE',
             'workspace_commit':'0'*40,'source_commit':'0'*40,'data_epoch':'FIXTURE','task_id':'SYNTHETIC_CONTRACT',
             'execution_mode':'LOCAL_CQLIB_STATEVECTOR_PLUS_EXPLICIT_DENSITY_CHANNELS'}
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'freeze.json';q.write_json(path,doc)
            result=q.run_job(path,Path(td)/'units','fixture_e05')
            self.assertEqual(result['status'],'COMPLETE')
            items=q.results_for(doc,path,Path(td)/'units',lambda j:True)
            self.assertEqual(len(items),1)
            self.assertEqual(sum(r['quantum']['shots'] for r in items[0][1]['records']),5376)
            with self.assertRaises(FileExistsError):q.run_job(path,Path(td)/'units','fixture_e05')

    def test_phase_cpu_reservation_admits_initialization(self):
        with tempfile.TemporaryDirectory() as td:
            budget=q.phase_budget(Path(td)/'summary.json',10)
            budget.finish('phase',{})
            ledger=json.loads(budget.path.read_text())
            self.assertFalse(ledger['active'])
            self.assertLess(ledger['used']['cpu_seconds'],10)

    def test_e06_real_ideal_and_density_unit(self):
        instance=dict(problem(),instance_id='FIXTURE',base_id='F0')
        job={'job_id':'fixture_e06','experiment':'E06','role':'development','candidate_id':'qas_00',
             'instance_id':'FIXTURE','seed':1601,'cpu_seconds_cap':240,'quantum_shots_cap':4096}
        doc={'schema_version':'qf.e05-e06-freeze.v1','implementation':[],'packages':{},'jobs':[job],
             'instances':[instance],'candidate_catalog':q.candidate_catalog(),'noise_profiles':q.noise_catalog(),
             'campaign_id':'LOCAL_CONTRACT_FIXTURE','workspace_commit':'0'*40,'source_commit':'0'*40,
             'data_epoch':'FIXTURE','task_id':'SYNTHETIC_CONTRACT',
             'execution_mode':'LOCAL_CQLIB_STATEVECTOR_PLUS_EXPLICIT_DENSITY_CHANNELS'}
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'freeze.json';q.write_json(path,doc)
            q.run_job(path,Path(td)/'units','fixture_e06')
            result=q.results_for(doc,path,Path(td)/'units',lambda j:True)[0][1]
            self.assertEqual(len(result['records']),4)
            self.assertEqual(sum(r['metrics']['shots'] for r in result['records']),4096)
            self.assertEqual(result['records'][0]['sampling_backend'],'CQLIB_STATEVECTOR_SAMPLE')
            self.assertEqual(result['records'][1]['sampling_backend'],'NUMPY_MULTINOMIAL_EXPLICIT_DENSITY')


if __name__=='__main__': unittest.main()

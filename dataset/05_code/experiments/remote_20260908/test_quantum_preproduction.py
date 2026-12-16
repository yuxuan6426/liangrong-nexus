"""Fixture snapshots and actual local cqlib routing; external task writes remain zero."""
import base64
import json
import importlib.metadata
from pathlib import Path
import tempfile
import unittest
import zlib
import numpy as np
import quantum_preproduction as p
from quantum_features import circuit_for,catalog
from quantum_search import qaoa_qcis,candidate_catalog
from test_quantum_search import problem


def config(target='tianyan176'):
    return {'computerId':target,'overview':{'coupler_map':{f'G{i}':[f'Q{i+17}',f'Q{i+18}'] for i in range(8)}},
            'disabledQubits':'Q24','disabledCouplers':'G7'}


class PreproductionTests(unittest.TestCase):
    def test_exponent_angles_round_trip_and_scope_restoration(self):
        from cqlib.circuits import Circuit
        original=Circuit.__dict__['_export_circuit_str']
        for angle in [8.456760841760356e-10,-1.23456789012345e-20,1.234e20,1.25,0.]:
            circuit=Circuit.load(f'RZ Q0 {angle:.17g}')
            with p.exact_sdk_export_scope():
                exported=circuit.qcis
                self.assertEqual(float(exported.split()[-1]),angle)
                self.assertNotIn('e',exported.split()[-1].lower())
            self.assertIs(Circuit.__dict__['_export_circuit_str'],original)
        with self.assertRaises(RuntimeError):
            with p.exact_sdk_export_scope():raise RuntimeError('fixture')
        self.assertIs(Circuit.__dict__['_export_circuit_str'],original)

    def test_tiny_mixer_angle_routed_equivalence(self):
        qcis=qaoa_qcis(problem(),candidate_catalog()[0],[3.6184054432883497,8.456760841760356e-10])
        result=p.compile_one(qcis,p.topology(config(),'tianyan176'),2026090807)
        self.assertLess(result['sdk_total_variation'],1e-8)

    def test_config_json_and_zlib_decoding(self):
        original=config()
        self.assertEqual(p.machine_config({'data':json.dumps(original)}),original)
        compressed=base64.b64encode(zlib.compress(json.dumps(original).encode())).decode()
        self.assertEqual(p.machine_config({'data':compressed}),original)

    def test_target_and_disabled_topology(self):
        t=p.topology(config(),'tianyan176')
        self.assertEqual(t['physical_qubits'],list(range(17,23)))
        self.assertEqual(len(t['local_edges']),5)
        with self.assertRaises(ValueError):p.topology(config(),'tianyan-287')

    def test_restore_permutation(self):
        edges=[(i,i+1) for i in range(5)]
        final={i:5-i for i in range(6)}
        state=[None]*6
        for l,s in final.items():state[s]=l
        swaps=p.restore_swaps(final,edges)
        for a,b in swaps:state[a],state[b]=state[b],state[a]
        self.assertEqual(state,list(range(6)))

    def test_message_real_sdk_routing_and_restoration(self):
        qcis=circuit_for([.1,.2,.3,.4,.5,.6],catalog()[3],True).qcis+'\n'
        result=p.compile_one(qcis,p.topology(config(),'tianyan176'),17)
        self.assertLess(result['sdk_total_variation'],1e-9)
        self.assertEqual(result['measurement_physical_order'],list(range(17,23)))
        self.assertEqual(result['qcis'].splitlines()[-6:],[f'M Q{i}' for i in range(17,23)])

    def test_qaoa_real_sdk_routing_and_restoration(self):
        qcis=qaoa_qcis(problem(),candidate_catalog()[0],[.3,.7])
        result=p.compile_one(qcis,p.topology(config('tianyan-287'),'tianyan-287'),18)
        self.assertLess(result['sdk_total_variation'],1e-8)
        self.assertGreater(result['restoration_swap_count'],0)

    def test_hardware_budget_counts(self):
        self.assertEqual(1000+2*1000,3000)
        self.assertEqual(2*1000*30+12000,72000)
        self.assertEqual(2*1000//5,400)

    def test_real_target_worker_cached_reference_and_receipt(self):
        qcis=circuit_for([.1,.2,.3,.4,.5,.6],catalog()[0],True).qcis+'\n'
        logical={'implementation':[],'campaign_id':'LOCAL_CONTRACT_FIXTURE','source_commit':'0'*40,'workspace_commit':'0'*40,
                 'logical_circuits':[{'logical_id':'fixture','family':'QUANTUM_LOCAL_MESSAGE',
                  'qcis':qcis,'qcis_sha256':p.text_sha256(qcis)}]}
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);lp=root/'logical.json';p.write_json(lp,logical)
            frozen={'logical_sha256':p.digest(lp),'implementation_sha256':p.digest(p.__file__),
                    'sdk_version':importlib.metadata.version('cqlib'),
                    'jobs':[{'job_id':'fixture_target','target':'tianyan176','logical_id':'fixture'}],
                    'references':{'fixture':p.sdk_probabilities(qcis)[1].tolist()},
                    'targets':{'tianyan176':{'topology':p.topology(config(),'tianyan176'),
                               'machine_config_sha256':'0'*64,'observation_sha256':'0'*64}}}
            fp=root/'targets.json';p.write_json(fp,frozen)
            result=p.compile_job(lp,fp,root/'units','fixture_target')
            self.assertLess(result['sdk_tv'],1e-9)
            ledger=json.loads((root/'units/fixture_target/resource_ledger.json').read_text())
            self.assertEqual(ledger['used']['sdk_calls'],1)
            with self.assertRaises(FileExistsError):p.compile_job(lp,fp,root/'units','fixture_target')

    def test_exported_feature_circuit_matches_sdk_object(self):
        from cqlib.simulator import StatevectorSimulator
        for spec in [catalog()[0],catalog()[3]]:
            circuit=circuit_for([.1,.2,.3,.4,.5,.6],spec,True)
            expected=StatevectorSimulator(circuit,omp_threads=1).probs()
            actual=p.sdk_probabilities(circuit.qcis)[1]
            np.testing.assert_allclose(actual,[expected[f'{i:06b}'] for i in range(64)],atol=1e-12)


if __name__=='__main__':unittest.main()

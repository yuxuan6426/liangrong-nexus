"""Focused offline checks for matched physical-circuit references; no provider calls."""
import math
from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hardware_matched_local as m

class MatchedReferencesTests(unittest.TestCase):
    def test_joint_reset_is_not_two_independent_resets(self):
        rho=np.zeros((4,4),complex); rho[0,0]=1
        joint=m.reset_channel(rho,(0,1),.2,2)
        np.testing.assert_allclose(np.diag(joint).real,[.85,.05,.05,.05],atol=1e-14)
        independent=m.reset_channel(m.reset_channel(rho,(0,),.2,2),(1,),.2,2)
        np.testing.assert_allclose(np.diag(independent).real,[.81,.09,.09,.01],atol=1e-14)
        self.assertGreater(np.max(abs(joint-independent)),.039)

    def test_partial_reset_preserves_rest_marginal_and_trace(self):
        rng=np.random.default_rng(1701); v=rng.normal(size=8)+1j*rng.normal(size=8); v/=np.linalg.norm(v)
        rho=np.outer(v,v.conj())
        reset=m.reset_channel(rho,(0,2),1.,3)
        reduced=np.zeros((2,2),complex)
        for a in range(2):
            for b in range(2):
                reduced[a,b]=sum(rho[(x&1)+(a<<1)+((x>>1)<<2),(x&1)+(b<<1)+((x>>1)<<2)] for x in range(4))
        expected=np.zeros((8,8),complex)
        for i in range(8):
            for j in range(8):
                if (i&5)==(j&5): expected[i,j]=reduced[(i>>1)&1,(j>>1)&1]/4
        np.testing.assert_allclose(reset,expected,atol=1e-14)
        self.assertAlmostEqual(np.trace(reset).real,1.)

    def test_one_single_gate_one_noise_event(self):
        ideal,noisy,_=m.simulate("X Q0\nM Q0",single_probability=.2,qubits=1)
        np.testing.assert_allclose(ideal,[0,1],atol=1e-14)
        np.testing.assert_allclose(noisy,[.1,.9],atol=1e-14)

    def test_cz_one_joint_noise_event(self):
        ideal,noisy,_=m.simulate("CZ Q0 Q1\nM Q0\nM Q1",single_probability=0,two_probability=.2,qubits=2)
        np.testing.assert_allclose(ideal,[1,0,0,0],atol=1e-14)
        np.testing.assert_allclose(noisy,[.85,.05,.05,.05],atol=1e-14)

    def test_canonicalize_preserves_gate_count_order_and_half_rotation_angle(self):
        header=[1,2,8,9,15,16]
        source="Y2M Q2\nCZ Q9 Q2\nY2P Q2\nX2P Q1\nX2M Q16\n"+"\n".join(f"M Q{q}" for q in header)+"\n"
        r=m.canonicalize(source,header)
        self.assertFalse(r["qcis_no_terminal_newline"].endswith(("\n","\r")))
        ops,order=m.parse(r["qcis_no_terminal_newline"])
        self.assertEqual([(g,q) for g,q,_ in ops],[("RY",(1,)),("CZ",(3,1)),("RY",(1,)),("RX",(0,)),("RX",(5,))])
        np.testing.assert_allclose([a for _,_,a in ops if a is not None],[-math.pi/2,math.pi/2,math.pi/2,-math.pi/2])
        self.assertEqual(len(r["gate_substitutions"]),4)
        self.assertEqual(order,list(range(6)))
        self.assertEqual(r["native_unitary_count"],5)

    def test_bad_measurement_and_unknown_gate_fail_closed(self):
        for text in ("H Q0\nM Q0\nX Q0","M Q0\nM Q0","CX Q0 Q1\nM Q0\nM Q1"):
            with self.subTest(text=text), self.assertRaises(ValueError): m.parse(text,2)
        with self.assertRaisesRegex(ValueError,"UNMAPPED_PHYSICAL"):
            m.canonicalize("X Q99\n"+"\n".join(f"M Q{i}" for i in range(6)),list(range(6)))

    def test_counts_axes_and_fixed_seed(self):
        p=np.zeros(64);p[1]=1
        self.assertEqual(m.sampled_counts(p,1024,1701,list(range(6))),{"100000":1024})
        p=np.ones(64)/64
        a=m.sampled_counts(p,1024,1701,list(range(6)))
        self.assertEqual(a,m.sampled_counts(p,1024,1701,list(range(6))))
        self.assertEqual(sum(a.values()),1024)

    def test_zero_noise_density_matches_sdk_first_appearance_axis(self):
        from cqlib import Circuit
        from cqlib.simulator import StatevectorSimulator
        qcis="RY Q5 0.7\nH Q1\nRX Q0 -0.4\nCZ Q1 Q5\nRZ Q1 .9\nRY Q3 -.3\nCZ Q0 Q3\n"+"\n".join(f"M Q{q}" for q in range(6))
        ideal,noisy,_=m.simulate(qcis,0,0)
        circuit=Circuit.load(qcis); native=StatevectorSimulator(circuit,omp_threads=1).probs()
        sdk=np.empty(64)
        for index in range(64):
            mapped=sum(((index>>pos)&1)<<q.index for pos,q in enumerate(circuit.qubits))
            sdk[mapped]=native[f"{index:06b}"]
        np.testing.assert_allclose(ideal,sdk,atol=1e-12)
        np.testing.assert_allclose(noisy,sdk,atol=1e-12)

    def test_actual_first_message_and_qaoa_compiled_ideal_matches_frozen(self):
        source=m.ROOT/m.SOURCE
        target=m.read_json(source/"target_freeze.json")["references"]
        ledger=source/m.SNAPSHOT/m.LEDGER
        for bid in ("tianyan-287_atomic_000","tianyan-287_atomic_100"):
            with self.subTest(batch=bid):
                c=m.read_json(ledger/"batches"/(bid+".json"))["batch"]["circuits"][0]
                item=m.canonicalize(c["qcis"],c["measurement_order"])
                ideal,noisy,diagnostics=m.simulate(item["qcis_no_terminal_newline"])
                reference=target[c["circuit_id"].removeprefix("tianyan-287__")]
                self.assertLess(np.abs(ideal-reference).sum()/2,1e-9)
                self.assertAlmostEqual(noisy.sum(),1.)
                self.assertGreaterEqual(diagnostics["minimum_eigenvalue"],-1e-12)

if __name__=="__main__": unittest.main()

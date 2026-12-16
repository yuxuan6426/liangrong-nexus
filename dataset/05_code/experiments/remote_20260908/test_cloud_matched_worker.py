import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
import cloud_sdk as sdk
import cloud_matched_worker as worker


class MatchedControls(unittest.TestCase):
    def test_each_network_operation_uses_a_fresh_login_session(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); calls=[]
            sdk.write_once(root/'ledger.json',{})
            sdk.write_once(root/'manifest.json',{})
            sdk.write_once(root/'batches/b.json',{})
            class OneLogin:
                def __init__(self,*args,**kwargs):
                    self.root=root; self.used=False
                def prepare(self,batch): pass
                def claim(self,kind):
                    if self.used: raise AssertionError('network session reused')
                    self.used=True;calls.append(kind)
                def submit(self,bid): self.claim('submit')
                def query(self,bid):
                    self.claim('query')
                    return {'state':'PENDING' if calls.count('query')==1 else 'COMPLETED'}
            spec={'run_id':'r','campaign_path':str(root/'inputs/campaign.json')}
            manifest={'run_id':'r','shared_stop_path':str(root/'STOP.json'),
                      'batches':[{'batch_id':'b','circuits':1}], 'circuit_count':1,
                      'query_attempts_max':2,'query_cadence_seconds':0}
            with patch.object(worker,'verify_spec',return_value=spec), \
                 patch.object(worker,'check_manifest',return_value=manifest), \
                 patch.object(worker.sdk,'CloudPackage',OneLogin):
                worker.execute(root/'run_identity.json','run')
            self.assertEqual(calls,['submit','query','query'])
            self.assertEqual(sdk.read_json(root/'result.json')['state'],'COMPLETED')

    def test_missing_noise_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            sdk.write_once(root/'results/1.json',{'circuit_id':'x','probabilities':{'1':1.}})
            app=SimpleNamespace(root=root,load_ledger=lambda:{'batches':{'b':{'query_ids':['1']}}})
            with self.assertRaisesRegex(sdk.ContractError,'NOISE_SEMANTICS_MISMATCH'):
                worker.controls_audit(app,{'control_expected_probabilities':{'x':{'0':.1,'1':.9}}})

    def test_raw_bit_axis_is_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            sdk.write_once(root/'results/1.json',{'circuit_id':'spectator','probabilities':{'001':.85,'101':.05,'011':.05,'111':.05}})
            app=SimpleNamespace(root=root,load_ledger=lambda:{'batches':{'b':{'query_ids':['1']}}})
            m={'control_expected_probabilities':{'spectator':{'001':.85,'101':.05,'011':.05,'111':.05}}}
            self.assertEqual(worker.controls_audit(app,m)['state'],'PASS')
            m['control_expected_probabilities']['spectator']={'100':.85,'101':.05,'110':.05,'111':.05}
            with self.assertRaisesRegex(sdk.ContractError,'NOISE_SEMANTICS_MISMATCH'):
                worker.controls_audit(app,m)

    def test_new_shards_are_finite_unique(self):
        self.assertEqual(len(sdk.MATCHED_PACKAGE_IDS),17)
        self.assertEqual(len(set(sdk.MATCHED_PACKAGE_IDS)),17)
        self.assertNotIn('E07_hwmatched_noise_20260908_v1_s16',sdk.MATCHED_PACKAGE_IDS)

    def test_batch_mutation_breaks_freeze(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            b={'batch_id':'b','target':'tianyan_swn','circuits':[{'circuit_id':'c','qcis':'X Q0\nM Q0'}]}
            sdk.write_once(root/'batches/b.json',b)
            sdk.write_once(root/'package.json',{})
            m={'run_id':'r','circuit_count':1,'batches':[{'batch_id':'b','sha256':sdk.digest((root/'batches/b.json').read_bytes())}]}
            sdk.write_once(root/'manifest.json',m)
            sdk.write_once(root/'execution_binding.json',{'package_sha256':sdk.digest((root/'package.json').read_bytes()),'manifest_sha256':sdk.digest((root/'manifest.json').read_bytes())})
            worker.check_manifest(root,{'run_id':'r'})
            (root/'batches/b.json').write_text('{}')
            with self.assertRaisesRegex(sdk.ContractError,'MANIFEST_BATCH_SHA'):
                worker.check_manifest(root,{'run_id':'r'})


if __name__=='__main__':unittest.main()

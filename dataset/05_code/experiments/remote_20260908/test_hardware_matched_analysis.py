import unittest
import numpy as np
from hardware_matched_analysis import counts_vector,depth,metrics

class AnalysisTests(unittest.TestCase):
    def test_raw_q0_column_maps_to_least_significant_numeric_bit(self):
        v=counts_vector({'100000':1024})
        self.assertEqual(int(np.argmax(v)),1)
        self.assertEqual(int(np.argmax(counts_vector({'000001':1024}))),32)

    def test_shots_must_conserve(self):
        with self.assertRaises(AssertionError):counts_vector({'000000':1023})

    def test_disjoint_distributions_have_unit_distances(self):
        self.assertEqual(metrics(np.array([1.,0.]),np.array([0.,1.])),{'tv':1.,'h2':1.})

    def test_depth_uses_qubit_dependencies(self):
        self.assertEqual(depth('H Q0\nX Q1\nCZ Q0 Q1\nRY Q0 0.1\nM Q0'),(4,1,3))


class CloudInputTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        import hardware_matched_analysis as analysis
        self.analysis=analysis
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.snapshot=self.root/"cloud/production_v2_terminal_snapshot"
        self.snapshot.mkdir(parents=True)
        self.snapshot_manifest=self.snapshot/"retrieval_manifest.json"
        analysis.put(self.snapshot_manifest,{"fixture":"synthetic-nested-v2-snapshot"})
        self.expected={f"c{i:04d}" for i in range(1000)}
        self.records=[]
        for index,cid in enumerate(sorted(self.expected)):
            qid=str(2000000000000000000+index)
            path=self.snapshot/f"E07_hwmatched_noise_20260908_v2_s{index%16:02d}/ledger/results"/(qid+".json")
            result={"circuit_id":cid,"query_id":qid,"request_sha256":"request",
                    "shots":1024,"target":"tianyan_swn","scientific_status":"REAL_CLOUD_SIMULATOR_RESULT",
                    "measurement_order":list(range(6)),"bitstring_columns_left_to_right":list(range(6)),
                    "provider_probability_columns_left_to_right":list(reversed(range(6))),
                    "counts":{"100000":1024}}
            analysis.put(path,result)
            self.records.append({"circuit_id":cid,"query_id":qid,"request_sha256":"request",
                                 "shots":1024,"result_path":str(path.relative_to(self.root)),
                                 "result_sha256":analysis.sha(path),"canonical_qcis_sha256":"canonical"})
        self.audit_path=self.root/"audit.json"
        self.audit={"status":"PASS","circuit_count":1000,"unique_query_ids":1000,"valid_shots":1024000,
                    "local_reference_manifest_sha256":"reference",
                    "retrieval_manifest_sha256":analysis.sha(self.snapshot_manifest),
                    "production_revision":"v2","data_epoch":"hardware-matched-noise-production-20260908-v2",
                    "run_id":"v2/cloud","production_manifest_sha256":"production","records":self.records}
        analysis.put(self.audit_path,self.audit)

    def load(self):
        from unittest.mock import patch
        with patch.object(self.analysis,"WS",self.root):
            return self.analysis.load_cloud_results(self.snapshot,self.audit_path,"reference",self.expected)

    def replace_audit(self):
        import json
        self.audit_path.write_text(json.dumps(self.audit))

    def test_v2_nested_audited_results_load_with_correct_count_axis(self):
        cloud,audit=self.load()
        self.assertEqual(len(cloud),1000)
        self.assertEqual(audit["production_revision"],"v2")
        result=cloud["c0000"][1]
        self.assertEqual(int(np.argmax(counts_vector(result["counts"]))),1)

    def test_audit_cannot_be_applied_to_a_different_snapshot_or_duplicate_ids(self):
        self.snapshot_manifest.write_text('{"fixture":"different-snapshot"}')
        with self.assertRaisesRegex(AssertionError,"Cloud snapshot identity"):self.load()
        self.audit["retrieval_manifest_sha256"]=self.analysis.sha(self.snapshot_manifest)
        self.records[1]["query_id"]=self.records[0]["query_id"]
        self.replace_audit()
        with self.assertRaisesRegex(AssertionError,"Cloud Query ID uniqueness"):self.load()

    def test_rehashed_wrong_axis_and_result_outside_snapshot_are_rejected(self):
        import json
        path=self.root/self.records[0]["result_path"]
        result=self.analysis.read(path)
        result["bitstring_columns_left_to_right"]=list(reversed(range(6)))
        path.write_text(json.dumps(result))
        self.records[0]["result_sha256"]=self.analysis.sha(path)
        self.replace_audit()
        with self.assertRaises(AssertionError):self.load()
        outside=self.root/"outside.json";outside.write_bytes(path.read_bytes())
        self.records[0]["result_path"]=str(outside.relative_to(self.root))
        self.replace_audit()
        with self.assertRaisesRegex(AssertionError,"Cloud result outside audited snapshot"):self.load()

if __name__=='__main__':unittest.main()

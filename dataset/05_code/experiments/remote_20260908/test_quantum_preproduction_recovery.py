"""Scoped recovery identity, original receipt integrity and a fresh compiler unit."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
import quantum_preproduction_recovery as r
import quantum_preproduction as p
from quantum_search import qaoa_qcis,candidate_catalog
from test_quantum_search import problem
from test_quantum_preproduction import config
from research_common import write_json,digest


class RecoveryTests(unittest.TestCase):
    def test_original_receipt_sha_and_threshold(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);lp=root/'resource_ledger.json';path=root/'target_circuit.json'
            write_json(lp,{'active':{},'used':{'cpu_seconds':.1,'sdk_calls':1}})
            job={'job_id':'old','target':'tianyan176','logical_id':'logical'}
            row=dict(job,target_freeze_sha256='parent',qcis='M Q0\n',qcis_sha256=p.text_sha256('M Q0\n'),
                     resource_ledger_sha256=digest(lp),sdk_total_variation=1e-12,hardware_shots=0,hardware_write_requests=0)
            write_json(path,row);r.validate_receipt(path,job,'parent')
            row['sdk_total_variation']=1e-7;write_json(path,row,replace=True)
            with self.assertRaisesRegex(ValueError,'EQUIVALENCE'):r.validate_receipt(path,job,'parent')
            row['sdk_total_variation']=0.;row['qcis']='M Q1\n';write_json(path,row,replace=True)
            with self.assertRaisesRegex(ValueError,'QCIS_SHA'):r.validate_receipt(path,job,'parent')

    def test_unlisted_legacy_implementation_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);lp=root/'logical.json';tp=root/'target.json'
            write_json(lp,{'implementation_sha256':'0'*64});write_json(tp,{'logical_sha256':digest(lp),'implementation_sha256':'0'*64})
            with self.assertRaisesRegex(ValueError,'EXPLICIT_LEGACY'):r.parents(lp,tp)

    def test_recovery_fresh_unit_with_exponent_angle(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);freeze=root/'recovery.json';write_json(freeze,{'fixture':True})
            qcis=qaoa_qcis(problem(),candidate_catalog()[0],[.3,8.456760841760356e-10])
            canonical='tianyan176__qaoa_fixture';job={'job_id':'v2__'+canonical,'original_job_id':canonical,'logical_id':'qaoa_fixture','target':'tianyan176'}
            rec={'jobs':[job],'logical_sha256':'oldlogical','target_sha256':'oldtarget'}
            logical={'campaign_id':'CONTRACT_FIXTURE','source_commit':'0'*40,'workspace_commit':'0'*40,
                'logical_circuits':[{'logical_id':'qaoa_fixture','qcis':qcis,'qcis_sha256':p.text_sha256(qcis),'family':'PORTFOLIO_QAOA'}]}
            target={'references':{'qaoa_fixture':p.sdk_probabilities(qcis)[1].tolist()},'targets':{'tianyan176':{
                'topology':p.topology(config(),'tianyan176'),'machine_config_sha256':'config','observation_sha256':'observation'}}}
            with patch.object(r,'load_recovery',return_value=(rec,logical,target)):
                result=r.compile_job(freeze,root/'v2_units',job['job_id'])
                self.assertLess(result['sdk_tv'],1e-8)
                receipt=Path(root/'v2_units'/job['job_id']/'target_circuit.json')
                row,_=r.validate_receipt(receipt,dict(job,job_id=canonical),'oldtarget')
                self.assertEqual(row['execution_job_id'],job['job_id'])
                self.assertFalse((root/'v2_units'/canonical).exists())
                with self.assertRaises(FileExistsError):r.compile_job(freeze,root/'v2_units',job['job_id'])


if __name__=='__main__':unittest.main()

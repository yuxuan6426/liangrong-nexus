"""Full report assembly against synthetic paired results and finite-shot lineage."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
import stock_report as r
from stock_finance import METHODS
from research_common import write_json,digest


class ReportContracts(unittest.TestCase):
    def test_complete_finance_reports_and_primary_families(self):
        for group,costs in [('E04',[0,.0005,.001,.002,.005]),('E07',[.001])]:
            with self.subTest(group=group),tempfile.TemporaryDirectory() as t:
                root=Path(t);seeds=[1701,1702,1703,1704,1705];dates=np.arange(20)
                doc={'implementation':[],'seeds':seeds,'primary_cost':.001,'task_id':'synthetic','data_epoch':'synthetic',
                     'execution_mode':'SYNTHETIC_CONTRACT','groups':{group:{'solver_contract':{
                         'cost_levels':costs,'final_jobs':len(costs)*len(METHODS[group])*5*len(dates)}}}}
                write_json(root/'freeze.json',doc)
                selection={'finance_freeze_sha256':digest(root/'freeze.json'),'lambda':1,'block':{'length':5},'adjacent_block_lengths':[1,5,10]}
                sp=root/f'selection_{group}.json';write_json(sp,selection);rows=[]
                for method in METHODS[group]:
                    for cost in costs:
                        for seed in seeds:
                            losses=np.sin(dates)*.001+cost
                            rows.append({'job':{'job_id':f'{method}_{cost}_{seed}','method':method,'cost':cost,'seed':seed},
                                'result':{'lambda':1,'selection_sha256':digest(sp),'summary':{'delayed_exit_count':0}},
                                'series':{'date_indices':dates,'net_losses':losses,'mdd_open_returns':-losses,
                                          'initial_net_factor':np.array(.999),'turnover_fractions':np.ones(20)},
                                'resource':{'solver_jobs':20,'solver_cpu_seconds':.1,'cpu_seconds':.2},'result_sha256':'synthetic'})
                with patch.object(r,'load_paths',return_value=(doc,rows)):
                    r.report_finance(root,group)
                report=json.loads((root/f'report_{group}.json').read_text())
                self.assertEqual(len(report['primary_comparisons']),3 if group=='E04' else 2)
                self.assertEqual(len(report['cost_sensitivity']),12 if group=='E04' else 0)
                self.assertTrue(all(x['p_holm']==1 and x['effect']==0 for x in report['primary_comparisons']))
                self.assertEqual(report['hardware_calls'],0)

    def test_prediction_report_reuses_finite_package_and_remaining_cpu(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/'finance';stock=Path(t)/'stock';finite=stock/'finite_shots'
            doc={'implementation':[],'stock_root':str(stock),'stock_freeze_sha256':'synthetic_parent','seeds':[1,2,3,4,5],
                 'data_epoch':'synthetic','task_id':'synthetic'}
            write_json(root/'freeze.json',doc)
            write_json(root/'selection_E03_stats.json',{'finance_freeze_sha256':digest(root/'freeze.json'),
                'block':{'length':5},'adjacent_block_lengths':[1,5,10]})
            ff={'stock_freeze_sha256':'synthetic_parent','sampling_mode':'LOCAL_MULTINOMIAL_FROM_SDK_STATE_CACHE'}
            write_json(finite/'freeze.json',ff);write_json(finite/'unit_results.json',{'synthetic':True});write_json(finite/'resource_ledger.json',{'synthetic':True})
            write_json(finite/'result.json',{'freeze_sha256':digest(finite/'freeze.json'),'unit_results_sha256':digest(finite/'unit_results.json'),
                'resource_ledger_sha256':digest(finite/'resource_ledger.json'),'shots':2064384,'new_quantum_evolutions':0,'units':384,
                'summaries':[],'readout_classical_identity':{'maximum_error':0.,'scope':'synthetic'},'inference_scope':'synthetic'})
            values={name:{metric:np.full((20,5),.01) for metric in ['mae','mse','rmse']}
                for name in ['selected_self','selected_correlation','selected_directional','selected_reverse','selected_random','classical_validation_graph','fixed_directional']}
            with patch.object(r,'prediction_collection',return_value=(values,np.full(20,300),[],np.arange(20))):
                r.report_prediction(root)
            report=json.loads((root/'report_E03_stats.json').read_text())
            ledger=json.loads((root/'report_E03_stats.budget/resource_ledger.json').read_text())
            self.assertEqual(ledger['caps']['cpu_seconds'],9000)
            self.assertEqual(report['finite_readout_package']['shots'],2064384)
            self.assertEqual(len(report['primary_comparisons']),4)
            self.assertTrue(all(x['p_holm']==1 for x in report['primary_comparisons']))


if __name__=='__main__':unittest.main()

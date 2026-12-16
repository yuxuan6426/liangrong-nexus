"""Synthetic contracts for calendar fills, information timing and frozen interfaces."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
import stock_finance as f
import stock_report as r
from research_common import digest,write_json,cvar95,paired_inference


def market(days=8,assets=6):
    opening=np.full((days,assets),10.)
    return f.prepare_market({'dates':np.array([f'202301{i+1:02d}' for i in range(days)]),
        'assets':np.array([f'A{i}' for i in range(assets)]),'open':opening,'close':opening.copy(),
        'adj_factor':np.ones_like(opening),'vol':np.full_like(opening,100.),
        'up_limit':np.full_like(opening,11.),'down_limit':np.full_like(opening,9.)})


class HoldingsContracts(unittest.TestCase):
    def test_equal_weights_and_fee_fixed_point(self):
        m=market();p,c,pending,row=f.execute_open(m,1,{},1.,range(5),{},.001)
        self.assertAlmostEqual(row['nav_after'],1/1.001)
        self.assertAlmostEqual(c,0.)
        self.assertTrue(all(abs(h['weight']-.2)<1e-12 for h in row['holdings']))
        p,c,pending,continued=f.execute_open(m,2,p,c,range(5),pending,.001)
        self.assertEqual(continued['trades'],[])
        self.assertEqual(continued['cost'],0.)

    def test_missing_fill_keeps_cash_without_replacement(self):
        m=market();m['vol'][1,0]=0
        p,c,_,row=f.execute_open(m,1,{},1.,range(5),{},0.)
        self.assertEqual(set(p),{1,2,3,4});self.assertAlmostEqual(c,.2)
        self.assertEqual(row['blocked_entry_names'],[0])

    def test_pending_exit_occupies_slot_and_later_clears(self):
        m=market();p,c,pending,_=f.execute_open(m,1,{},1.,range(5),{},0.)
        m['vol'][2,0]=0
        p,c,pending,row=f.execute_open(m,2,p,c,[1,2,3,4,5],pending,0.)
        self.assertEqual(set(p),set(range(5)));self.assertEqual(pending,{0:2})
        self.assertEqual(row['locked_names'],[0]);self.assertEqual(len(row['delayed_exits']),1)
        p,c,pending,row=f.execute_open(m,3,p,c,[1,2,3,4,5],pending,0.)
        self.assertEqual(set(p),{1,2,3,4,5});self.assertEqual(pending,{})
        self.assertEqual([t['side'] for t in row['trades']],['SELL','BUY'])

    def test_locked_drift_retains_cash_conservation(self):
        m=market();p,c,pending,_=f.execute_open(m,1,{},1.,range(5),{},0.)
        m['mark_open'][2,0]=100.;m['vol'][2,0]=0
        p,c,pending,row=f.execute_open(m,2,p,c,[1,2,3,4,5],pending,.005)
        self.assertEqual(len(p),5);self.assertGreaterEqual(c,0)
        self.assertAlmostEqual(sum(h['weight'] for h in row['holdings'])+row['cash_weight'],1.)

    def test_open_mark_uses_prior_close(self):
        m=market();m['open'][2,0]=np.nan;m['close'][2,0]=99.;m['close'][1,0]=9.5
        m=f.prepare_market(m)
        self.assertEqual(m['mark_open'][2,0],9.5);self.assertEqual(m['open_mark_index'][2,0],1)
        self.assertEqual(m['mark_close'][2,0],99.)

    def test_strict_open_limit_and_positive_volume(self):
        m=market();m['open'][1,0]=11.;self.assertFalse(f.can_trade(m,1,0))
        m['open'][1,0]=9.;self.assertFalse(f.can_trade(m,1,0))
        m['open'][1,0]=10.;m['vol'][1,0]=0;self.assertFalse(f.can_trade(m,1,0))

    def test_signal_eligibility_ignores_future_target_availability(self):
        day={'feature_valid':np.array([True,True,False,True]),'history_observations':np.array([60,59,80,80]),
             'asset_indices':np.arange(4),'label_valid':np.zeros(4,bool)}
        np.testing.assert_array_equal(f.entry_eligibility(day,{3:1}),[True,False,False,False])

    def test_actual_factor_units_and_raw_trade_value(self):
        m=market();m['adj_factor'][:,0]=2.;m=f.prepare_market(m)
        p,_,_,row=f.execute_open(m,1,{},1.,[0],{},0.)
        self.assertAlmostEqual(p[0],.01)
        self.assertAlmostEqual(row['trades'][0]['original_share_equivalent'],.02)

    def test_interval_and_terminal_cash_cost_conserve(self):
        result=f.simulate_path(market(),[0,1,2],lambda *a:{'priority_global':list(range(5))},.001)
        expected=(1-.001)/(1+.001)
        self.assertAlmostEqual(result['summary']['terminal_nav'],expected)
        self.assertEqual(result['terminal_positions_at_primary_horizon'],[])
        self.assertAlmostEqual(np.prod([1+x['net_return'] for x in result['interval_records']]),expected)
        self.assertAlmostEqual(result['summary']['maximum_drawdown'],1-expected)
        self.assertAlmostEqual(sum(x['cost_value'] for x in result['interval_records']),1-expected)

    def test_delayed_terminal_tail_is_separate(self):
        m=market();m['vol'][2,0]=0
        result=f.simulate_path(m,[0],lambda *a:{'priority_global':[0]},.001)
        self.assertEqual(len(result['terminal_positions_at_primary_horizon']),1)
        self.assertEqual(len(result['liquidation_tail']),1)
        self.assertGreater(result['summary']['liquidation_tail_cost_value'],0.)
        self.assertEqual(result['remaining_positions_after_observed_tail'],[])
        self.assertAlmostEqual(result['summary']['terminal_nav'],1/1.0002)


class StatisticalContracts(unittest.TestCase):
    def test_cvar_seed_endpoint_precedes_mean(self):
        losses=np.zeros((20,2));losses[0,0]=1;losses[1,1]=1
        self.assertEqual(float(cvar95(losses,axis=0).mean()),1.)
        self.assertEqual(float(cvar95(losses.mean(axis=1))),.5)

    def test_paired_zero_effect_and_mdd_entry_cost(self):
        x=np.arange(20.)[:,None]/1000
        result=paired_inference(x,x,5,endpoint='cvar95',replicates=2000)
        self.assertEqual(result['p_raw'],1.);self.assertEqual(result['effect'],0.)
        np.testing.assert_allclose(r.mdd_per_seed(np.zeros((2,2)),[.99,.98]),[.01,.02])

    def test_prediction_common_mask_and_date_axis(self):
        a={'mu':np.array([[2.,99.],[3.,5.]]),'labels':np.ones((2,2)),
           'assets':np.array([['a','b'],['a','b']]),'date_indices':np.array([1,2]),
           'prediction_mask':np.array([[True,False],[True,True]])}
        b=copy.deepcopy(a);b['mu'][1]=[4,7]
        values,counts=r.prediction_errors([a,b]);np.testing.assert_array_equal(counts,[1,2])
        np.testing.assert_allclose(values[0]['mae'],[1.,3.]);np.testing.assert_allclose(values[1]['mse'],[1.,22.5])
        b['date_indices'][0]=9
        with self.assertRaisesRegex(ValueError,'COMMON_AXIS'):r.prediction_errors([a,b])

    def test_development_selection_reads_only_development(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);write_json(root/'freeze.json',{'synthetic_fixture':True})
            doc={'groups':{'E07':{'solver_contract':{'lambda_candidates':[.1,1,10]}}},'seeds':[1,2],
                 'primary_cost':.001,'selection':{'lambda':'classical development only'}}
            records=[]
            for lam in [.1,1,10]:
                for seed in [1,2]:
                    records.append({'job':{'job_id':f'{lam}_{seed}','method':'classical','seed':seed,'cost':.001},
                        'result':{'lambda':lam},'series':{'date_indices':np.arange(20),'net_losses':np.full(20,abs(lam-1)/100)},
                        'result_sha256':'synthetic','resource':{'solver_jobs':20}})
            with patch.object(r,'load_paths',return_value=(doc,records)) as reader:
                selection=r.select_finance(root,'E07')
            reader.assert_called_once_with(root,'E07','development');self.assertEqual(selection['lambda'],1)


class PipelineSmoke(unittest.TestCase):
    def test_freeze_partition_risk_fit_and_financial_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);data=root/'data';stock=root/'stock';finance=root/'finance';data.mkdir();stock.mkdir()
            n=136;a=6;dates=np.array([str(20160101+i) for i in range(n)]);assets=np.array([f'A{i}' for i in range(a)])
            opening=10*np.exp(np.arange(n)[:,None]*np.linspace(.0001,.0006,a)[None,:])
            shard=data/'month.npz'
            np.savez_compressed(shard,dates=dates,assets=assets,open=opening,close=opening,adj_factor=np.ones((n,a)),
                vol=np.ones((n,a))*100,up_limit=opening*1.1,down_limit=opening*.9)
            write_json(data/'manifest.json',{'dates':dates.tolist(),'assets':assets.tolist(),'data_epoch':'synthetic',
                'universe_visibility':'PREVIOUS_MONTH_SNAPSHOT','shards':[{'path':'month.npz','sha256':digest(shard)}]})
            st={'data_manifest_sha256':digest(data/'manifest.json'),'data_epoch':'synthetic','graphs':['self','correlation','directional','reverse','random'],
                'folds':[{'id':'final','train':[126],'validation':[127,128],'evaluation':[130,131]}], 'final_seeds':[1701,1702,1703,1704,1705]}
            for group,methods,costs,reserved in [('E04',4,[0,.0005,.001,.002,.005],120000),('E07',3,[.001],60000)]:
                dev=2*5*methods*3;final=2*5*methods*len(costs)
                st['solver_'+group]={'reserved_cpu_seconds':reserved,'total_jobs':dev+final,'cpu_seconds_cap_per_job':min(60,reserved//(dev+final)),
                    'development_jobs':dev,'final_jobs':final,'primary_cost':.001,'cost_levels':costs,'lambda_candidates':[.1,1,10]}
            write_json(stock/'freeze.json',st);write_json(root/'campaign.json',{'campaign_id':'synthetic_contract','source_commit':'synthetic'})
            f.freeze(stock,data,root/'campaign.json',finance)
            doc=json.loads((finance/'freeze.json').read_text());self.assertEqual(len(doc['jobs']),220)
            for family in ['selected','classical','fixed']:
                selection=stock/'heads'/f'selection_{family}.json'
                write_json(selection,{'stock_freeze_sha256':digest(stock/'freeze.json'),'graph':'directional'})
                for graph in st['graphs'] if family=='selected' else ['directional']:
                    for seed in st['final_seeds']:
                        out=stock/'predictions'/f'{family}_{graph}_seed{seed}';out.mkdir(parents=True)
                        np.savez_compressed(out/'prediction.npz',mu=np.tile(np.arange(a)*.001,(4,1)),date_indices=[127,128,130,131],
                            assets=np.tile(assets,(4,1)),labels=np.zeros((4,a)),prediction_mask=np.zeros((4,a),bool))
                        write_json(out/'manifest.json',{'family':family,'graph':graph,'seed':seed,'selection_sha256':digest(selection),
                            'prediction_sha256':digest(out/'prediction.npz'),'mean_unit':'SIMPLE_RETURN','horizon_sessions':1})
            self.assertEqual(f.partition_predictions(stock,finance)['records'],70)
            records=[];cache_records=[];cr=stock/'caches/final_selected_directional';cr.mkdir(parents=True)
            for i in [126,127,128,130,131]:
                path=stock/'days'/f'{i}.npz';path.parent.mkdir(exist_ok=True)
                loading=np.vstack([np.eye(3),np.eye(3)]);cov=loading@loading.T*.00001+np.eye(a)*.0001
                np.savez_compressed(path,assets=assets,asset_indices=np.arange(a),Lambda=loading,F=np.eye(3)*.00001,
                    Sigma=cov,shrinkage_Sigma=np.eye(a)*.0001,labels=np.linspace(.001,.006,a),label_valid=np.ones(a,bool),
                    feature_valid=np.ones(a,bool),history_observations=np.full(a,126))
                records.append({'index':i,'path':f'days/{i}.npz','sha256':digest(path)})
                cp=cr/f'{i}.npz';np.savez_compressed(cp,assets=assets,readout=np.arange(a*11).reshape(a,11)/100)
                cache_records.append({'index':i,'path':f'{i}.npz','sha256':digest(cp),'parent_day_sha256':digest(path)})
            write_json(stock/'graph_manifest.json',{'freeze_sha256':digest(stock/'freeze.json'),'records':records})
            write_json(cr/'manifest.json',{'records':cache_records})
            f.risk_head(stock,data,finance,1701)
            for method in ['classical_factor','selected_readout_risk']:
                job=next(j for j in doc['jobs'] if j['group']=='E04' and j['phase']=='development' and j['method']==method and j['seed']==1701)
                self.assertEqual(f.run_path(stock,data,finance,job['job_id'])['status'],'COMPLETE')
            test_job=next(j for j in doc['jobs'] if j['group']=='E07' and j['phase']=='test' and j['seed']==1701)
            with self.assertRaises(FileNotFoundError):f.run_path(stock,data,finance,test_job['job_id'])
            write_json(finance/'selection_E07.json',{'finance_freeze_sha256':digest(finance/'freeze.json'),'lambda':1})
            self.assertEqual(f.run_path(stock,data,finance,test_job['job_id'])['status'],'COMPLETE')


if __name__=='__main__':unittest.main()

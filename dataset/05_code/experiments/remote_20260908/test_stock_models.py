import unittest
import numpy as np
from graph_head import GraphHead
from stock_task import graph_and_risk,randomize,top_incoming


class StockModelTests(unittest.TestCase):
    def test_two_layer_graph_gradient_against_finite_difference(self):
        rng=np.random.default_rng(7);x=rng.normal(size=(2,3,4));a=np.tile(np.array([[.5,.5,0],[0,.5,.5],[.5,0,.5]]),(2,1,1))
        y=rng.normal(size=(2,3));mask=np.ones((2,3),dtype=bool);mask[0,2]=False
        model=GraphHead(4,3,2,.001,7);_,gradient=model.loss_gradient(x,a,y,mask)
        for key in model.parameters:
            for position in np.ndindex(model.parameters[key].shape):
                old=model.parameters[key][position];eps=1e-6
                model.parameters[key][position]=old+eps;upper,_=model.loss_gradient(x,a,y,mask)
                model.parameters[key][position]=old-eps;lower,_=model.loss_gradient(x,a,y,mask)
                model.parameters[key][position]=old
                self.assertAlmostEqual((upper-lower)/(2*eps),gradient[key][position],places=6)

    def test_directed_random_graph_preserves_each_node_degrees(self):
        rng=np.random.default_rng(9);g=top_incoming(rng.random((12,12)))
        changed=randomize(g,123)
        np.testing.assert_array_equal((g>0).sum(0),(changed>0).sum(0))
        np.testing.assert_array_equal((g>0).sum(1),(changed>0).sum(1))
        np.testing.assert_allclose(g.sum(1),changed.sum(1))

    def test_factor_risk_psd_and_fevd_normalization(self):
        rng=np.random.default_rng(11);r=rng.normal(0,.01,(126,6));op=rng.normal(0,.012,(126,6))
        directed,corr,fevd,load,factor,specific,sigma,shrinkage,scale=graph_and_risk(r,op)
        np.testing.assert_allclose(sigma,load@factor@load.T+np.diag(specific),atol=1e-12)
        self.assertGreater(np.linalg.eigvalsh(sigma).min(),0)
        self.assertGreater(np.linalg.eigvalsh(shrinkage).min(),0)
        np.testing.assert_allclose(fevd.sum(axis=1),1)
        self.assertTrue(np.all((directed>0).sum(axis=1)==2))


if __name__=='__main__':unittest.main()

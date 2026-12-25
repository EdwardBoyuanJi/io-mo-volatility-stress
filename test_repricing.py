"""Numerical identities, timing conventions and independent release checks."""
import unittest
from math import exp
import model

class RepricingTests(unittest.TestCase):
    def test_parity_and_inversion(self):
        for f,k,t,rate,v in [(4741.294844886645,4750.,41/365,.01596071774683637,.19186351897918552),
                            (4230.040827841087,4050.,28/365,.017728608098430677,.20314817375258087)]:
            c,p=[model.black(f,k,t,v,s,rate) for s in 'CP']
            self.assertAlmostEqual(c-p,exp(-rate*t)*(f-k),places=8)
            for side,price in zip("CP",[c,p]):
                self.assertAlmostEqual(model.invert(price,f,k,t,side,rate),v,places=8)

    def test_input_scaling_and_symmetry(self):
        r,s=.014711827116150378,-.030331181067875135
        x,y=model.shock(r,s),model.shock(s,r)
        self.assertEqual(x[:3],y[:3])
        self.assertEqual(x[3],-y[3])
        self.assertEqual(x[4],abs(x[3]))
        self.assertLess(x[2],0)

    def test_iv_boundary(self):
        with self.assertRaises(ValueError):
            model.invert(0,4230.04,4050,28/365,'P',.01773)

    def test_intercept_is_unpenalized(self):
        beta=model.ridge([([1.,0.],.2,1.),([1.,0.],.2,1.)],100.)
        self.assertAlmostEqual(beta[0],.2)
        self.assertEqual(beta[1],0.)

if __name__=='__main__': unittest.main()

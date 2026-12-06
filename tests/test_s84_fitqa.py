"""Challenge supplied convex certificates without solving a registered model."""
from fractions import Fraction
import unittest
from lab.s84_fitqa import ridge_certificate, calibration_certificate


class IndependentCertificates(unittest.TestCase):
    def test_ridge_stationarity_and_training_scaling(self):
        training=[(1.,0.,2.),(0.,1.,-2.)]
        solution={'rms':[1.,1.],'coefficients':[2/3,-2/3]}
        self.assertLess(ridge_certificate(training,solution)['max_absolute_gradient'],1e-12)
        with self.assertRaisesRegex(ValueError,'stationarity'):
            ridge_certificate(training,dict(solution,coefficients=[1.,-1.]))
        with self.assertRaisesRegex(ValueError,'RMS'):
            ridge_certificate(training,dict(solution,rms=[1.1,1.]))

    def test_calibration_boundary_kkt_signs(self):
        positive=[(Fraction(1,4),0,'a'),(Fraction(3,4),1,'b')]
        sol={'intercept':0.,'slope':1.,'athlete_game_weight_units':2}
        self.assertLess(calibration_certificate(positive,sol)['projected_gradient_error'],1e-12)
        negative=[(Fraction(1,4),1,'a'),(Fraction(3,4),0,'b')]
        self.assertTrue(calibration_certificate(negative,dict(sol,slope=0.))['slope_zero'])
        with self.assertRaisesRegex(ValueError,'KKT'):
            calibration_certificate(negative,sol)
        with self.assertRaisesRegex(ValueError,'domain'):
            calibration_certificate(negative,dict(sol,slope=-.01))

    def test_equal_athlete_game_weights_under_duplicate_offer(self):
        a=(Fraction(1,4),0,'a')
        b=(Fraction(3,4),1,'b')
        sol={'intercept':0.,'slope':1.,'athlete_game_weight_units':2}
        plain=calibration_certificate([a,b],sol)
        repeated=calibration_certificate([a,a,a,b],sol)
        self.assertEqual(plain['penalized_training_objective'],repeated['penalized_training_objective'])
        self.assertEqual(repeated['training_rows'],4)
        with self.assertRaisesRegex(ValueError,'denominator'):
            calibration_certificate([a,b],dict(sol,athlete_game_weight_units=3))


if __name__=='__main__':
    unittest.main()

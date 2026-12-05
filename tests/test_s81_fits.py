"""Structural checks use constructed algebra only. No registered dataset fit is performed."""
from fractions import Fraction as F
import unittest

from lab import s81_fits as source
from lab.s81_fits_run import calibration_solution, require_clearance, ridge_solution


class FixedInputProtocols(unittest.TestCase):
    def test_duplicate_identity_and_wrong_fold(self):
        with self.assertRaisesRegex(ValueError,'repeated'):
            source.unique([{'id':1},{'id':1}],('id',))
        with self.assertRaisesRegex(ValueError,'outside'):
            source.phase(13)

    def test_real_owner_authorization_without_c_cannot_spend(self):
        import json
        from lab.s81_fits_run import AUTHORITY
        for gate in json.loads(AUTHORITY.read_bytes())['fits'].values():
            if gate['c_clearance'] is None:
                with self.assertRaisesRegex(ValueError,'C-owned'):
                    require_clearance(gate,b'not a C receipt',gate['proposal_sha256'])

    def test_readback_needed_and_equivalence_wins(self):
        body=b'independent artificial test receipt'
        g={'owner_authorized':True,'proposal_sha256':'x','c_clearance':{
            'decision':'cleared_one_fit','proposal_sha256':'x','receipt_sha256':source.digest(body)}}
        with self.assertRaisesRegex(ValueError,'authenticated'):
            require_clearance(g,b'other', 'x')
        require_clearance(g,body,'x')
        with self.assertRaisesRegex(ValueError,'Reuse'):
            require_clearance(dict(g,equivalent_saved_artifact='already fit'),body,'x')

    def test_absolute_ridge_signs_rms_and_rank(self):
        s=ridge_solution([(2.,0.,4.),(-2.,0.,-4.),(0.,3.,-3.),(0.,-3.,3.)])
        self.assertGreater(s['coefficients'][0],0)
        self.assertLess(s['coefficients'][1],0)
        # Columns are orthogonal with training RMS after transformation, penalty 1.
        self.assertAlmostEqual(s['coefficients'][0]/s['rms'][0],1.)
        self.assertAlmostEqual(s['coefficients'][1]/s['rms'][1],-.5)
        with self.assertRaisesRegex(ValueError,'Rank-deficient'):
            ridge_solution([(1.,2.,4.),(2.,4.,7.)])

    def test_athlete_game_weighting_and_slope_bounds(self):
        cases=[(F(1,4),1,'a'),(F(3,4),0,'b')]
        sol=calibration_solution(cases)
        self.assertEqual(sol['slope'],0.)
        # Repeating an identical presentation of one game retains a total unit of weight.
        dup=calibration_solution([*cases,cases[0]])
        self.assertAlmostEqual(sol['intercept'],dup['intercept'])
        self.assertEqual(dup['athlete_game_weight_units'],2)
        self.assertEqual(dup['slope'],0.)
        good=calibration_solution([(F(1,4),0,'a'),(F(3,4),1,'b')])
        self.assertEqual(good['slope'],1.)
        self.assertLess(good['projected_gradient_certificate'],1e-8)

    def test_negative_intercept_and_order_independence(self):
        cases=[(F(1,2),0,'a'),(F(1,2),0,'b'),(F(1,2),1,'c')]
        a=calibration_solution(cases)
        b=calibration_solution(cases[::-1])
        self.assertLess(a['intercept'],0)
        self.assertAlmostEqual(a['slope'],.5)
        self.assertAlmostEqual(a['intercept'],b['intercept'])
        self.assertAlmostEqual(a['slope'],b['slope'])

    def test_true_same_law_thresholds(self):
        def row(line, p):
            return dict(season=2026, week=6, game='a', person='p', role='TE',
                        source_revision='frozen', category='rec', line=line,
                        laws={'saved-raw': [None, None, [3,1]],
                              source.LOCAL: [p.numerator,p.denominator,None]})
        low, high = row(2.5,F(3,4)), row(3.5,F(1,2))
        self.assertEqual(source.check_reception_thresholds([high,low,low]), (1,1))
        with self.assertRaisesRegex(ValueError, 'Incoherent'):
            source.check_reception_thresholds([low,row(3.5,F(7,8))])
        with self.assertRaisesRegex(ValueError, 'Incoherent'):
            source.check_reception_thresholds([low,row(2.5,F(1,4))])

    def test_tied_auc(self):
        self.assertEqual(source.auc([(F(1,2),1),(F(1,2),0)]),.5)
        self.assertIsNone(source.auc([(F(1,2),1)]))

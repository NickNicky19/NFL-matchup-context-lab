import unittest
from fractions import Fraction as F
from unittest.mock import patch

from lab.s79_residual import LOCAL, PRIMARY
from lab.s80_probability import check_forecast, lists_report


class ProbabilityIdentityTests(unittest.TestCase):
    def test_exact_complement_and_contraction(self):
        for q in (F(0), F(7, 16), F(1, 2), F(19, 21), F(1)):
            for state in ('over', 'under'):
                check_forecast(dict(laws={LOCAL:(q,None),PRIMARY:(F(1,4)+q/2,None)},
                                    qualified=True,state=state))

    def test_reject_invalid_controls(self):
        with self.assertRaisesRegex(ValueError,'availability'):
            check_forecast(dict(laws={LOCAL:(F(1,2),None)}))
        with self.assertRaisesRegex(ValueError,'contraction'):
            check_forecast(dict(laws={LOCAL:(F(1),None),PRIMARY:(F(1,4),None)}))
        with self.assertRaisesRegex(ValueError,'nondecisive'):
            check_forecast(dict(laws={LOCAL:(F(1),None),PRIMARY:(F(3,4),None)},
                                qualified=True,state='dnp'))

    def test_list_dependence_unresolved_and_exact_membership(self):
        rows = [dict(case_id=i, person=i, game=i//2, week=8, ranks={LOCAL:('under',F(3,4))},
                     state='under' if i<5 else 'unknown') for i in range(6)]
        members = [(i,'under','win' if i<5 else 'unknown') for i in range(6)]
        orders = [dict(mask='common',category='all',side='under',week=8,method=m,members=members)
                  for m in (LOCAL,PRIMARY)]
        with patch('lab.s80_probability.gz_records',return_value=orders):
            results, count = lists_report(None,rows,[8,9])
        r=next(x for x in results if x['mask']=='common' and x['category']=='all' and x['side']=='under')
        self.assertEqual((count,r['same_game_pairs'],r['unfilled'],r['unknown'],r['win']), (1,3,6,1,5))
        self.assertEqual((r['fully_decided'],r['all_hit'],r['potential_all_hit']), (0,0,1))
        orders[1]['members']=members[::-1]
        with patch('lab.s80_probability.gz_records',return_value=orders):
            with self.assertRaisesRegex(ValueError,'changed order'):
                lists_report(None,rows,[8])

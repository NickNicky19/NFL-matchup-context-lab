from fractions import Fraction as F
import unittest

from lab.s81_qa import CHALLENGER, order, outcome, probability_metrics, unique


class SeparateReferenceTests(unittest.TestCase):
    def test_join_rejects_repeated_identity(self):
        with self.assertRaisesRegex(ValueError,'Duplicate original identity'):
            unique([{'id':9}, {'id':9}], lambda r:r['id'])

    def test_statistical_credit_without_positive_usage(self):
        g=dict(actual=0,statistical_side='under',source_state='known statistical outcome; offensive use unconfirmed',
               offensive_appearance=False)
        self.assertEqual(outcome(g,dict(line=0.5)),('unconfirmed',False))
        g.update(source_state='qualified offensive appearance',offensive_appearance=True)
        self.assertEqual(outcome(g,dict(line=0.5)),('under',True))
        with self.assertRaisesRegex(ValueError,'outcome and frozen threshold'):
            outcome(g,dict(line=-0.5))

    def test_dnp_and_unknown_keep_distinct_states(self):
        for source,expected in [('statistical DNP','dnp'),('unknown','unknown')]:
            self.assertEqual(outcome(dict(actual=None,statistical_side=expected,source_state=source,
                             offensive_appearance=None),dict(line=0.5)),(expected,False))

    def test_infinite_loss_and_ties(self):
        r=probability_metrics([(F(0),True),(F(0),False),(F(1),False)])
        self.assertEqual(r['zero_mass'],2)
        self.assertIsNone(r['log_loss'])
        self.assertEqual(r['auc'],0.25)
        self.assertAlmostEqual(r['brier'],2/3)

    def test_fixed_pool_can_disagree_with_preferred_side(self):
        rows=[dict(case_id=cid,athlete=player,issued=3,line=0.5,scale=1,lean_margin=0)
              for cid,player in [('a','alice'),('b','alice'),('c','bob')]]
        law={'a':F(1,4),'b':F(1,3),'c':F(3,4)}
        self.assertEqual(order(rows,law,'over',False,CHALLENGER),[('c','over'),('b','over')])
        self.assertEqual(order(rows,law,'over',True,CHALLENGER),[('c','over')])
        self.assertEqual(order(rows,law,'under',True,CHALLENGER),[('a','under')])

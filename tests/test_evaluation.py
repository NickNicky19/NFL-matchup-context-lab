from datetime import date
import unittest
from lab.evaluate import (ActionLaw, available_at_origin, block_mae_difference, independence_benchmark,
                          no_vig_decimal, probability_scores, study_origin, ticket_status)

class ScientificContracts(unittest.TestCase):
    def test_no_fit_without_qualified_probabilities(self):
        report=probability_scores([('one','OVER',None),('two','UNKNOWN',None)])
        self.assertEqual(report['eligible'],2)
        self.assertEqual(report['graded'],0)
        self.assertIsNone(report['log_loss'])
        self.assertTrue(all(v['n']==0 for v in report['reliability']['OVER']))

    def test_exhaustive_outcomes_and_invalid_values(self):
        for v in [(.7,.3,.1),(True,0,0),(float('nan'),1,0)]:
            with self.assertRaises(ValueError):ActionLaw(*v)
        law=ActionLaw(.7,.2,.1)
        self.assertAlmostEqual(sum(law.unconditional(.8,'ALL_NONACTION_VOID').values()),1)
        with self.assertRaises(ValueError):law.unconditional(.8,'UNKNOWN')
        with self.assertRaises(ValueError):no_vig_decimal(1.9,1.9,common_quote=False,two_way_no_push=True)
        self.assertEqual(no_vig_decimal(2,2,common_quote=True,two_way_no_push=True), ActionLaw(.5,.5,0))

    def test_proper_scores_and_reliability(self):
        law=ActionLaw(.9,.1,0)
        cases=[('a','OVER',law),('b','UNDER',law),('c','VOID',law),('d','DNP',None)]
        score=probability_scores(cases)
        self.assertAlmostEqual(score['brier_multiclass_sum'],.82)
        self.assertEqual(score['coverage'],.5)
        self.assertEqual(score['reliability']['OVER'][9]['observed_frequency'],.5)
        with self.assertRaises(ValueError):probability_scores(cases+cases[:1])

    def test_leakage_cutoff_and_dst(self):
        self.assertEqual(study_origin(date(2026,12,2))[0].hour,14)
        self.assertEqual(study_origin(date(2026,9,2))[0].hour,13)
        times={k:f'2026-12-02T{h}:00:00Z' for k,h in zip(
            ('observed_at','source_updated_at','available_at','first_capture','cutoff','issued','kickoff'),
            ('11','12','12','13','14','16','20'))}
        self.assertTrue(available_at_origin(**times))
        times['source_updated_at']='2026-12-02T15:00:00Z'
        self.assertFalse(available_at_origin(**times))
        times['available_at']=None
        self.assertFalse(available_at_origin(**times))

    def test_block_matched_and_missing(self):
        result=block_mae_difference([('a',1,10,11,10),('b',2,4,5,4),('c',3,3,None,4)])
        self.assertEqual((result['matched'],result['blocks'],result['interval']),(2,2,[-1,-1]))

    def test_whole_ticket_settlement(self):
        ids=list(enumerate(['WIN']*6))
        self.assertEqual(ticket_status(ids),'ALL_HIT')
        for state,expected in [('UNKNOWN','UNRESOLVED'),('LOSS','HAS_LOSS'),('VOID','PUSH_OR_VOID_CONTRACT_REQUIRED')]:
            self.assertEqual(ticket_status(ids[:5]+[(5,state)]),expected)
        self.assertAlmostEqual(independence_benchmark([.8]*6)['probability'],.262144)
        with self.assertRaises(ValueError):ticket_status(ids[:5]+[ids[0]])

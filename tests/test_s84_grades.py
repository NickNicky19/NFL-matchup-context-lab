"""Denominators and identity preservation in dated prospective grade reporting."""
import unittest
from lab import s84_grades as g


def case(key, category, direction='over', raw=10):
    return dict(offer_id=key,gsis=key,game='game1',category=category,classic=10,raw=raw,
                probability_over={'contracted':[3,5] if raw is not None else None},
                directions={'classic':direction,'raw':direction if raw is not None else 'abstain',
                            'contracted':direction if raw is not None else 'abstain'})


class GradePanels(unittest.TestCase):
    def packet(self):
        return dict(cases=[case('a','rec'),case('b','pass_yd','under'),case('c','rec',raw=None)],
                    lists=[dict(comparator='contracted',mode='complete',method='classic',side='over',
                                common=2,side_eligible=2,opposite_or_abstain=0,first6=['a','c'])])

    def test_unknown_dnp_and_unfilled_are_preserved_in_requested_capacity(self):
        issue=self.packet();units={'a':['awaiting final',None],'b':['under',4],'c':['statistical DNP',None]}
        d=g.sleeper_panels(issue,{'units':units})
        arm=d['first_six'][0]
        self.assertEqual((arm['requested'],arm['filled'],arm['unfilled'],arm['unknown'],arm['dnp'],arm['losses']),(6,2,4,1,1,0))
        self.assertEqual(arm['confirmed_wins_per_requested'],0)
        self.assertFalse(arm['completely_graded'])
        self.assertFalse(arm['all_hit'])
        all_rows=[r for r in d['ordinary_by_category_side'] if r['category']=='all' and r['method']=='raw']
        self.assertTrue(all(r['eligible']==3 and r['supported']==2 and r['abstentions']==1 for r in all_rows))
        self.assertTrue(all(r['issued']+r['other_side']+r['abstentions']==r['eligible'] for r in all_rows))

    def test_category_allocation_does_not_create_new_six_slot_lists(self):
        issue=self.packet();d=g.sleeper_panels(issue,{'units':{'a':['over',12],'b':['under',4],'c':['under',3]}})
        parts=d['first_six_category_membership']
        self.assertEqual(sum(r['allocated_slots'] for r in parts),2)
        self.assertTrue(all('requested' not in r for r in parts))
        unsupported=[r for r in d['ordinary_by_category_side'] if r['category']=='chart_ppr']
        self.assertEqual(len(unsupported),6)
        self.assertTrue(all(r['eligible']==r['issued']==r['filled']==0 and r['forecast_coverage'] is None for r in unsupported))

    def test_changed_membership_or_removed_outcome_cannot_enter_report(self):
        issue=self.packet();units={'a':['over',12],'b':['under',4],'c':['under',3]}
        issue['lists'][0]['first6']=['a','a']
        with self.assertRaisesRegex(ValueError,'identity'):g.sleeper_panels(issue,{'units':units})
        issue=self.packet()
        with self.assertRaisesRegex(ValueError,'population'):g.sleeper_panels(issue,{'units':{'a':['over',12]}})


if __name__=='__main__':unittest.main()

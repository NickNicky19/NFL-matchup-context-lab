import unittest
from decimal import Decimal

from lab.s77_portfolios import Leg, Offer, build_tickets
from lab.s77_portfolio_repeat import score_entry_set, unrestricted_prefix, verify_protocol


def leg(i,players):
    offer=Offer(i,str(i),8,'source','bound',str(i%4),tuple(players),'rec','full',Decimal('2.5'),'B')
    return Leg(offer,'over',.9-i/100)


class RepeatedPortfolioTests(unittest.TestCase):
    def test_unlimited_reuse_preserves_one_prefix_per_size(self):
        pool=[leg(i,[i]) for i in range(12)]
        ids=unrestricted_prefix(pool)
        sizes=verify_protocol()['schedules']['3x6+10x2']
        metrics,extra=score_entry_set(ids,sizes,{v.offer.i:v for v in pool},dict.fromkeys(ids,'wins'))
        self.assertEqual(metrics['all_hit'],13)
        self.assertEqual(extra['distinct_all_hit_tickets'],2)
        self.assertEqual(extra['duplicate_completed_tickets'],11)
        self.assertEqual(extra['max_entries_lost_simultaneously_one_player'],13)
        self.assertEqual(len({tuple(t) for t in build_tickets(pool,sizes,'U')}),13)

    def test_all_two_can_report_many_wins_on_one_outcome(self):
        pool=[leg(0,['p','q']),leg(1,['q']),leg(2,['r'])]
        ids=unrestricted_prefix(pool)
        self.assertEqual(ids,[0,2])
        totals,extra=score_entry_set(ids,[2]*19,{v.offer.i:v for v in pool},dict.fromkeys(ids,'wins'))
        self.assertEqual((totals['all_hit'],extra['distinct_all_hit_tickets']),(19,1))

    def test_dnp_and_loss_keep_partial_distinct(self):
        pool=[leg(0,['a']),leg(1,['b'])]
        ids=unrestricted_prefix(pool)
        legs={v.offer.i:v for v in pool}
        c,_=score_entry_set(ids,[2,2,6],legs,{0:'dnp',1:'wins'})
        self.assertEqual((c['unresolved'],c['all_hit'],c['unfilled_entries']),(2,0,1))
        c,_=score_entry_set(ids,[2,2,6],legs,{0:'dnp',1:'losses'})
        self.assertEqual((c['guaranteed_loss'],c['loss_with_other_unresolved'],c['incomplete_with_known_loss']),(2,2,1))

import unittest
from unittest.mock import patch
from itertools import combinations
from lab import s91 as s, s91_ready as ready, s86_shadow as fit
from fractions import Fraction


def row(i):
    return dict(week=15,event=i//2,athlete=i)


class Attribution(unittest.TestCase):
    def test_equal_players_and_best_terms(self):
        rows={0:row(1),1:row(1),2:row(2)}
        p=s.plan([0,1,2],[1,0,2],rows)
        self.assertEqual(p['B'],{0:Fraction(1,2),1:Fraction(1,2),2:1})
        self.assertEqual(list(p['W']),[1,2])
        a=s.aggregate({15:p},rows,{0:'loss',1:'win',2:'unknown'})
        self.assertEqual(a['term'],.5)
        self.assertEqual(a['order'],0)
        self.assertEqual(a['versus_board']['unknown_bounds'],[.5,.5])
        self.assertEqual(a['unfilled'],4)

    def test_random_draw_and_loss(self):
        rows={i:row(i) for i in range(8)}
        grades={i:('win' if i>=4 else 'loss')for i in rows}
        picks=s.plan(rows,list(range(7)),rows)
        a=s.aggregate({15:picks},rows,grades)
        self.assertEqual(a['board'],3)
        self.assertEqual(a['choice_weeks'],1)
        self.assertEqual(a['negative'],1)
        draws=list(combinations(range(7),6))
        self.assertAlmostEqual(a['top_term'],sum(sum(i>=4 for i in q)for q in draws)/len(draws))
        self.assertEqual(a['versus_board']['delta'],-1)
        self.assertEqual(a['versus_board']['omit_game'],[-1.5,.5])

    def test_uniform_wins_unfilled(self):
        rows={i:row(i)for i in range(8)}
        p=s.plan(rows,[0],rows)
        a=s.aggregate({15:p},rows,{i:'win'for i in rows})
        self.assertEqual((a['capacity'],a['direction'],a['order']),(-5,0,0))
        self.assertEqual(s.aggregate({15:s.plan([],[],{})},{},{})['unfilled'],6)

    def test_bad_orders(self):
        rows={0:row(0)}
        for eligible,picked in [([0,0],[0]),([0],[0,0]),([0],[1])]:
            with self.assertRaises(ValueError):
                s.plan(eligible,picked,rows)
        with self.assertRaises(ValueError):
            s.aggregate({14:s.plan(rows,[0],rows)},rows,{0:'win'})


class ShadowContinuation(unittest.TestCase):
    def test_mixed_week(self):
        pub=dict(season=2026,week=15)
        for week in (14,16):
            with self.assertRaises(ValueError):
                fit.issue_week(dict(pub,cases=[pub,dict(pub,week=week)]),pub)
        with self.assertRaises(ValueError):
            fit.issue_week(dict(pub,cases=[pub]),dict(pub,week=14))

    def test_pending_week_no_append(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as t, patch.object(ready,'reopen',return_value=(
                 dict(cases=[dict(week=15,season=2026,game='g')],lists=[]),{},
                 dict(observed_at='2026-12-17T03:00:00Z'))),patch.object(
                 ready.prior.intake,'resolve',return_value=(dict(receipt_sha256='a'),None,
                 dict(season=2026,assets={},events=[],revision='x'),dict(main_commit='head'))),patch.object(
                 ready.prior,'persist') as write,patch.object(ready.prior.intake,'utc',return_value='2026-12-18T00:00:00Z'):
            x=ready.run(Path(t),15,append=True)
            self.assertEqual(x['accepted_games'],0)
            write.assert_not_called()

    def test_new_week_exact_signed(self):
        core=dict(season=2026,week=15)
        case=dict(core,offer_id='i',gsis='p',game='g',option_commitment='q',directions={'raw':'under'},
                  category='rush_yd',line=-.5,kickoff='2026-12-18T01:15:00Z')
        packet=dict(core,cases=[case],lists=[])
        pub=dict(core,ordered_membership_sha256='a',private_packet_sha256='b')
        def run(value,finals):
            return fit.score(packet,pub,[value],dict(assets={},revision='x'),finals,'2026-12-18T05:00:00Z')[0]
        self.assertEqual(run(('under',-1),['g'])['week'],15)
        self.assertEqual(run(('over',0),['g'])['categories'][0]['verified_zeros'],1)
        self.assertEqual(run(('unresolved',None),[])['categories'][0]['pending'],1)
        with self.assertRaises(ValueError):
            run(('dnp',None),[])

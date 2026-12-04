import json
from pathlib import Path
from random import Random
import tempfile
import unittest

from lab import s77_intake as intake, s77_matchup as matchup


def schedule():
    rows=[]
    for w in range(1,7):
        for i in range(0,32,2):
            a,b=f"T{i:02}",f"T{i+1:02}"
            rows.append(dict(season=2026,week=w,home=a,away=b,game=f"G{w:02}{i:02}",event=str(w*100+i),
                             kickoff=f"2026-09-{w:02}T18:00:00+00:00"))
    return rows


def frame(games):
    rows=[]
    for g in games:
        for club,opp in ((g['home'],g['away']),(g['away'],g['home'])):
            n=2 if int(club[1:])%3==0 else 1
            for i in range(n):
                rows.append(dict(season=2026,week=g['week'],game=g['game'],event=g['event'],team=club,opponent=opp,
                                 gsis=f"{club}-{i}",role="WR",appearance="Positive offensive participation",snaps=20,
                                 stats={"rec":3},group_qualified={"rec":True}))
    return rows


def offer(**changes):
    return dict(offer_id="o",season=2026,week=6,role="WR",category="rec",line=2.5,primary=True,book="dk",
                gsis="T00-0",team="T00",opponent="T01",provider=3.7,full=3.5,game="G0600",event="600")|changes


class Intake(unittest.TestCase):
    def test_exact_price_only_binds_to_own_book_line_and_side(self):
        p={"key":"rec","line":4.5,"line_from":"dk","over":7,"dk_open":5.5,
           "sleeper":{"line":2.5,"under":1.67}}
        self.assertEqual(intake.offered(p),[('dk',4.5,True,None,None),('sleeper',2.5,False,None,1.67)])
        p.update(line=2.5,line_from="sleeper")
        self.assertEqual(intake.offered(p),[('sleeper',2.5,True,None,1.67)])
        p.update(line_from="ours",sleeper={})
        self.assertEqual(intake.offered(p),[])

    def test_source_order_is_exact_sided_and_duplicate_rejected(self):
        p=dict(player_id=21,game_id=42,key="rush_yd",line_from="dk",line=31.5,direction="over",score=.5)
        rows=dict(picks=dict(over=[p],under=[]))
        ordered=intake.original_picks(rows); self.assertEqual(ordered["42","21","rush_yd","dk",31.5]["website_rank"],1)
        self.assertNotIn(("42","21","rush_yd","sleeper",31.5),ordered)
        rows["picks"]["over"].append(p.copy())
        with self.assertRaisesRegex(ValueError,"Duplicated"):intake.original_picks(rows)

    def test_no_unmarked_synthetic_provider_zero_or_incomplete_sum(self):
        x={"key":"rec","proj":0}
        self.assertIsNone(intake.literal_projection({"proj":{"rec":0,"_presence":{"original_components":{}}}},x))
        self.assertEqual(intake.literal_projection({"proj":{"rec":0}},x),0)
        self.assertIsNone(intake.literal_projection({"proj":{"rush_yd":5}},{"key":"rush_rec_yd","proj":5}))

    def test_local_release_reproducibility_and_late_clock_rejection(self):
        self.assertEqual(intake.digest((intake.ROOT/intake.REG).read_bytes()),intake.REG_SHA)
        with self.assertRaises(ValueError):intake.instant("2026-09-01T00:00:00")
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'x.gz';expected=intake.archive_rows(f,[{"p":0},{"p":None}])
            self.assertEqual(intake.archive_rows(f,[{"p":0},{"p":None}]),expected)
            with self.assertRaisesRegex(ValueError,"Conflicting"):intake.archive_rows(f,[{"p":None}])


class HistoryAndMatchup(unittest.TestCase):
    def setUp(self):
        self.g=schedule(); self.p=frame(self.g)

    def test_earlier_only_mutation_order_ties_sources_and_unqualified_neutrality(self):
        f=matchup.diagnostic(offer(),matchup.History(self.p,self.g),detail=True)
        self.assertTrue(f["qualified"]);self.assertEqual(f["defense_rank"],1)
        self.assertEqual((f["rankable_defenses"],f["player_n"],f["defense_games"]),(32,5,5))
        self.assertEqual(f["rank_score"],7/9)
        for r in self.p:
            if r['week']==6:r['snaps']=0;r['stats']={'rec':-1000};r['group_qualified']={}
        Random(20).shuffle(self.p);Random(15).shuffle(self.g)
        self.assertEqual(matchup.diagnostic(offer(),matchup.History(self.p,self.g),detail=True),f)
        f=matchup.diagnostic(offer(gsis=None),matchup.History(self.p,self.g))
        self.assertFalse(f['qualified']);self.assertIsNone(f['rank_score'])

    def test_equal_games_preserve_true_zero_and_have_different_unit_from_individuals(self):
        for r in self.p:
            if r['team']=='T00' and r['week']==1:r['stats']['rec']=0
            if r['team']=='T00' and r['week']==1 and r['gsis']=='T00-1':r['snaps']=1
        d=matchup.diagnostic(offer(),matchup.History(self.p,self.g),detail=True)
        self.assertEqual(d['peer_appearances'],9);self.assertEqual(d['defense_rate'],.8)
        self.assertNotEqual(d['defense_rate'],8/9)
        self.assertEqual(d['player_over'],4);self.assertEqual(d['last3_hits'],3)
        self.assertTrue(all(q[0].startswith('G0') for q in d['defense_game_evidence']))

    def test_realized_prior_peer_differs_from_prior_expected_and_unknown_is_not_zero(self):
        for r in self.p:
            if r['team']=='T00' and r['week']==4:r['stats']['rec']=None
        h=matchup.History(self.p,self.g)
        a=matchup.diagnostic(offer(),h,peer_basis="realized")
        b=matchup.diagnostic(offer(),h,peer_basis="expected")
        self.assertEqual((a['player_n'],a['last3_hits'],a['defense_games']),(4,2,4))
        self.assertEqual((b['defense_games'],b['rankable_defenses']),(1,0))
        self.assertFalse(b['qualified']);self.assertIn('insufficient_distinct_defense_games',b['reasons'])

    def test_defense_game_and_calendar_windows_cut_before_missingness(self):
        for r in self.p:
            if r['team']=='T00' and r['week']==4:r['group_qualified']={'rec':False}
        d=matchup.diagnostic(offer(),matchup.History(self.p,self.g),player_window=("appearances",3),defense_window=("games",3))
        self.assertEqual((d['player_appearances'],d['player_n'],d['defense_scheduled_games'],d['defense_games']),(3,3,3,2))
        rows=[dict(week=w) for w in (1,2,4,6)]
        self.assertEqual(tuple(r['week'] for r in matchup.restrict(rows,7,("calendar",3),"appearances")),(4,6))
        self.assertEqual(tuple(r['week'] for r in matchup.restrict(rows,7,("appearances",3),"appearances")),(2,4,6))
        with self.assertRaises(ValueError):matchup.restrict(rows,7,("games",3),"appearances")

    def test_opponent_eligibility_role_source_and_exact_half_point(self):
        h=matchup.History(self.p,self.g)
        self.assertIn('not_half_point',matchup.diagnostic(offer(line=2),h)['reasons'])
        self.assertIn('not_original_primary_threshold',matchup.diagnostic(offer(primary=False),h)['reasons'])
        self.assertIn('raw_full_disagreement_or_point_unavailable',matchup.diagnostic(offer(full=2),h)['reasons'])
        self.assertIn('unsupported_statistical_contract',matchup.diagnostic(offer(category="fpts"),h)['reasons'])
        with self.assertRaisesRegex(ValueError,"Duplicate"):matchup.History(self.p+[self.p[0]],self.g)
        with self.assertRaisesRegex(ValueError,"Duplicate"):matchup.History(self.p,self.g+[self.g[0]])

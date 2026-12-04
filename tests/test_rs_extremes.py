from copy import deepcopy
from datetime import timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import rs_extremes as core,rs_extremes_grade as grade,rs_extremes_offers as offers
from lab import rs_extremes_public_grade as public,rs_extremes_scores as scores,rs_extremes_tails as tails


def player(week,team="A",role="RB",pid="p",carries=(),recs=()):
    return dict(week=week,season=2026,team=team,opponent="B" if team=="A" else "A",position=role,
                gsis_id=pid,event=f"2026_{week:02d}_A_B",appearance="Positive offensive participation",
                plays={"longest_rush":list(carries),"longest_reception":list(recs)},
                periods={"FULL":{"rec":len(recs),"rush_att":len(carries)}},longest_reception=max(recs,default=None),
                first_five_count=min(5,len(carries)),first_five_qualified=sum(carries[:5]) if len(carries)>=5 else None)


class Controls(unittest.TestCase):
    def test_signed_zero_partial_and_unbound_counts(self):
        r=player(1,carries=(-7,3,2,1,1,100),recs=(-4,-1))
        self.assertEqual(core.observed(r,core.FIRST),(6,0))
        self.assertEqual(core.observed(r,core.LONG),(2,-1))
        no=player(1,carries=(43,),recs=())
        self.assertEqual(core.observed(no,core.FIRST),(1,"N"))
        self.assertEqual(core.observed(no,core.LONG),(0,"N"))
        no["periods"]["FULL"]["rec"]=None
        self.assertIsNone(core.observed(no,core.LONG))
        with self.assertRaisesRegex(ValueError,"reconciliation"):
            core.observed(dict(r,first_five_qualified=100),core.FIRST)

    def test_volume_pool_uses_each_games_own_earlier_inputs_and_permutation(self):
        people=[player(w,carries=tuple(range(w)),recs=[-2,w*3]) for w in range(1,9)]
        schedule={r["event"]:dict(home_team="B",away_team="A",espn=str(r["week"]),season=2026,week=r["week"]) for r in people}
        extra=[player(w,"B","WR","other",recs=[v for v in range(w)]) for w in range(1,9)]
        def at7(p):
            return [r for r in core.stream(p,schedule,{},seasons=(2026,),stop=(2026,7)) if r["week"]==7]
        before=at7(people+extra)
        later=deepcopy(people+extra)
        for i,r in enumerate(later):
            if r["week"]>=7:
                later[i]=player(r["week"],r["team"],r["position"],r["gsis_id"],(500,)*5,(500,))
        after=at7(list(reversed(later)))
        self.assertEqual(before,after)
        rb=next(r for r in before if r["target"]==core.FIRST)
        self.assertEqual(rb["support"]["earlier_opportunity_mean"],5)
        self.assertEqual(rb["support"]["opponent_distinct_games"],3)
        self.assertIn("opponent",rb["forecasts"])
        self.assertTrue(all("actual" not in r and "outcome_known" not in r for r in before))

    def test_exact_offer_four_states_and_decisive_scoring(self):
        f=core.encode_law({"N":.2,-4:.1,0:.1,10:.4,20:.2})
        s=offers.probabilities(f,10)
        self.assertEqual(s["positive_offensive_appearance"],[.2,.2,.2,.4])
        self.assertEqual(s["given_catch"],[.25,.25,.5]);self.assertEqual(s["given_catch_decisive_over"],.5)
        label,loss=grade.assessment(s,{"actual":"N"},10)
        self.assertEqual(label,0);self.assertNotIn("catch_three_class_brier",loss)
        self.assertAlmostEqual(loss["four_class_brier"],.88)
        label,loss=grade.assessment(s,{"actual":10},10)
        self.assertEqual(label,3);self.assertNotIn("decisive_binary_brier",loss)
        half=offers.probabilities(f,10.5);self.assertEqual(half["positive_offensive_appearance"][3],0)
        self.assertEqual(grade.assessment(s,{"actual":None},10),None)
        no=core.encode_law({"N":1});self.assertIsNone(offers.probabilities(no,10)["given_catch"])
        self.assertIsNone(grade.assessment(offers.probabilities(no,10),{"actual":20},10)[1]["four_class_log_loss"])

    def test_conditional_crps_has_distinct_domain_from_joint_probability(self):
        f=core.encode_law({"N":.5,0:.25,20:.25})
        z=scores.losses({"actual":20,"forecasts":{"p":f}},"p")
        self.assertEqual(z["conditional_crps"],5);self.assertEqual(z["conditional_mae"],10)
        self.assertAlmostEqual(z["joint_ge_20_brier"],.75**2)
        self.assertNotIn("conditional_crps",scores.losses({"actual":"N","forecasts":{"p":f}},"p"))
        self.assertIsNone(scores.logloss(0))

    def test_original_pregame_case_keys_and_five_native_arms(self):
        packet,rows=public.reopen(core.ROOT)
        self.assertEqual((len(rows),len(packet["games"])),(419,14))
        self.assertTrue(all(set(r["forecasts"])<=set(public.NATIVE) for r in rows))
        self.assertEqual(sum(r["target"]==core.LONG for r in rows),336)
        self.assertEqual(len({r["player"] for r in rows}),336)

    def test_final_grading_qualifies_case_and_refuses_lost_numeric_or_nonqualification(self):
        orig,rows=public.reopen(core.ROOT)
        r=next(r for r in rows if r["target"]==core.FIRST)
        g=r["event"];t=r["team"];o=r["opponent"]
        actor=player(13,t,"RB",r["player"],(-4,3,3,1,-3),())
        actor.update(event=g,opponent=o,carry_sequence=[1,3,8,9,22],longest_reception_plays=[])
        sides=[{"event":g,"team":i,"opponent":j} for i,j in ((t,o),(o,t))]
        d={"period_player_games":[actor],"period_team_games":sides,"events":[g]}
        z=public.grade(core.ROOT,d,source_revision="r1",observed_at="2026-12-19T23:59:00Z")
        self.assertEqual(z["known"],2)
        picks=[v for v in z["case_grades"] if v["qualification"] is not None]
        self.assertEqual(sorted((v["qualification"],v["signed_yards"]) for v in picks),[(False,None),(True,0)])
        with self.assertRaisesRegex(ValueError,"not yet begun"):
            public.grade(core.ROOT,d,source_revision="r1",observed_at="2026-11-01T00:00:00Z")
        drops,held=grade.choose({g:{"1":{"actual":0},"2":{"actual":"N"}}},{g:{"1":{"actual":0},"2":{"actual":None}}})
        self.assertEqual(drops,{});self.assertEqual(held,[g])

    def test_tails_preserve_individual_assignment_and_all_role_team_maximum(self):
        sides=[dict(event="g",team=t,opponent=op,week=1,qualified={"rec":True},periods={"FULL":{"rec":n}})
               for t,op,n in (("A","B",2),("B","A",0))]
        plays=[["g",1,1,1,[["A","p",{"rec":1,"rec_yd":-2}],["A","other",{"rec_yd":77}]]],
               ["g",2,2,1,[["A","lineman",{"rec":1,"rec_yd":48}]]]]
        rows=tails.team_rows(2026,plays,sides)
        self.assertEqual(rows[0]["plays"],[-2,48]);self.assertEqual(rows[1]["plays"],[])
        plays[1][4][0][1]=None
        self.assertIsNone(tails.team_rows(2026,plays,sides)[0]["plays"])
        self.assertAlmostEqual(tails.shift(.4,.2,.2),.4)
        self.assertEqual(tails.shift(0,.5,.01),0)
        with self.assertRaisesRegex(ValueError,"Late"):
            tails.historical_stats([player(3)],[],3)

    def test_defense_games_get_equal_weight_and_catch_denominators_do_not(self):
        # Opposing one catch in game 1 plus two receiver appearances in game 2.
        hist=[player(1,role="WR",pid="a",recs=[41]),player(2,role="WR",pid="b",recs=[0]),
              player(2,role="WR",pid="c",recs=[4,5,6])]
        stat=tails.historical_stats(hist,[],3)
        self.assertEqual(stat["individual_game_rate","WR","B",40][:2],[1,2])
        self.assertEqual(stat["catch_rate","WR","B",40][:2],[1,5])

    def test_stable_provider_inputs_exclude_late_duplicate_or_unbound_rows(self):
        r=dict(category="rec",gsis="p",none=2.2,event="e",team="LA",opponent="JAC",position="WR",week=7,last_feature_week=6)
        self.assertEqual(len(core.provider_points([r])),1)
        self.assertEqual(core.provider_points([r,r]),{})
        self.assertEqual(core.provider_points([dict(r,last_feature_week=7),dict(r,gsis=None)]),{})


if __name__=="__main__":
    unittest.main()

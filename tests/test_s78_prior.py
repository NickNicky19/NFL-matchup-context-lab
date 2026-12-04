import copy
from fractions import Fraction
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from lab import s78_prior as prior
from lab import s78_prior_forward as forward
from lab.s78_prior_scores import common, intervals, scores


def source(game, week, value, year=2026, role="WR", team="GB"):
    return dict(game=game,week=week,season=year,team=team,role=role,player="stable",values={"rec":value})


def focal():
    return dict(season=2026,week=5,player="stable",role="WR",team="GB",category="rec",line=2.5)


class PriorTests(unittest.TestCase):
    def test_four_game_prior_and_effective_size(self):
        cur=prior.Sample(4,4,1)
        last=prior.Sample(10,50,6)
        law=prior.seasonal_laws(cur,[last])
        mean,p,ess=law["shrink4_1"]
        self.assertEqual(mean,3)
        self.assertEqual(p,Fraction(17,40).__float__())
        self.assertAlmostEqual(ess,64/(4+10*.4**2))
        self.assertEqual(law["last_only"][:2],[5,0.6])

    def test_missing_year_is_never_filled_from_oldest(self):
        cur=prior.Sample(6,12,3);last=prior.Sample(4,8,2)
        law=prior.seasonal_laws(cur,[last,prior.Sample(),last])
        self.assertIn("pooled_1",law)
        self.assertIn("long_all",law)
        for m in ("decay_2","pooled_2","shrink4_2","pooled_3","shrink4_3"):
            self.assertNotIn(m,law)
        self.assertEqual(set(prior.seasonal_laws(prior.Sample(3,3,1),[last])),{"last_only"})

    def test_team_role_zero_and_future_outcome_mutation(self):
        rows=[source(str(i),i,i-1) for i in range(1,5)]
        rows.extend(source("old"+str(i),i,0,2025,team="NYJ") for i in range(1,5))
        rows.extend([source("wrong_current_team",4,70,team="NYJ"),source("wrong_prior_role",1,80,2025,"CB"),
                     source("same_week",5,150),source("future_week",6,200),source("future_season",1,300,2027)])
        a=prior.History(rows).estimates(focal())
        changed=copy.deepcopy(rows)
        for r in changed:
            if (r["season"],r["week"]) >= (2026,5):
                r["values"]["rec"]=-1000
        self.assertEqual(a,prior.History(reversed(changed)).estimates(focal()))
        self.assertEqual(a[1][:2],[4,4]);self.assertEqual(a[0]["shrink4_1"][:2],[.75,.125])
        self.assertEqual(a[2],"different_prior_franchise")

    def test_nonobserved_period_does_not_create_statistical_case(self):
        h=prior.History([source(str(i),i,0,2023) for i in range(1,5)])
        games=[dict(season=2023,week=5,game="g",home="GB",away="NO"),
               dict(season=2023,week=9,game="h",home="GB",away="TEN")]
        cases=list(h.statistical_targets(games,{"WR":{"rec":3.5}}))
        self.assertEqual([o["game"] for o in cases],["g"])
        self.assertNotIn(("g","stable"),h.actual)
        with self.assertRaises(ValueError):
            prior.History([source("g",3,2),source("g",3,2)])

    def test_scoring_handles_zero_mass_tie_dnp_and_coverage(self):
        a=np.array([0.,4.,np.nan,5.]);c=np.full(4,2.5)
        p=np.array([1.,.5,0.,np.nan]);v=np.array([4.,1.,2.,np.nan])
        s=scores(a,c,v,p,np.arange(4),np.arange(4),np.arange(4),np.full(4,3.),
                 np.asarray(["known","known","statistical DNP","known"]))
        self.assertEqual((s["eligible"],s["decided"],s["graded"],s["decisions"]),(4,3,2,1))
        self.assertEqual((s["abstentions"],s["directional_abstentions"],s["statistical_dnp"]),(1,2,1))
        self.assertEqual((s["zero_mass_events"],s["log_loss_state"],s["log_loss"]),(1,"infinite",None))
        json.dumps(s,allow_nan=False)
        m,_,_=common("direction_accuracy",a,c,p,v,1-p,v)
        self.assertEqual(m.tolist(),[True,False,False,False])

    def test_cluster_intervals_preserve_constant_paired_offset(self):
        for corrected in (True,False):
            np.testing.assert_allclose(intervals(np.full(5,.125),np.array([1,1,2,3,3]),corrected),[.125,.125])
        self.assertIsNone(intervals(np.array([1.,.5]),np.array([1,1])))

    def test_earlier_history_and_schedule_are_required(self):
        with self.assertRaisesRegex(ValueError,"precedes"):
            forward.calculate({"parent_issued_at":"2026-12-05T00:00Z","status_observed":"2026-12-04T00:00Z"},
                              Path("unused"),"2026-12-04T12:00Z",{"source":{}})

    def test_list_order_unique_players_and_unfilled(self):
        cases=[]
        for ident,player,p in (("c","n",.8),("a","x",.8),("b","x",.85),("d","extra",.5)):
            models={m:dict(p_over=p,side="over" if p>.5 and m!="neutral" else None) for m in forward.MODELS}
            cases.append(dict(offer_id=ident,gsis=player,methods=models))
        rv=forward.ordered_lists(cases)
        rows=[r for r in rv if r["arm"]=="shrink4_1" and r["capacity"]==6]
        self.assertEqual([(r["side"],r["ordered"]) for r in rows],[("over",["b","c"]),("under",[]),("mixed",["b","c"])])
        self.assertTrue(all(not r["ordered"] for r in rv if r["arm"]=="neutral"))

    def test_private_issue_content_digest_required(self):
        import gzip
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);b=p/"x.gz";m=p/"m.json"
            b.write_bytes(gzip.compress(b'{}'));m.write_text(json.dumps({"private_content_sha256":"tampered"}))
            with self.assertRaisesRegex(ValueError,"do not match"):
                forward.reopen(b,m)


if __name__=="__main__":
    unittest.main()

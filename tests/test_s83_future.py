"""Same-origin offer, side, chronology, ordering, grade and source-replay boundaries."""
from datetime import datetime,timedelta,timezone
from fractions import Fraction as F
from pathlib import Path
import unittest

from lab import s83_future as f, s83_future_grade as g, s83_future_site as site
from lab.s79_residual import Donor

SLOT="2026-12-06T04:18:00+00:00"
D="2026_12_t_game"
SRC=Path(__file__).resolve().parents[1]/"reports/section83"


def row(i,raw,classic):
    return dict(offer_id=str(i),gsis="g"+str(i),event="e",game="2026_13_X_Y",role="RB",category="rec",line=2.5,
                raw=raw,classic=classic,expected_snaps=20,lean=.1,rec_control=None)


def donors():
    return [Donor(2026,i%4+1,str(i),"gsis:g"+str(i),"rec","RB","DET",F(2),F(i%4),F(20),F(1,2)) for i in range(24)]


class TestFuture(unittest.TestCase):
    def test_capture_limits(self):
        f.window(SLOT,"2026-12-06T04:18:30+00:00",SLOT)
        for s,e in (("04:17:59","04:18:01"),("04:18:06","04:18:07"),("04:18:04","04:18:31"),("04:18:03","04:18:02")):
            with self.assertRaises(ValueError):f.window("2026-12-06T"+s+"Z","2026-12-06T"+e+"Z",SLOT)
        with self.assertRaises(ValueError):f.window(SLOT,SLOT,"2026-12-05T04:18:00Z")

    def test_rank_pool_disagreement_and_fallback(self):
        a,b,c=row(1,1,4),row(2,5,3),row(3,None,6)
        cases=f.score([a,b,c],donors(),2026,13)
        lists=f.orders(cases)
        def find(mode,side,method):
            return next(r for r in lists if (r["comparator"],r["mode"],r["side"],r["method"])==("raw",mode,side,method))
        self.assertEqual(find("fixed_side","over","raw")["ordered"],["2","1"])
        self.assertEqual(find("fixed_side","over","raw")["opposite_or_abstain"],1)
        self.assertEqual(find("complete","over","raw")["ordered"],["2"])
        self.assertEqual(find("complete","under","raw")["ordered"],["1"])
        self.assertEqual(find("complete","over","classic")["common"],2)
        self.assertIsNone(cases[-1]["probability_over"]["contracted"])
        self.assertEqual(cases[-1]["probability_over"]["neutral"],[1,2])

    def test_game_order_exact_complement_no_future_donors(self):
        a=row(1,4,4);b=dict(a,offer_id="2",line=3.5)
        cs=f.score([a,b],donors(),2026,13)
        ps=[F(*c["probability_over"]["contracted"]) for c in cs]
        self.assertGreaterEqual(ps[0],ps[1])
        self.assertTrue(all(0<p<1 and p+(1-p)==1 for p in ps))
        order=f.orders(cs)
        self.assertTrue(all(len(r["ordered"])<=1 for r in order))
        self.assertEqual(f.orders(list(reversed(cs))),order)
        with self.assertRaises(ValueError):f.score([a],donors(),2026,3)

    def test_missing_grade_cannot_erase_known(self):
        prev={"a":["under",0],"b":["awaiting final",None]}
        vals,held=g.preserve(prev,{"a":["unknown participation or credit",None],"b":["statistical DNP",None]})
        self.assertEqual((vals["a"],held),(["under",0],["a"]))
        with self.assertRaises(ValueError):g.preserve(prev,{"a":["over",2]})

    def test_real_published_board_and_projection(self):
        docs=[f.load(SRC/n) for n in ("future-issue.json","future-grade.json","future-prizepicks-producer-scan.json","future-week14-source.json")]
        self.assertEqual(site.table(*docs),f.load(SRC/"forward-site.json"))
        u,g0,pp,w=docs
        self.assertEqual(u["coverage"]["eligible"]+sum(u["coverage"]["exclusions"].values()),u["coverage"]["nfl_groups"])
        self.assertTrue(all(r["common"]<=u["coverage"]["eligible"] and r["filled"]==6 for r in u["lists"]))
        self.assertEqual(sum(g0["summary"]["outcomes"].values()),u["coverage"]["eligible"])
        self.assertFalse(w["qualified"])
        self.assertLess(f.instant(u["observed"]),f.instant(u["issued_at"]))
        self.assertLess(f.instant(f.load(SRC/"future-issue-readback.json")["readback_utc"]),f.instant(u["earliest_kickoff"]))


if __name__=="__main__":unittest.main()

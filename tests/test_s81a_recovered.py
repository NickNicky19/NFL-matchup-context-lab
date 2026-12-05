import unittest
from fractions import Fraction as F
from lab.s81a_recovered import board,ordered_lists,probabilities
from lab.s81a_recovered_coherence import interpolate,corrected
from lab.s81a_recovered_score import metrics,list_panel


def snapshot(side="over", line="2.5", at="2026-09-20T16:05:00+00:00", variant="standard", ident="p", **kw):
    return dict(week=2,event="g",athlete=ident,category="rec",position="WR",team="NE",opponent="NYJ",
                period="full-game statistical",side=side,variant=variant,line=line,quote_at=at,scheduled_kickoff="2026-09-20T17:00:00+00:00",
                ids=[side+line+at],**kw)


class RecoveredExactLines(unittest.TestCase):
    def test_common_cutoff_revised_one_side_and_stale_terms(self):
        v=[snapshot(),snapshot("under"),snapshot("over","3.5","2026-09-20T16:15:00+00:00")]
        self.assertEqual(board(v,"weekly-standard")[0],[])
        self.assertEqual(len(board(v,"game-K30-side")[0]),2)
        v[2]["quote_at"]="2026-09-20T16:32:00+00:00"
        rows,_=board(v,"weekly-standard")
        self.assertEqual((len(rows),rows[0]["line"],rows[0]["sides"]),(1,"5/2",["over","under"]))
        with self.assertRaisesRegex(ValueError,"Post-kickoff"):
            board([dict(v[1],quote_at=v[1]["scheduled_kickoff"])],"weekly-standard")

    def test_ambiguity_duplicates_and_exact_native_tier(self):
        v=[snapshot(),snapshot("under"),snapshot("over","3.5")]
        self.assertFalse(board(v,"weekly-standard")[0])
        rows,_=board([snapshot(),snapshot(),snapshot("under"),snapshot("over","4.5",variant="goblin")],"weekly-standard")
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0]["quotes"]["over"]["ids"]),1)
        self.assertEqual(board([snapshot(at="2026-09-18T16:30:00+00:00")],"game-K30-side")[0],[])

    def test_zeros_ties_personal_fallback_and_coherence(self):
        base=[-1,0,0,2]
        p=probabilities(base,[],F(0))
        self.assertEqual(p["league-2025"],p["player-shrink8"])
        self.assertEqual(p["league-2025"][0],[F(3,11),F(5,11),F(3,11)])
        self.assertEqual(sum(interpolate(F(3,4),F(1,4))),1)
        with self.assertRaises(ValueError):interpolate(F(1,3),F(2,3))
        x=dict(case="a",line="0",position="WR",category="rec",personal_fallback=True,athlete="p",laws={"league-2025":list(map(str,p["league-2025"][0]))})
        adjusted=corrected(x,{("WR","rec"):base})
        self.assertEqual(F(adjusted["laws"]["league-2025"][1]),F(2,5))
        original=dict(x,line="3/2")
        self.assertEqual(corrected(original,{}),original)

    def test_order_unchanged_under_outcome_mutation_and_zero_tie_log(self):
        r=dict(case="c",frame="weekly-standard",week=3,event="g",athlete="p",category="rec",line="2",
               laws={"league-2025":["1/3","0","2/3"],"player-shrink8":["2/3","0","1/3"]},
               points={},personal_fallback=False)
        order=ordered_lists([r],{3})
        self.assertEqual(order,ordered_lists([dict(r,actual=999)],{3}))
        fixed=[v for v in order if (v["category"],v["method"],v["side"],v["comparison"])==("all","player-shrink8","over","fixed-side")][0]
        self.assertEqual(fixed["members"],[("c","over")])
        self.assertEqual(list_panel([fixed],{"c":{"state":"unknown"}},{"c":r})["unfilled"],5)
        score,_,_=metrics([r],"player-shrink8",{"c":{"state":"push","actual":"2"}})
        self.assertEqual((score["zero_mass"],score["log_loss_state"],score["log_loss"]),(1,"infinite",None))

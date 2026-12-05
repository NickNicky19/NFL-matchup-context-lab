import gzip
import json
from pathlib import Path
import tempfile
from fractions import Fraction as F
import unittest

from lab.s82_qa import LEAGUE, PLAYER, grade, historical_laws, market_law, ordered, reference_board
from lab.s82_qa_sources import accepted_price, instant, side_line


class IndependentSection82Tests(unittest.TestCase):
    def test_phase_and_milestone(self):
        self.assertIsNone(side_line("Over","player_pass_yds",""))
        self.assertIsNone(side_line("10+ Receiving Yards","player_rush_yds",""))
        self.assertIsNone(side_line("10+ Rushing Yards","player_rush_yds","9"))
        self.assertEqual(side_line("10+ Rushing Yards","player_rush_yds",""),("at_least",10))
        self.assertEqual(grade(10,10,True),"attained")
        self.assertEqual(grade(10,10,False),"push")
        self.assertEqual(grade(-3,0,False),"under")

    def test_price_provenance(self):
        q={"under":{"quote_at":"2026-09-20T12:00:00Z","price_american":-110},
           "over":{"quote_at":"2026-09-20T12:00:00Z","price_american":110}}
        row={"book":"draftkings","observations":q}
        self.assertEqual(market_law(row,F(5,2)),(F(11,21),0,F(10,21)))
        self.assertIsNone(market_law(row,F(2)))
        q["under"]["quote_at"]="2026-09-20T12:00:01Z"
        self.assertIsNone(market_law(row,F(5,2)))
        self.assertIsNone(accepted_price("draftkings",{-110,None}))
        self.assertIsNone(accepted_price("prizepicks",{-110}))
        with self.assertRaises(ValueError):
            instant("2026-09-20T12:00:00")

    def test_integer_mass_and_fallback(self):
        vals=[-2,0,0,1]
        laws,points=historical_laws(vals,[],F(0))
        self.assertEqual(laws[0],(F(3,10),F(2,5),F(3,10)))
        self.assertEqual(laws[0],laws[1])
        self.assertEqual(points,(-F(1,4),-F(1,4)))
        more=historical_laws(vals,vals,F(1,2))[0]
        self.assertTrue(all(a[2]>=b[2] for a,b in zip(laws,more,strict=True)))

    def test_latest_side_and_future_mutation(self):
        def q(side, at, line):
            return dict(book="draftkings",week=2,scheduled_kickoff="2026-09-20T18:00:00Z",event="g",athlete="a",
                        category="rec",side=side,variant="over-under",quote_at=at,line=line,price_american=-110,ids=[side+at+line])
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"obs.gz"
            def run(rows):
                with gzip.open(path,"wt") as f:
                    for r in rows:
                        f.write(json.dumps(r)+"\n")
                return {k:v for k,v in reference_board(path).items() if k[0]=="weekly-standard"}
            past=[q(s,"2026-09-20T16:29:00Z","3.5") for s in ("under","over")]
            baseline=run(past)
            self.assertEqual(len(baseline),1)
            self.assertEqual(run(past+[q("under","2026-09-20T16:31:00Z","1.5")]),baseline)
            self.assertEqual(run(past+[q("under","2026-09-20T16:29:00Z","1.5")]),{})
            self.assertEqual(run(past+[q("under","2026-09-20T16:30:00Z","5.5")]),{})

    def test_rank_fixed_side_exact_tie_and_capacity(self):
        def record(athlete,tid,ratio):
            return dict(athlete=athlete,case=tid,event="g",category="rec",line="3/2",
                        laws={LEAGUE:["1/3","0","2/3"],PLAYER:[str(1-ratio),"0",str(ratio)]})
        rows=[record("A","b",F(1,4)),record("A","a",F(1,4)),record("B","c",F(1,4)+F(1,10**30))]
        config=dict(mask="full",category="all",comparison="fixed-side",side="over",method=PLAYER)
        self.assertEqual(ordered(rows,config),(3,[["c","over"],["a","over"]]))
        self.assertEqual(ordered(list(reversed(rows)),config),(3,[["c","over"],["a","over"]]))
        self.assertEqual(ordered(rows,{**config,"comparison":"complete-policy"}),(0,[]))

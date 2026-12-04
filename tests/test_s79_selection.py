import unittest
from collections import Counter
from fractions import Fraction

from lab.s79_selection import earlier_prevalence, exact_fraction, point_choices, probability, unique_order
from lab.s79_selection_native import producer
from lab.s79_selection_scores import matched_category_order, outcome, random_rank


class HistoricalSelectionTests(unittest.TestCase):
    def test_exact_gap_and_probability(self):
        a=point_choices(10.3,9.7,.6)["decimal"]
        b=point_choices(2.1,1.5,.6)["decimal"]
        self.assertEqual(a.score,b.score)
        self.assertEqual(a.score,1)
        self.assertEqual(probability(Fraction(1,2)).side,"abstain")
        self.assertEqual(exact_fraction(7/11,11),Fraction(7,11))
        with self.assertRaises(ValueError):
            exact_fraction(.18,11)
        self.assertNotIn("proportional",point_choices(1,0,.6))
        self.assertFalse(point_choices(None,2,.5))

    def test_unique_athlete_and_category_negative_control(self):
        r=[dict(athlete=x,category=c,case_id=str(i)) for i,(x,c) in enumerate([
            ("A","rec"),("A","yd"),("B","rec"),("C","yd")])]
        self.assertEqual(unique_order([1,0,3,2],r),[1,3,2])
        self.assertEqual(matched_category_order([0,1,0],[1,2,0,3],r),[2,1,None])
        first=random_rank(10,1,r)
        r[1]["outcome"]="under"
        self.assertEqual(random_rank(10,1,r),first)

    def test_prevalence_stays_earlier_and_deduplicates_books(self):
        rows=[]
        for i in range(6):
            rows.append(dict(week=5 if i<4 else 6,game=str(min(i,2)) if i<4 else "g",gsis="p",
                             player="11",role="RB",category="rec",line=2.5,case_id=str(i)))
        labels={r["case_id"]:{"statistical_side":"under"} for r in rows}
        ans=earlier_prevalence(rows,labels)
        self.assertEqual(set(ans),{"4","5"})
        self.assertEqual(ans["4"].score,Fraction(4,5))
        for i in ("4","5"):
            labels[i]["statistical_side"]="over"
        self.assertEqual(ans,earlier_prevalence(rows[::-1],labels))
        labels["3"]["statistical_side"]="over"
        with self.assertRaises(ValueError):
            earlier_prevalence(rows,labels)

    def test_native_unrounded_candidate_versus_rounded_incumbent(self):
        base=dict(player_index=0,event="g",player="p",injury=None,games_played=3,snap_share=.6,
                  projected_ppr=10,position="WR",raw=8,min_line=1,line=8,scale=1,lean_margin=.1,
                  source_lean="over")
        a=dict(**base,prop_index=0,issued=9.003,case_id="a")
        b=dict(**base,prop_index=1,issued=9.001,case_id="b")
        # Both scores round to 1.00; the later raw 1.001 exceeds the incumbent's rounded 1.00.
        self.assertEqual(producer([a,b],"issued-full",Counter())["over"],["b"])
        with self.assertRaises(ValueError):
            producer([b,a],"issued-full",Counter())
        with self.assertRaises(ValueError):
            producer([a,a],"issued-full",Counter())
        self.assertEqual(producer([{**a,"injury":"Out"}],"issued-full",Counter())["over"],[])
        with self.assertRaises(ValueError):
            producer([{**a,"source_lean":"under"}],"issued-full",Counter())

    def test_zero_dnp_unknown_push(self):
        self.assertEqual(outcome("dnp","under"),"statistical_dnp")
        self.assertEqual(outcome("push","over"),"push")
        self.assertEqual(outcome("unknown","under"),"unknown")
        self.assertEqual(outcome("under","under"),"wins")
        self.assertEqual(outcome("over","under"),"losses")

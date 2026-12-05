from fractions import Fraction
import unittest

from lab.s80_qa import score
from lab.s80_qa_orders import alternative_order, native_order, point_side


class IndependentReferenceTest(unittest.TestCase):
    def item(self, case, athlete, baseline, raw):
        return {"case_id":case, "athlete":athlete, "line":10, "issued":baseline,
                "scale":1, "lean_margin":.1, "literal":raw}

    def test_fixed_under_retains_negative_side_margin(self):
        a = self.item("a","x",9,13)
        b = self.item("b","y",8,9)
        self.assertEqual(point_side(a,a["literal"]),"over")
        pool = [(a,"under"),(b,"under")]
        self.assertEqual(alternative_order(pool,"raw-provider","ranking-only",{}),[("b","under"),("a","under")])

    def test_near_equal_probabilities_are_distinct_before_native_ties(self):
        a = self.item("a","x",17,12)
        b = self.item("b","y",11,12)
        p = {"a":Fraction(2**60,2**61),"b":Fraction(2**60+1,2**61)}
        self.assertEqual(float(p["a"]),float(p["b"]))
        self.assertEqual(alternative_order([(a,"over"),(b,"over")],"contracted-residual","ranking-only",p),
                         [("b","over"),("a","over")])

    def test_incumbent_rounding_and_athlete_dedup(self):
        rows = [(self.item("a","X",11.0039,12),"over"),(self.item("b","X",11.001,12),"over")]
        self.assertEqual(native_order(rows,"issued"),[("b","over")])

    def test_requested_slot_grading_counts_and_unresolved_bound(self):
        members=[("a","under"),("b","over"),("c","over"),("d","under"),("e","over")]
        grades=dict(a="under", b="under", c="pushes", d="dnp", e="unknown")
        actual=score(members,grades,6)
        for name in ("wins","losses","pushes","dnp","unknown","unfilled"):
            self.assertEqual(actual[name],1)
        self.assertEqual(actual["fully_graded"],0)
        self.assertEqual(actual["all_hit"],0)
        self.assertEqual(score([],{},6)["unfilled"],6)
        with self.assertRaises(ValueError):
            score([("a","under"),("a","under")],grades,6)

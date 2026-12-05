import unittest
from dataclasses import replace
from fractions import Fraction as F

from lab.s79_residual import Donor
from lab.s80_mechanisms import (
    earlier_dispersion, list_ids, native_checks, pair_overlap, signed_components, signed_wins,
)


class SelectionMechanismTest(unittest.TestCase):
    def test_signed_units_preserve_negative_zero_and_missing(self):
        over = signed_components("over", 4.5, 4.1, 4.4, 4.68, 0)
        under = signed_components("under", 4.5, 4.1, 4.4, 4.68, 0)
        self.assertEqual(over["raw_margin"], F("-0.4"))
        self.assertEqual(over["actual_margin"], F("-4.5"))
        self.assertEqual(under["actual_margin"], F("4.5"))
        self.assertEqual(over["raw_error"], -under["raw_error"])
        self.assertEqual(over["full_abs_error"], under["full_abs_error"])
        self.assertEqual(sum(under[k] for k in ("raw_margin","half_increment","full_increment","actual_minus_full")),
                         under["actual_margin"])
        self.assertIsNone(signed_components("under", 4.5, 4.1, None, 4.68, 0))
        self.assertIsNone(signed_components("under", 4.5, 4.1, 4.4, 4.68, None))

    def test_joint_bounds_cancel_shared_unknowns_and_count_dnp_separately(self):
        grades = {cid:{"statistical_side":st} for cid,st in
                  (("a","unknown"),("b","unknown"),("c","under"),("d","dnp"),("e","over"),("f","unknown"))}
        a, b, c = ["a","b","c","d"], ["a","b","c","e"], ["a","e","f"]
        left = pair_overlap(a,b,grades,"over")
        right = pair_overlap(b,c,grades,"over")
        total = pair_overlap(a,c,grades,"over")
        self.assertEqual(left["delta"]+right["delta"], total["delta"])
        self.assertEqual(total["departing"]["statistical_dnp"], 1)
        self.assertEqual(total["shared"]["unknown"], 1)
        self.assertEqual((total["lower"],total["upper"]), (0,2))
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            signed_wins(["e","e"],grades,"over")

    def test_same_week_future_mutation_order_and_prior_coverage(self):
        base = Donor(2026, 1, "g0", "p0", "rec", "WR", "A", F(1), F(0), F(40), F(1,2))
        rows = [replace(base,game=f"g{i//5}",person=f"p{i}",actual=F(i%3)) for i in range(20)]
        value = earlier_dispersion(rows,2026,7,"rec")
        self.assertEqual(value[:2], (20,4))
        self.assertEqual(value[2],F(-1,20))
        for w in (7,8):
            future = replace(base,week=w,actual=F(99999),role="QB")
            self.assertEqual(value,earlier_dispersion([future,*reversed(rows)],2026,7,"rec"))
        self.assertEqual(earlier_dispersion(rows[:19],2026,7,"rec")[2:], (None,None))
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            earlier_dispersion([*rows,rows[0]],2026,7,"rec")

    def test_exact_offers_original_order_and_duplicates(self):
        records = {str(i):{"week":8,"website_side":"over","website_rank":i} for i in range(1,13)}
        cids = list(records)
        labels = {cid:{"statistical_side":"unknown"} for cid in records}
        native = [{"week":8,"side":"over","members":cids,"method":"issued-full"}]
        meta = {"weeks":[{"week":8,"original_order":{"over":cids}}]}
        native_checks(records,labels,native,meta)
        bad = [dict(native[0],members=[*cids[:3],*reversed(cids[3:])])]
        with self.assertRaisesRegex(ValueError,"order"):
            native_checks(records,labels,bad,meta)
        with self.assertRaisesRegex(ValueError,"Repeated athlete"):
            list_ids({"members":[["a","over"],["b","over"]]},"over",{"a":{"player":"X"},"b":{"player":"X"}})
        with self.assertRaisesRegex(ValueError,"contrary"):
            list_ids({"members":[["a","under"]]},"over",{"a":{"player":"X"}})

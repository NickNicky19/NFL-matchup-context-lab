import unittest
from fractions import Fraction

from lab.s80_policy import Value, half_line, native_sorted, native_side, own, pre_direction, ranking
from lab.s80_policy_scores import assess, block_values, interval, mark, paired_bounds


def term(i, *, athlete=None, issued=10.5, line=8.5, scale=2):
    return dict(case_id=i, athlete=athlete or i, issued=issued, raw=issued, line=line,
                scale=scale, lean_margin=.25, position="WR", injury=None, games_played=4,
                snap_share=.8, projected_ppr=20, min_line=0)


class BalancedRanking(unittest.TestCase):
    def test_fixed_under_retains_negative_point_margin_and_does_not_use_absolute_value(self):
        a,b,c=(term(i,issued=4) for i in ("a","b","c"))
        values={i:Value(point=Fraction(x)) for i,x in (("a",2),("b",10),("c",20))}
        pool=[(c,"under"),(b,"under"),(a,"under")]
        self.assertEqual([r["case_id"] for r,side in ranking("raw-provider",pool,values,"ranking-only")],["a","b","c"])
        self.assertEqual(own("raw-provider",values["c"],c),"over")

    def test_probability_tie_and_direction_below_one_half(self):
        a,b=(term(i) for i in ("a","b"))
        laws={"a":Value(probability=Fraction(3,5)), "b":Value(probability=Fraction(1,2))}
        self.assertIsNone(own("contracted-residual",laws["b"],b))
        self.assertEqual([r["case_id"] for r,s in ranking("contracted-residual",[(a,"under"),(b,"under")],laws,"ranking-only")],["b","a"])

    def test_native_compares_new_unrounded_against_stored_rounded_and_deduplicates_athlete(self):
        first=term("a",athlete="shared",issued=9.231,scale=1)
        second=term("b",athlete="shared",issued=9.2305,scale=1)
        other=term("c",issued=9.2301,scale=1)
        result=native_sorted([(first,"over"),(other,"over"),(second,"over")],lambda x:x["issued"])
        self.assertEqual([r["case_id"] for r,s in result],["b","c"])

    def test_exact_rational_unequal_even_if_float_indistinguishable(self):
        a,b=term("a",issued=14),term("b",issued=10)
        p=Fraction(3,5)
        laws={"a":Value(probability=p),"b":Value(probability=p+Fraction(1,10**25))}
        self.assertEqual(float(laws["b"].probability),float(p))
        self.assertEqual([r["case_id"] for r,s in ranking("local-residual",[(a,"over"),(b,"over")],laws,"ranking-only")],["b","a"])

    def test_native_gates_and_boundary(self):
        r=term("a")
        self.assertTrue(pre_direction(r))
        self.assertFalse(pre_direction(dict(r,snap_share=.49)))
        self.assertFalse(pre_direction(dict(r,injury="Out")))
        self.assertTrue(half_line(-1.5))
        self.assertFalse(half_line(1.25))
        self.assertIsNone(native_side(r["line"]+r["lean_margin"],r))

    def test_probability_contraction_leaves_order_and_direction_unchanged(self):
        rows=[(term(str(i)), "under") for i in range(4)]
        raw={r["case_id"]:Value(probability=p) for (r,_),p in zip(rows,[Fraction(1,13),Fraction(1,2),Fraction(5,6),Fraction(1,13)])}
        contracted={i:Value(probability=Fraction(1,4)+v.probability/2) for i,v in raw.items()}
        self.assertEqual(ranking("local-residual",rows,raw,"ranking-only"),ranking("contracted-residual",rows,contracted,"ranking-only"))
        for r,_ in rows:
            self.assertEqual(own("local-residual",raw[r["case_id"]],r),own("contracted-residual",contracted[r["case_id"]],r))

    def test_no_target_outcome_enters_selection(self):
        rows=[(term("a",issued=20),"over"),(term("b",issued=10),"over")]
        vals={r["case_id"]:Value(probability=Fraction(4,5)) for r,_ in rows}
        original=ranking("contracted-residual",rows,vals,"complete-policy")
        for r,_ in rows:
            r["target_week_outcome"]=1000 if r["case_id"]=="b" else 0
        self.assertEqual(original,ranking("contracted-residual",rows,vals,"complete-policy"))


class BalancedStatisticalGrades(unittest.TestCase):
    def test_missing_bounds_cancel_common_ids_and_respect_opposite_selections(self):
        g={"a":{"statistical_side":"unknown"},"b":{"statistical_side":"unknown"}}
        self.assertEqual(paired_bounds([("a","over"),("b","over")],[("a","over")],g),(0,1))
        self.assertEqual(paired_bounds([("a","under")],[("a","over")],g),(-1,1))

    def test_requested_dnp_and_unknown_states(self):
        row=dict(week=12,source_eligible=4,joint_supported=3,own_abstained=1,side_pool=2,
                 disagreement=0,preference_abstained=0)
        grades={k:{"statistical_side":k} for k in ("over","dnp","unknown","push")}
        ids={k:{"athlete":str(i),"game":"same"} for i,k in enumerate(grades)}
        res=assess([row],[[(k,"over") for k in grades]],6,grades,ids)
        self.assertEqual([res[k] for k in ("wins","losses","unfilled","dnp","push","unknown","games")],[1,0,2,1,1,1,1])
        self.assertEqual(res["accuracy"],1)
        self.assertAlmostEqual(res["qualified_per_requested"],.5)
        self.assertAlmostEqual(res["upper"],2/6)
        with self.assertRaises(ValueError):
            assess([row],[[("over","over"),("over","over")]],6,grades,ids)
        with self.assertRaises(ValueError):
            mark("postponed","under")

    def test_common_games_and_zero_contribution_weeks_stay_coupled(self):
        ids={k:{"game":"g"} for k in ("a","b")}
        grades={k:{"statistical_side":"over"} for k in ids}
        weeks,games=block_values([[("a","over")],[]],[[("b","over")],[]],grades,ids)
        self.assertEqual(weeks,[0,0])
        self.assertEqual(games,[0])
        self.assertEqual(interval(games,12),[None,None])
        self.assertEqual(interval(weeks,12,True)["4"],[0,0])

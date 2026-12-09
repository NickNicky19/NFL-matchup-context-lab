import unittest
from fractions import Fraction

from lab import s79_forward
from lab import s85_fit_shadow as fit
from lab import s85_webprops as web


class WebsiteCloseout(unittest.TestCase):
    def test_inverse_calibration_uses_exact_unrounded_local_law(self):
        q=Fraction(5,11)
        c=Fraction(1,4)+q/2
        local,p=fit.calibrate([c.numerator,c.denominator],{"intercept":0,"slope":1})
        self.assertEqual(local,[5,11])
        self.assertAlmostEqual(p,float(q))
        with self.assertRaises(ValueError):
            fit.calibrate([1,4],{"intercept":0,"slope":1})

    def test_full_precision_signed_ridge_and_missing_fallback(self):
        s={"coefficients":[-.1,.2],"rms":[2,1]}
        self.assertAlmostEqual(fit.ridge_point(40,44,39,s),39.6)
        self.assertEqual(fit.ridge_point(40,44,None,s),40)
        self.assertIsNone(fit.ridge_point(None,44,None,s))

    def test_earlier_only_donor_same_franchise(self):
        c=dict(game="g",gsis="p",team="LA",opponent="JAX",role="WR",season=2026,week=13,
               category="rec",line=2.5,decisions={"raw":{"point":3}},windows={"all":{"expected_snaps":20}})
        h=dict(event="g",gsis="p",team="LAR",opponent="JAC",role="WR",stats={"rec":4})
        self.assertEqual(len(s79_forward.recent_donors([c],[h])),1)
        self.assertFalse(s79_forward.recent_donors([dict(c,opponent="ARI")],[h]))
        with self.assertRaises(ValueError):
            s79_forward.recent_donors([c],[h,dict(h,team="LA")])

    def test_future_feature_mutation_and_duplicate_offer_stop(self):
        src={"season":2026,"observed":"2026-12-10T00:01:00Z","assets":{}}
        with self.assertRaisesRegex(ValueError,"later than origin"):
            fit.features(src,None,2026,14,"2026-12-10T00:00:00Z")
        row={k:None for k in fit.parent.CASE_FIELDS}
        row.update(offer_id="one",option_commitment="two",season=2026,week=14,book="sleeper",period="FULL",line=4.5,player="p")
        fit.pair_terms([row],[row],2026,14)
        with self.assertRaises(ValueError):
            fit.pair_terms([row,row],[row,row],2026,14)
        with self.assertRaises(ValueError):
            fit.pair_terms([row],[dict(row,line=3.5)],2026,14)
        with self.assertRaises(ValueError):
            fit.pair_terms([row],[dict(row,player="other")],2026,14)

    def test_dnp_coverage_and_equal_statistics(self):
        for state,actual,expected in (("known",0,"win"),("known",2.5,"push"),("statistical DNP",None,"statistical DNP"),
                                     ("zero offensive snaps",None,"zero offensive snaps")):
            self.assertEqual(web.grade(state,actual,2.5,"under"),expected)
        q=dict(player_id="p",game_id="g",key="rec",actual=None,grade="did not play")
        s=web.summary([q],6)
        self.assertEqual((s["decided"],s["statistical_dnp"],s["unfilled"],s["wins_per_requested"]),(0,1,5,0))
        self.assertFalse(s["all_hit"])


if __name__=="__main__":
    unittest.main()

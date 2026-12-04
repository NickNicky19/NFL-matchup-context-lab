"""Adversarial checks for scorer edge cases and the actual earlier-only feature code."""
import unittest
from fractions import Fraction as F

from lab.s79_confidence import earlier_controls
from lab.s79_qa import actual_side, binary_loss, grade_order, keyed, offer_identity, ordered
from lab.s79_qa_science import earlier_prevalence
from lab.s79_residual import Donor, ResidualBank


class ScientificAdversaries(unittest.TestCase):
    def test_nearly_tied_rational_keys(self):
        q = F(1,2)
        q2 = q + F(1,10**20)
        self.assertEqual(float(q), float(q2))
        items = [(q,"a","one"),(q2,"z","one"),(q,"b","two"),(q,"c","three")]
        self.assertEqual(ordered(items),["z","b","c"])
        self.assertEqual(ordered(reversed(items)),["z","b","c"])

    def test_offer_bound_fields(self):
        o=dict(edition="preslate",source_revision="rev",week=7,event="game",player="one",
               category="rec",book="A",line=4.5,period="player_game")
        fingerprint=offer_identity(o)
        for key,replacement in (("event","other"),("player","other"),("line",5.5),("category","pass_cmp"),
                                ("book","B"),("period","half"),("edition","late"),("week",8)):
            self.assertNotEqual(fingerprint,offer_identity({**o,key:replacement}))
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            keyed([o,dict(o)],offer_identity)

    def test_statistical_zero_missing_and_grade_denominators(self):
        states={"zero":actual_side({"line":0.5},{"state":"qualified offensive appearance","actual":0}),
                "absent":actual_side({"line":0.5},{"state":"statistical DNP","actual":None}),
                "unknown":actual_side({"line":0.5},{"state":"unresolved","actual":None})}
        self.assertEqual(states,{"zero":"under","absent":"dnp","unknown":"unknown"})
        tally=grade_order(list(states),"under",states,6)
        self.assertEqual((tally["wins"],tally["dnp"],tally["unknown"],tally["unfilled"]),(1,1,1,3))
        self.assertEqual(binary_loss(F(1),0),(1.0,None))
        self.assertAlmostEqual(binary_loss(F(1,2),1)[0],0.25)
        with self.assertRaises(ValueError):
            actual_side({"line":0.5},{"state":"statistical DNP","actual":0})

    def test_confidence_same_week_and_future_mutation_on_producer_and_oracle(self):
        def row(i,w):
            return dict(week=w,gsis="A",game=f"G{w}",category="rec",line=1.5,
                        literal_provider=2,offer_id=i,case_id=i)
        offers=[row("earlier",5),row("same",6),row("later",7)]
        labels={r["case_id"]:dict(state="qualified offensive appearance",offensive_appearance=True,actual=2)
                for r in offers}
        for fn in (lambda os,gs:earlier_controls(os,gs,6)[0],lambda os,gs:earlier_prevalence(os,gs,6)):
            before=fn(offers,labels)
            after={i:dict(v,actual=99 if i=="later" else 0) if i!="earlier" else v for i,v in labels.items()}
            self.assertEqual(before,{"rec":F(3,5)})
            self.assertEqual(before,fn(list(reversed(offers)),after))

    def test_residual_bank_excludes_late_and_mixed_identity(self):
        def donor(i,week):
            return Donor(2026,week,f"G{i%4}",f"A{i}","rec","WR","A",F(4),F(i%7),F(30),F(1,2))
        donors=[donor(i,5) for i in range(20)]
        bound=dict(season=2026,week=6,person="A1",role="WR",raw=F(4),line=F(9,2),snaps=F(30))
        expected=ResidualBank(donors).forecast(**bound)
        self.assertEqual(expected,ResidualBank(reversed(donors)).forecast(**bound))
        for week in (6,7):
            with self.assertRaisesRegex(ValueError,"same/future"):
                ResidualBank([*donors,donor(20,week)]).forecast(**bound)
        with self.assertRaisesRegex(ValueError,"duplicate"):
            ResidualBank([*donors,donors[-1]])

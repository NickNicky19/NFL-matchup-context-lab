"""Verify exact statistical class, eligibility, duplicate handling and first-six denominators."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import s82_editorial_grade as editorial

EVENT="2026_13_DET_ATL"
KICK="2026-12-06T18:00:00Z"
FINAL="2026-12-06T23:10:00Z"


def case(key="a",cat="pass_yd",status="supported"):
    return dict(case=key,category=cat,status=status,event=EVENT,athlete="athlete-"+key,position="QB",
                team="DET",opponent="ATL",kickoff=KICK,statistical_period="full-game",positive_offense_required=True,
                line="10.5",points={"method":"12"},laws={"method":["3/4","0","1/4"]})


def order(members,side="under"):
    return dict(method="method",statistical_side=side,requested=6,members=members,unfilled=6-len(members),
                selectable_venue_slots=0)


class EditorialGrades(unittest.TestCase):
    def test_matched_normalized_half_and_integer(self):
        term=case()
        side,s=editorial.score(term,10)
        self.assertEqual(side,"under")
        self.assertEqual(s["neutral-reference"]["binary_brier"],0.25)
        self.assertAlmostEqual(s["method"]["binary_brier"],0.0625)
        self.assertEqual(s["method"]["absolute_error"],2)
        term.update(line="10",laws={"method":["1/4","1/8","5/8"]})
        side,s=editorial.score(term,10)
        self.assertEqual(side,"tie")
        self.assertAlmostEqual(s["method"]["multiclass_sum_brier"],1.21875)
        self.assertNotIn("neutral-reference",s)
        with self.assertRaisesRegex(ValueError,"Invalid Less/Equal/More mass"):
            editorial.score(dict(term,laws={"method":["1","1","1"]}),10)

    def test_unfilled_and_unknown_keep_six_requested(self):
        terms=[case("a"),case("b"),case("c","anytime_td","unsupported")]
        pkt=dict(predictions=terms,statistical_orders=[order(["b","a"])])
        src=dict(revision="a",assets={})
        grade=editorial.assemble(pkt,"public","private",src,FINAL,[("known",9),("awaiting final",None),("unsupported",None)],[],[])
        row,=grade["statistical_lists"]
        self.assertEqual((row["unfilled"],row["confirmed_per_requested"],row["decided_accuracy"]),(4,1/6,1))
        self.assertEqual(row["states"],{"win":1,"awaiting final":1})
        self.assertFalse(row["all_hit"])
        new=editorial.assemble(pkt,"public","private",dict(src,revision="b"),FINAL,
                              [("unresolved credit",None),("known",11),("unsupported",None)],[],[],grade)
        self.assertEqual(new["private_rows"][0],grade["private_rows"][0])
        self.assertEqual(new["statistical_lists"][0]["states"],{"loss":1,"win":1})
        self.assertEqual(len(new["retained_prior_known"]),1)
        with self.assertRaisesRegex(ValueError,"duplicate editorial list"):
            editorial.diagnostics(terms,new["private_rows"],[order(["a","a"])])

    def test_only_authenticated_completed_events_allow_credits(self):
        a,b,c=case("a"),case("b","rec"),case("c","anytime_td","unsupported")
        fn=lambda d:editorial.graded_units([a,b,c],d,FINAL,Path("unused"),Path("unused"))
        self.assertEqual(fn({"events":[]})[0],[("awaiting final",None),("awaiting final",None),("unsupported",None)])
        sched=dict(game_type="REG",season="2026",week="13",espn="1",game_id=EVENT,home_team="ATL",
                   away_team="DET",gameday="2026-12-06",gametime="13:00")
        totals=[dict(event=EVENT,week=13,team=t,opponent=o,qualified={"pass_yd":True,"rec":True},
                     periods=dict.fromkeys(["FULL","Q1","Q2","Q3","Q4"])) for t,o in [("DET","ATL"),("ATL","DET")]]
        player=dict(event=EVENT,week=13,team="DET",opponent="ATL",gsis_id=a["athlete"],position="QB",
                    appearance="Positive offensive participation",periods={"FULL":{"pass_yd":0}})
        data=dict(events={EVENT:sched},period_team_games=totals,period_player_games=[player],
                  sequence_personnel=[(EVENT,"DET",b["athlete"],"QB","observed_zero_offense")])
        src=editorial.rs_source.src
        @contextmanager
        def rows(path,spec):
            yield [sched]
        with patch.object(editorial.shared,"official_snapshot",return_value=({src.SCHEDULE:({},None)},data)), \
                patch.object(editorial.rs_source,"records",side_effect=rows):
            units,finals,_=fn({"events":[EVENT]})
            self.assertEqual(units,[("known",0),("verified zero offensive snaps",None),("unsupported",None)])
            self.assertEqual(finals,[EVENT])
            totals[0]["qualified"]["pass_yd"]=False
            self.assertEqual(fn({"events":[EVENT]})[0][0],("unresolved credit",None))
            sched["gametime"]="16:05"
            self.assertEqual(fn({"events":[EVENT]})[0][:2],[("unresolved final identity",None)]*2)
        with self.assertRaisesRegex(ValueError,"before kickoff"):
            editorial.graded_units([a],{"events":[EVENT]},KICK,Path("."),Path("."))

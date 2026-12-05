"""Challenge the registered one-game shadow's conditional credit and persistence rules."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import s82_shadow_grade as shadow

GAME = "2026_13_GB_NO"
KICK = "2026-12-06T18:00:00+00:00"
FINAL = "2026-12-06T23:00:00+00:00"
SCHEDULE = dict(game_id=GAME, game_type="REG", season="2026", week="13", espn="1",
                away_team="GB", home_team="NO", gameday="2026-12-06", gametime="13:00")
GAME_KEY = dict(event=GAME, team="NO", opponent="GB", home=True, week=13, kickoff=KICK)
CASES = [dict(game=GAME_KEY, player="player", category=category, threshold="2.5", forecasts={})
         for category in ("rec_yd", "rush_yd", "receiver_longest")]


def bench(*, person=True, catch=1, maximum=-3, team="NO"):
    profile = dict(event=GAME,team=team,opponent="GB",week=13,gsis_id="player",position="RB",
                   appearance="Positive offensive participation",longest_reception=maximum,
                   longest_reception_plays=[10] if catch else [],
                   periods={"FULL":{"rush_yd":-2,"rec_yd":-3 if catch else 0,"rec":catch}})
    return dict(events={GAME:SCHEDULE}, period_player_games=[profile] if person else [],
                period_team_games=[dict(event=GAME,week=13,team=t,opponent=o,
                    qualified={"rec":True,"rush_yd":True,"rec_yd":True},
                    periods=dict.fromkeys(("Q1","Q2","Q3","Q4","FULL")))
                    for t,o in (("NO","GB"),("GB","NO"))])


class ShadowGrades(unittest.TestCase):
    def test_official_inactive_requires_athlete_game_role_native_bytes_and_clock(self):
        html = (b'<a href="/games/packers-at-saints-2026-reg-13">GB at NO</a>'
                b'<h3>Saints</h3><ul><li>RB Subject Player</li></ul>')
        roster = [dict(season="2026", week="13", team="NO", gsis_id="player",
                       full_name="Subject Player", position="RB")]
        url = "https://www.nfl.com/news/nfl-week-13-inactives-players-ruled-out-sunday-2026-season"
        trace = dict(url=url, final_url=url, status=200, week=13, sha256=sha256(html).hexdigest(),
                     bytes=len(html), collected_at=FINAL)
        with TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "w13.html").write_bytes(html)
            (path / "w13-receipt.json").write_text(json.dumps(trace))
            self.assertEqual(shadow.inactive_evidence(path,roster,CASES[0],FINAL),trace["sha256"])
            self.assertIsNone(shadow.inactive_evidence(path,roster+[dict(roster[0],gsis_id="other")],CASES[0],FINAL))
            with self.assertRaisesRegex(ValueError,"Unqualified official inactive source"):
                shadow.inactive_evidence(path,roster,CASES[0],KICK)
            (path / "w13.html").write_bytes(html+b" ")
            with self.assertRaisesRegex(ValueError,"Unqualified official inactive source"):
                shadow.inactive_evidence(path,roster,CASES[0],FINAL)

    def extract(self, data, *, at=FINAL, inactive=None, official_schedule=None):
        src=shadow.rs_source.src
        @contextmanager
        def rows(path, spec):
            yield [official_schedule or SCHEDULE] if path=="schedule" else []
        with TemporaryDirectory() as temp, patch.object(shadow.rs_source, "load_assets",
            return_value={src.SCHEDULE:({}, "schedule"),src.ROLE:({}, "roster")}), \
                patch.object(shadow.rs_source, "records",side_effect=rows), \
                patch.object(shadow.rs_source, "prepare",return_value=data), \
                patch.object(shadow, "correct_roles",side_effect=lambda d,season:d), \
                patch.object(shadow,"inactive_evidence",return_value=inactive):
            return shadow.labels(CASES,{"events":[GAME],"assets":{}},at,Path(temp),Path(temp))

    def test_official_terminal_signed_credits(self):
        units,finals,_=self.extract(bench())
        self.assertEqual(units,[("known",-3),("known",-2),("known",-3)])
        self.assertEqual(finals,[GAME])

    def test_early_claim_of_terminal_status_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"before kickoff"):
            self.extract(bench(),at=KICK)

    def test_incomplete_team_credit_is_unknown(self):
        data=bench()
        data["period_team_games"][0]["qualified"]["rec_yd"]=False
        data["period_team_games"][0]["qualified"]["rec"]=False
        labels,_,_=self.extract(data)
        self.assertEqual(labels,[("unresolved credit",None),("known",-2),("unresolved credit",None)])
        data["period_team_games"][0]["qualified"]["rec"]=True
        self.assertEqual(self.extract(data)[0][2],("unresolved credit",None))

    def test_nonappearance_requires_independent_evidence(self):
        self.assertEqual(self.extract(bench(person=False))[0],[("unknown participation or role",None)]*3)
        self.assertEqual(self.extract(bench(person=False),inactive="a"*64)[0],[("statistical DNP",None)]*3)
        with self.assertRaisesRegex(ValueError,"inactive conflicts"):
            self.extract(bench(),inactive="a"*64)

    def test_wrong_kickoff_and_changed_team_are_excluded(self):
        bad=dict(SCHEDULE,gametime="16:25")
        self.assertEqual(self.extract(bench(),official_schedule=bad)[0],[("unresolved final identity",None)]*3)
        with self.assertRaisesRegex(ValueError,"home/away mismatch"):
            self.extract(bench(),official_schedule=dict(SCHEDULE,home_team="GB",away_team="NO"))

    def test_zero_receiving_and_absent_maximum_are_separate(self):
        units,_,_=self.extract(bench(catch=0,maximum=None))
        self.assertEqual(units[0],("known",0))
        self.assertEqual(units[2],("no catch",None))
        with self.assertRaisesRegex(ValueError,"Empty receiving outcome"):
            self.extract(bench(catch=0,maximum=0))

    def test_scoring_class_order_and_infinite_log_loss(self):
        x={"category":"receiver_longest","threshold":"2.5",
           "forecasts":{"method":{"positive_offensive_appearance":[0,0.2,0.8,0],
                                  "given_catch":[0.2,0.8,0],"given_catch_decisive_over":0.2}}}
        s=shadow.scores(x,"no catch",None)["method"]
        self.assertEqual(s["four_class_log_loss"],"Infinity")
        self.assertNotIn("catch_three_class_brier",s)
        self.assertAlmostEqual(shadow.scores(x,"known",3)["method"]["decisive_binary_brier"],0.64)
        y={"category":"rush_yd","threshold":"2.5","forecasts":{"m":{"point":"2","less_equal_more":["3/4","0","1/4"]}}}
        self.assertEqual(shadow.scores(y,"known",-3)["m"]["signed_error"],5)
        self.assertEqual(shadow.scores(y,"known",-3)["m"]["binary_brier"],0.0625)
        self.assertEqual(shadow.scores(y,"statistical DNP",None),{})

    def test_incomplete_later_revision_keeps_prior_known_and_preserves_its_source(self):
        pkt={"cases":CASES};pub={"private_issue_sha256":"p"};src={"revision":"a","assets":{}}
        old=shadow.assemble(pkt,pub,src,FINAL,[("known",-3),("known",0),("no catch",None)],[GAME],None)
        new=shadow.assemble(pkt,pub,dict(src,revision="b"),FINAL,[("unresolved credit",None),("known",1),("no catch",None)],[GAME],None,old)
        self.assertEqual(new["private_cases"][0],old["private_cases"][0])
        self.assertEqual(new["private_cases"][1]["actual"],1)
        self.assertEqual(new["known"],3)
        self.assertEqual(new["retained_prior_known"],[old["private_cases"][0]["case_commitment"]])
        changed={"cases":list(reversed(deepcopy(CASES)))}
        with self.assertRaisesRegex(ValueError,"order changed"):
            shadow.assemble(changed,pub,src,FINAL,[("known",0)]*3,[GAME],None,old)

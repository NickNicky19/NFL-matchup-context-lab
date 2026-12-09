"""Check original game edition, side grammar, market reference and completeness."""
from copy import deepcopy
from unittest import TestCase

from lab import s85_games as audit


def packet():
    g = {"id": "one", "home": "H", "away": "A", "kickoff": "2026-12-06T18:00Z",
         "ours": {"home_win": .55, "home_pts": 24, "away_pts": 21,
                  "lean_spread": "H", "lean_total": "under"},
         "odds": {"spread": -3, "total": 45, "ml_home": -125, "ml_away": 115}}
    c = {"current": deepcopy(g), "original": deepcopy(g), "week": 13,
         "candidate": "c", "witness": {"observed_at": "2026-12-06T17:50Z"},
         "server_push": {"after": "c", "timestamp": "2026-12-06T17:48Z"},
         "saved_at": "2026-12-06T17:45Z", "quote_co_observed": True,
         "source_refresh_proven": True, "score_corroborated": True,
         "final": dict(g, completed=True, state="post", home_score=24, away_score=21)}
    return {"website_revision":audit.WEBSITE, "games":[c]}


class GameAuditTests(TestCase):
    def test_postgame_line_changes_cannot_change_original_grade(self):
        d=packet()
        d["games"][0]["current"]["odds"].update(spread=-3.5, total=46)
        rows={c["scope"]:c for c in audit.grade_cases(d)}
        self.assertEqual((rows["retained_archive"]["spread"], rows["retained_archive"]["total"]), ("loss","win"))
        self.assertEqual((rows["witnessed_pregame"]["spread"], rows["witnessed_pregame"]["total"]), ("push","push"))

    def test_duplicate_or_changed_identity_rejected(self):
        d=packet()
        d["games"].append(deepcopy(d["games"][0]))
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            audit.grade_cases(d)
        d=packet()
        d["games"][0]["original"]["away"]="wrong"
        with self.assertRaisesRegex(ValueError,"event binding"):
            audit.grade_cases(d)

    def test_external_clock_and_bound_revision_required(self):
        for field,key,value in (("witness","observed_at","2026-12-06T18:00Z"),
                                ("server_push","after","other"),
                                ("server_push","timestamp","2026-12-07T17:00Z")):
            d=packet()
            d["games"][0][field][key]=value
            with self.assertRaises(ValueError):
                audit.grade_cases(d)

    def test_ties_abstentions_and_no_vig(self):
        self.assertEqual(audit.winner(.5,10), "abstain")
        self.assertEqual(audit.winner(.5,0), "abstain")
        self.assertEqual(audit.winner(.6,0), "tie")
        self.assertEqual(audit.implied(-200),2/3)
        self.assertEqual(audit.implied(200),1/3)
        with self.assertRaises(ValueError):
            audit.implied(0)
        d=packet()
        d["games"][0]["final"]["away_score"]=24
        row=audit.table(audit.grade_cases(d),13,"witnessed_pregame","winner")
        self.assertEqual((row["tie"],row["decided"],row["website_probabilities"]["count"]),(1,0,0))

    def test_missing_final_flag_skips_scores(self):
        d=packet()
        del d["games"][0]["final"]["completed"]
        r=audit.table(audit.grade_cases(d),13,"witnessed_pregame","winner")
        self.assertEqual((r["excluded_final"],r["wins"],r["losses"],r["filled"]),(1,0,0,0))

    def test_pregame_five_plus_dnp_cannot_be_perfect(self):
        d={"preslate_case_evidence":[{"revision":"x","observed":"2026-11-25T23:15Z",
           "first_kickoff":"2026-11-26T01:00Z", "side":"under",
           "legs":[{"player":str(i),"line":1.5,"state":"played" if i<5 else "statistical DNP",
                    "actual":0 if i<5 else None} for i in range(6)]}]}
        six,twelve=audit.preslate_grades(d)
        self.assertEqual((six["wins"],six["dnp"],six["all_hit"],twelve["unfilled"]),(5,1,False,6))

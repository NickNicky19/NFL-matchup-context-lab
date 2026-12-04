from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab import s77_forward as old, s77_grade as old_grade, s78_forward as f
from lab import s78_forward_grade as gr, s78_forward_weekly as weekly
from lab.selection_policy import digest


AT = "2026-12-10T10:00:00Z"
KICK = "2026-12-13T18:00:00Z"
GAME = "2026_14_MIA_NE"
SOURCE = {"observed_at": "2026-12-10T09:00:00Z"}
RECEIPT = {
    "sha256": "d" * 64,
    "observed": "2026-12-10T09:30:01Z",
    "started": "2026-12-10T09:30:00Z",
    "date": "Thu, 10 Dec 2026 09:30:01 GMT",
    "status": 200,
    "url": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week=14&dates=2026",
}
GAMES = {
    "1": {
        "state": "pre",
        "home": "NE",
        "away": "MIA",
        "season": 2026,
        "week": 14,
        "season_type": 2,
        "kickoff": KICK,
    }
}


def source_case(person="p", cat="rec"):
    r = dict(
        season=2026,
        week=14,
        game=GAME,
        event="1",
        kickoff=KICK,
        gsis=person,
        player="s" + person,
        role="WR",
        team="MIA",
        opponent="NE",
        book="sleeper",
        period="FULL",
        line=1.5,
        category=cat,
        source_observed="2026-12-10T09:00:00Z",
        source_updated_ms=1790000000000,
        options={"over": {"id": person + "o"}, "under": {"id": person + "u"}},
    )
    ids = {
        "2026_02_MIA_NE": ["A", "B"],
        "2026_05_NE_KC": ["C"],
        "2026_09_NYG_NE": ["D", "E", "F"],
    }
    r["offer_id"] = digest([2026, 14, GAME, person, cat, "FULL", "sleeper", 1.5])
    r["windows"] = {
        "all": dict(
            player_games=list(ids),
            peer_ids=ids,
            player={"known": 3, "over": 2},
            defense={"known": 6},
            defense_games=3,
        )
    }
    # Peer frequencies 1/2, 1, 0: exactly one half after shrinkage.
    r["decisions"] = {
        "player-all": {"over_score": 4 / 7},
        "defense-all": {"over_score": 0.5},
        "raw": {"point": 1.5, "rank_score": 0.0, "side": None},
    }
    return r


def build(rows=None):
    return f.freeze(rows or [source_case()], SOURCE, GAMES, RECEIPT, AT, 2026, 14)


class Prospective(unittest.TestCase):
    def test_exact_components_and_competing_laws(self):
        r = source_case()
        self.assertEqual(f.component(r), (Fraction(4, 7), Fraction(1, 2)))
        c = f.make_case(r)
        self.assertEqual(c["methods"]["p75d25"]["over"], [31, 56])
        self.assertEqual(c["methods"]["p50d50"]["over"], [15, 28])
        self.assertIsNone(c["methods"]["neutral"]["side"])
        self.assertIsNone(c["methods"]["raw"]["side"])
        r["decisions"]["defense-all"]["over_score"] = 0.50000003
        with self.assertRaisesRegex(ValueError, "denominator"):
            f.component(r)

    def test_strictly_earlier_and_independent_minimums(self):
        r = source_case()
        r["windows"]["all"]["player_games"][0] = "2026_14_MIA_NE"
        with self.assertRaisesRegex(ValueError, "precede"):
            f.component(r)
        r = source_case()
        r["windows"]["all"]["player"] = {"over": 1, "known": 2}
        r["decisions"]["player-all"] = None
        methods = f.make_case(r)["methods"]
        self.assertIsNone(methods["p75d25"]["over"])
        self.assertIsNone(methods["player"]["over"])
        self.assertEqual(methods["neutral"]["over"], [1, 2])

    def test_new_week_filter_and_permutation(self):
        def prior_row(w, v):
            return dict(
                season=2026,
                week=w,
                position="WR",
                event=f"2026_{w:02}_MIA_NE",
                team="MIA",
                opponent="NE",
                gsis_id="p",
                appearance="Positive offensive participation",
                offense_snaps=25,
                periods={"FULL": {"rec": v}},
            )

        records = [prior_row(w, w) for w in (8, 9, 12, 13, 14, 15)]

        def evidence(values):
            person, defense = old.history_records(
                values, {"sides": []}, season=2026, week=14
            )
            return old.facts_at(source_case(), "all", person, defense, week=14)

        expected = evidence(records)
        self.assertEqual(expected[0]["player"]["known"], 4)
        records[-1]["periods"]["FULL"]["rec"] = 100000
        records[-2]["periods"]["FULL"]["rec"] = 0
        self.assertEqual(evidence(list(reversed(records))), expected)
        rows = [source_case("b"), source_case("a"), source_case("a", "rec_yd")]
        packet, pub = build(rows)
        self.assertEqual(pub["case_count"], 3)
        self.assertEqual(len(pub["lists"]), 72)
        self.assertEqual(build(list(reversed(rows))), (packet, pub))
        for selection in packet["lists"]:
            self.assertLessEqual(len(selection["ordered"]), 2)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build(rows + [rows[0]])

    def test_kickoff_provider_mismatch_or_source_revision_fail_closed(self):
        r = source_case()
        for patch in (
            {"kickoff": "2026-12-13T18:04Z"},
            {"team": "BUF"},
            {"week": 13},
            {"source_observed": "2026-12-14T06:00Z"},
        ):
            with self.assertRaises(ValueError):
                build([r | patch])
        with self.assertRaisesRegex(ValueError, "pregame event"):
            f.freeze([r], SOURCE, GAMES, RECEIPT, KICK, 2026, 14)
        with self.assertRaisesRegex(ValueError, "post-origin"):
            f.freeze([r], {"observed_at": KICK}, GAMES, RECEIPT, AT, 2026, 14)
        with self.assertRaisesRegex(ValueError, "Schedule observation"):
            f.freeze([r], SOURCE, GAMES, RECEIPT | {"status": 0}, AT, 2026, 14)
        with self.assertRaisesRegex(ValueError, "Provider direction"):
            build(
                [
                    r
                    | {
                        "decisions": r["decisions"]
                        | {"raw": {"point": 5, "side": "under", "rank_score": 1}}
                    }
                ]
            )

    def test_brier_thresholds_and_append_only_statistical_grade(self):
        packet, pub = build()
        source = {"revision": "c" * 64, "events": [GAME], "assets": {}}
        instant = "2026-12-13T23:00Z"

        def calc(s, a):
            return gr.score(packet, pub, [(s, a)], [GAME], {}, source, instant)[0]

        r = calc("under", 0)
        score = r["primary"][0]
        self.assertAlmostEqual(score["challenger_score"], (31 / 56) ** 2)
        self.assertAlmostEqual(score["reference_score"], (4 / 7) ** 2)
        self.assertEqual(score["decided"], 1)
        self.assertIsNone(score["game_interval_975"])
        p = next(x for x in r["ordinary"] if x["model"] == "neutral")
        self.assertEqual((p["binary_brier"], p["abstentions"]), (0.25, 1))
        with self.assertRaisesRegex(ValueError, "premature"):
            gr.score(packet, pub, [("under", 0)], [GAME], {}, source, AT)
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            calc("over", 0)
        with TemporaryDirectory() as temp:
            out = Path(temp)
            args = dict(issue_sha=digest(pub), input_sha=pub["private_packet_sha256"])
            first = old_grade.persist(out, r, **args)
            self.assertEqual(old_grade.persist(out, r, **args), first)
            with self.assertRaisesRegex(ValueError, "discard"):
                old_grade.persist(
                    out,
                    calc("unresolved", None) | {"source_revision": "a" * 64},
                    **args,
                )
            second = old_grade.persist(
                out, calc("over", 2) | {"source_revision": "a" * 64}, **args
            )
            self.assertEqual(second["previous_grade_sha256"], digest(first))
            with self.assertRaisesRegex(ValueError, "changed its earlier grade"):
                old_grade.persist(out, r | {"source_revision": "a" * 64}, **args)

    def test_future_board_waiting_does_not_create_issue(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)

            def probe(s, w):
                return dict(season=s, week=w, qualified=False)

            status = weekly.stage(
                2026, 14, p / "private", p / "pub.json", p / "cache", probe=probe
            )
            self.assertIn("Awaiting", status["state"])
            self.assertFalse((p / "pub.json").exists())
            with self.assertRaisesRegex(ValueError, "W13"):
                weekly.stage(
                    2026, 13, p / "private", p / "pub.json", p / "cache", probe=probe
                )

    def test_later_rosters_and_schedule_use_exact_event(self):
        cal = [
            dict(
                espn="1",
                season="2026",
                week="14",
                game_type="REG",
                home_team="NE",
                away_team="MIA",
                game_id=GAME,
                gameday="2026-12-13",
                gametime="13:00",
            )
        ]
        native = [dict(week=14, date="2026-12-13", home="NE", away="MIA", game_id="n1")]
        board = {"games": [dict(id="1", home="NE", away="MIA", kickoff=KICK)]}
        roster = [
            dict(
                season="2026",
                week="14",
                game_type="REG",
                sleeper_id="s",
                gsis_id="p",
                team="MIA",
                position="WR",
            )
        ]
        facts, people = weekly.target_facts(2026, 14, cal, roster, native, board)
        self.assertEqual(facts["games"][0]["sleeper_game"], "n1")
        self.assertEqual(people["s", "MIA", "WR"], {"p"})
        with self.assertRaisesRegex(ValueError, "event"):
            weekly.target_facts(2026, 14, cal, roster, native + native, board)
        with self.assertRaisesRegex(ValueError, "crosswalk"):
            weekly.target_facts(
                2026, 14, cal, [roster[0] | {"week": "15"}], native, board
            )

    def test_public_w13_witness_and_cursor(self):
        path = f.REPORT / "forward-issue.json"
        gr.authenticate_documents(path, f.REPORT / "forward-witness.json")
        pub = json.loads(path.read_bytes())
        self.assertEqual(
            (pub["case_count"], pub["distinct_players"], len(pub["lists"])),
            (486, 151, 72),
        )
        with TemporaryDirectory() as tmp:
            bad = Path(tmp) / "issue.json"
            bad.write_text(json.dumps(pub | {"case_count": 485}))
            with self.assertRaisesRegex(ValueError, "commitment"):
                gr.authenticate_documents(bad, f.REPORT / "forward-witness.json")


if __name__ == "__main__":
    unittest.main()

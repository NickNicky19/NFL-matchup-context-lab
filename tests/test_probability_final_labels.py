import json
import math
import unittest
from copy import deepcopy
from pathlib import Path

from lab import probability_final_labels as e
from lab import probability_final_labels_reference as ref
from lab.probability_final_labels_scores import paired_loss

SOURCE = "literal_saved_provider_projection"


def fixture():
    c = dict(
        id=0,
        week=9,
        g="game",
        p="player",
        k="rec",
        team="A",
        opp="B",
        book="book",
        line=0.5,
        period="player_game",
        origin="week9",
        source=SOURCE,
        points={"0": 1, "0.5": 2, "1": 3},
    )
    src = dict(
        week=9,
        event="game",
        player_id="player",
        category="rec",
        team="A",
        opponent="B",
        state="numeric",
        actual=0,
        gsis="GSIS",
        espn_id="ESPN",
        roster_dnp=False,
        positive_offensive_work=True,
        offensive_snaps=9,
        game="nfl",
        source_roster="roster-game-1",
        source_final_event="week9",
        credit_witness=[
            dict(
                field="rec", team_credit=9, team_weekly=9, individual_credit=0, anonymous_credit_present=False
            )
        ],
        reason="Positive offensive snaps",
    )
    end = {
        "game": dict(
            status="STATUS_FINAL",
            game="nfl",
            source="week9",
            teams={"A": "1", "B": "2"},
            kickoff="2026-11-01T17:00Z",
        )
    }
    receipts = {
        k: dict(sha256=k, observed="2026-12-03T21:30:00+00:00", updated_at=None)
        for k in ("roster-game-1", "week9")
    }
    return c, src, end, receipts


class GradeIntegrity(unittest.TestCase):
    def test_missing_and_dnp_do_not_withdraw_or_manufacture_numeric_grade(self):
        self.assertEqual(e.retain(0, 0, "unknown", None), (0, 0, False))
        self.assertEqual(e.retain(0, 0, "dnp", None), (0, 0, True))
        self.assertEqual(e.retain("dnp", None, 0, 0), ("dnp", None, True))
        self.assertEqual(e.retain(1, 80, 1, 81), (1, 80, True))
        self.assertEqual(e.retain("unknown", None, "dnp", None), ("dnp", None, False))
        cases = (
            ("numeric", None),
            ("numeric", True),
            ("numeric", 1.5),
            ("numeric", float("nan")),
            ("unknown", 0),
            ("dnp", 0),
            ("void", None),
        )
        for pair in cases:
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                e.proposed(*pair, 0.5)
        self.assertEqual(e.proposed("numeric", -1, 0.5), (0, -1))

    def test_zero_requires_offensive_or_statistical_appearance_and_complete_credits(self):
        c, s, events, r = fixture()
        self.assertEqual(set(e.support(c, s, events, r)), {"final_roster", "final_event"})
        for key, value in (
            ("positive_offensive_work", False),
            ("roster_dnp", True),
            ("source_roster", "wrong_club"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                e.support(c, dict(s, **{key: value}), events, r)
        for key, value in (
            ("individual_credit", 1),
            ("team_weekly", 4),
            ("anonymous_credit_present", True),
            ("field", "rec_yd"),
        ):
            clone = deepcopy(s)
            clone["credit_witness"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                e.support(c, clone, events, r)

    def test_incomplete_or_early_game_and_different_team_are_rejected(self):
        c, s, events, r = fixture()
        for key, value in (
            ("status", "STATUS_SCHEDULED"),
            ("teams", {"A": "1", "X": "2"}),
            ("game", "other-year"),
            ("kickoff", "2026-12-04T01:15Z"),
        ):
            bad = {"game": dict(events["game"], **{key: value})}
            with self.subTest(key=key), self.assertRaises(ValueError):
                e.support(c, s, bad, r)
        for key, value in (
            ("player_id", "other"),
            ("team", "B"),
            ("opponent", "A"),
            ("category", "rec_yd"),
            ("event", "another"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                e.support(c, dict(s, **{key: value}), events, r)

    def test_final_dnp_requires_uncontested_event_roster(self):
        c, s, events, r = fixture()
        dnp = dict(
            s,
            state="dnp",
            actual=None,
            roster_dnp=True,
            positive_offensive_work=False,
            offensive_snaps=None,
            credit_witness=[],
        )
        self.assertTrue(e.support(c, dnp, events, r))
        for patch in (
            {"roster_dnp": None},
            {"offensive_snaps": 1},
            {"defensive_snaps": 3},
            {"positive_offensive_work": True},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                e.support(c, dict(dnp, **patch), events, r)

    def test_immutable_full_game_thresholds_and_points_and_minimum_owner_record(self):
        c, s, events, r = fixture()
        d = {"later": "unknown", "actual_later": None}
        w = {"offer_identity_sha256": "test"}
        grade = dict(
            key=list(e.target(c)),
            book="book",
            line=0.5,
            after="numeric",
            new_actual=0,
            none=1,
            half=2,
            full=3,
        )

        def run(case=c, g=grade):
            return e.revise([case], [d], [w], {tuple(g["key"]): g}, {e.target(c): s}, events, r)

        updated, delta, quarantine = run()
        self.assertEqual(
            (updated[0]["final"], updated[0]["actual_final"], len(delta), quarantine), (0, 0, 1, [])
        )
        self.assertFalse(
            set(delta[0]).intersection(
                {
                    "line",
                    "book",
                    "p",
                    "player_id",
                    "odds",
                    "pos",
                    "name",
                    "laws",
                    "price",
                    "team",
                    "game",
                    "opponent",
                    "model",
                }
            )
        )
        self.assertNotIn("final", d)
        for key, val in (
            ("book", "different"),
            ("period", "half"),
            ("line", 0.0),
            ("source", "fallback"),
            ("points", {"0": 0, "0.5": 2, "1": 3}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                run(case=dict(c, **{key: val}))


class CrosswalkAndScores(unittest.TestCase):
    def candidate(self):
        c, *_ = fixture()
        fp = ref.compact_hash(
            tuple(c[k] for k in ("week", "origin", "g", "p", "k", "book", "line", "period"))
        )
        old = {
            "rows": [
                dict(
                    id=0, offer_identity_sha256=fp, reviewed_stat=None, reviewed_statistical_verdict="UNKNOWN"
                )
            ]
        }
        item = dict(
            id=0,
            offer_identity_sha256=fp,
            previous_statistic=None,
            previous_statistical_verdict="UNKNOWN",
            final_statistic=0,
            final_statistical_verdict="UNDER",
        )
        return c, old, {"frame_rows": 1, "rows": [item]}

    def test_recipient_rejects_duplicates_unknown_ids_wrong_line_and_fabricated_side(self):
        c, old, delta = self.candidate()
        self.assertEqual(ref.apply_delta([c], old, delta), [("UNDER", 0)])
        for patch in (
            {"id": 1},
            {"previous_statistical_verdict": "DNP"},
            {"previous_statistic": 0},
            {"final_statistical_verdict": "OVER"},
            {"offer_identity_sha256": "bad"},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                ref.apply_delta([c], old, dict(delta, rows=[dict(delta["rows"][0], **patch)]))
        with self.assertRaises(ValueError):
            ref.apply_delta([c], old, dict(delta, rows=delta["rows"] * 2))
        with self.assertRaises(ValueError):
            ref.apply_delta([dict(c, line=1.5)], old, delta)

    def test_no_divergent_known_label_replacement(self):
        c, old, delta = self.candidate()
        old["rows"][0].update(reviewed_stat=5, reviewed_statistical_verdict="OVER")
        with self.assertRaises(ValueError):
            ref.apply_delta([c], old, delta)
        self.assertEqual(ref.apply_delta([c], old, dict(delta, rows=[])), [("OVER", 5)])

    def test_paired_compatible_mask_game_block_and_endpoint_conventions(self):
        base = [
            dict(id=0, p="p", g="a", week=9, final=1, laws={"a": 0.25, "b": 0.5}),
            dict(id=1, p="q", g="b", week=10, final=0, laws={"a": 0.25, "b": 0.5}),
            dict(id=2, p="z", g="c", week=11, final=1, laws={"a": None, "b": 0.5}),
        ]
        got = paired_loss(base, "a", "b", "final")
        self.assertEqual((got["cases"], got["games"], got["binary_brier_difference"]), (2, 2, 0.0625))
        self.assertAlmostEqual(got["natural_log_loss_difference"], (math.log(2) + math.log(2 / 3)) / 2)
        self.assertEqual(got, paired_loss(list(reversed(base)), "a", "b", "final"))
        base[0]["laws"]["a"] = 0
        ends = paired_loss(base, "a", "b", "final")
        self.assertEqual(
            (ends["log_difference_status"], ends["natural_log_loss_difference"], ends["log_game_ci95"]),
            ("candidate infinite", None, [None, None]),
        )
        json.dumps(ends, allow_nan=False)


class RetainedEvidence(unittest.TestCase):
    def test_published_case_counts_frozen_capacities_and_confidence(self):
        path = Path(__file__).resolve().parents[1] / "reports/audit4/probability-final-labels.json"
        d = json.loads(path.read_bytes())
        r = d["revisions"][0]["final"]
        self.assertEqual(
            (r["OVER"], r["UNDER"], r["DNP"], r["UNKNOWN"], r["games"], r["players"]),
            (1038, 1204, 55, 6, 56, 284),
        )
        self.assertEqual(
            (
                d["immutable_binding"]["original_orders"],
                d["immutable_binding"]["changed_previous_known_scores"],
            ),
            (96, 0),
        )
        hi = next(
            z
            for z in d["confidence"]
            if z["category"] == "all"
            and z["arm"] == "1_cal"
            and z["side"] == "chosen"
            and z["group"] == "at_least"
            and z["low"] == 0.9
            and z["view"] == "final"
        )
        self.assertEqual((hi["graded"], hi["issued"], hi["observed_hit"]), (21, 21, 7 / 21))
        self.assertEqual((len(d["score_panels"]), len(d["selection_grades"])), (594, 1440))
        top = next(
            s
            for s in d["selection_grades"]
            if s["view"] == "final"
            and s["model"] == "website"
            and s["side"] == "under"
            and s["week"] is None
            and s["capacity"] == 12
        )
        self.assertEqual((top["wins"], top["losses"], top["dnp"], top["unknown"]), (37, 9, 2, 0))

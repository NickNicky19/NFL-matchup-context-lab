import json
import tempfile
import unittest
from pathlib import Path
from collections import defaultdict

from lab import period_stats as period, tactical_ranks as ranks, tactical_rate_reference as ref
from lab.chart_amendment import FLAGS, REL
from lab.play_distribution import EXCLUSIVE, game_vectors, half_law, immutable, scenarios, summarize
from lab.play_grade import ROOT, ORIGIN, WITNESS, load_packet, merge_state
from lab.play_grade_extended import exact_grades
from lab.tactical_credits import measure
from lab.tactical_plays import depth, gapside
from lab.tactical_probability import probability, score, order_lists
from lab.tactical_role_study import predictions
from lab.tactical_study import History


class SourceContracts(unittest.TestCase):
    def test_signed_zero_and_incomplete_combined_statistics(self):
        self.assertEqual(measure({"rush_yd": -2, "rec_yd": 0}, "rush_rec_yd"), -2)
        self.assertIsNone(measure({"rush_yd": 2}, "rush_rec_yd"))

    def test_location_and_depth_do_not_imply_alignment(self):
        self.assertEqual(
            [depth(x) for x in (-1, 0, 9, 10, 19, 20, None)],
            [
                "behind line",
                "short 0–9",
                "short 0–9",
                "intermediate 10–19",
                "intermediate 10–19",
                "deep 20+",
                "unknown",
            ],
        )
        self.assertEqual(gapside("left", "guard"), "left guard")
        self.assertEqual(gapside("middle", ""), "middle")
        self.assertEqual(gapside("", "tackle"), "unknown")

    def test_competition_and_interception_direction(self):
        for cat, expected in [("pass_td", [1, 1, 3, None]), ("pass_int", [2, 2, 1, None])]:
            r = [{"value": v, "category": cat} for v in (0, 0, 1, None)]
            ranks.competition(r, "value", "rank", ["category"])
            self.assertEqual([t["rank"] for t in r], expected)

    def test_no_future_or_same_week_effect(self):
        records = [(i, "g" + str(i), "A", "B", "p", "rush_yd", "left", 3 + i) for i in range(1, 5)]

        def replay(order, future):
            h = History()
            for k in range(1, 4):
                play = records[k - 1]
                plays = [play] * 5 + [(*play[:-1], 9)]
                h.learn_week(k, list(reversed(plays)) if order else plays, {play[1]: "A"})
            f = h.issue(4, "p", "A", "B", "rush_yd", "away")
            h.learn_week(4, [(*records[3][:-1], future)], {"g4": "A"})
            return f

        self.assertEqual(replay(False, 4), replay(True, 50000))
        with self.assertRaises(ValueError):
            History().learn_week(1, [records[1]], {"g2": "A"})

    def test_peer_rows_and_game_shrinkage(self):
        peers = [
            ("a", "p1", (10, 2), 40, 10),
            ("a", "p2", (10, 2), 40, 10),
            ("b", "p3", (10, 2), 20, 10),
            ("c", "p4", (10, 2), 10, 10),
            ("a", "target", (10, 2), 800, 10),
        ]
        arms, g, n = predictions(peers, "target", (10, 2))
        self.assertEqual((g, n), (3, 4))
        self.assertLess(arms["equal_game"], arms["peer_rows"])
        self.assertEqual(predictions(peers, "target", None)[0], {})

    def test_original_rate_eligibility_and_clip(self):
        peers = [(str(i), 1, 4, 1) for i in range(3)]
        self.assertEqual(ref.estimate(peers, True)["factor"], 1.25)
        self.assertIsNone(ref.estimate(peers + [("x", 1, None, 1), ("y", 1, None, 1)], True)["factor"])
        self.assertEqual(ref.estimate(peers + [("x", 1, None, 1)], False)["factor"], 1.25)

    def test_saved_half_point_class_order_and_infinity(self):
        bank = {"e_cents": [-100] * 15 + [100] * 15, "games": 5}
        self.assertEqual(probability(bank, 0.5, 1), 0.5)
        self.assertIsNone(probability(dict(bank, games=4), 0.5, 1))
        r = {"probs": {"0_raw": [1, 0, 0]}, "y": 1, "verdict": "OVER", "g": "a", "p": "x", "week": 9}
        out = score([r], "0_raw")
        self.assertEqual(out["brier"], 1)
        self.assertTrue(out["infinite_log_loss"])
        self.assertIsNone(out["log_loss"])
        json.dumps(out, allow_nan=False)

    def test_tactical_ties_abstain_on_own_mask_and_order_is_fixed(self):
        r = [
            dict(id=i, week=9, p=p, tactical_over=prob, selector={"arms": {"0": True}, "webside": "over"})
            for i, (p, prob) in enumerate([("same", 0.6), ("same", 0.7), ("other", 0.5)])
        ]
        orders = {(s["week"], s["method"], s["side"]): s["ids"] for s in order_lists(r)}
        self.assertEqual(orders[9, "tactical_website_mask", "over"], [1, 2])
        self.assertEqual(orders[9, "tactical_c0_mask", "over"], [1])


class PeriodContracts(unittest.TestCase):
    def test_passer_rating_and_empty_denominators(self):
        self.assertEqual(period.rating(21, 35, 384, 5, 1), 125.5)
        self.assertEqual(period.rating(5, 5, 100, 2, 0), 158.3)
        self.assertEqual(period.rating(0, 10, 0, 0, 5), 0)
        self.assertIsNone(period.rating(0, 0, 0, 0, 0))
        self.assertIsNone(period.profile_rates({})["completion_pct"])
        self.assertRaises(ValueError, period.rating, 4, 3, 10, 0, 0)

    def test_signed_first_five_and_play_identity(self):
        # These are one player's official carries. Source order and play ID diverge.
        r = [(2, 100, -4), (4, 120, 1), (1, 89, -3), (5, 150, 2), (3, 105, -1), (6, 165, 80)]
        self.assertEqual(period.ordered_carries(r)["first_five_qualified"], -5)
        self.assertEqual(period.ordered_carries(r)["carry_sequence"], [89, 100, 105, 120, 150])
        self.assertIsNone(period.ordered_carries(r[:2])["first_five_qualified"])
        self.assertEqual(period.ordered_carries(r[:2])["first_five_partial"], -3)
        self.assertEqual(period.ordered_carries([(1, 123, -2)])["longest_rush"], -2)
        self.assertIsNone(period.ordered_carries([])["longest_rush"])
        with self.assertRaises(ValueError):
            period.ordered_carries([(1, 100, 1), (1, 101, 8)])

    def test_quarters_joint_half_thresholds_and_ot(self):
        self.assertEqual(period.periods(2), ("Q2", "H1", "REG", "FULL"))
        self.assertEqual(period.periods(5), ("OT", "FULL"))
        pairs = [(100, 100), (42, 80)]
        mass = half_law([{"halves_100": sum(y >= 100 for y in pair)} for pair in pairs])
        self.assertEqual(mass, [0.5, 0, 0.5])
        self.assertNotEqual(mass[2], 0.5 * 0.5)

    def test_exclusive_sack_scramble_spike_kneel(self):
        from collections import Counter

        self.assertEqual(period.classify({"qb_spike": "1"}, Counter(pass_att=1)), "spike_play")
        self.assertEqual(period.classify({"qb_kneel": "1"}, Counter(rush_att=1)), "kneel_play")
        self.assertEqual(period.classify({"qb_scramble": "1"}, Counter(rush_att=1)), "scramble_play")
        self.assertEqual(period.classify({}, Counter(sacks_taken=1)), "sack_play")

    def test_crps_and_future_mutation(self):
        v = summarize([(0, 0.5), (2, 0.5)], 1)
        self.assertEqual((v["point"], v["p10"], v["p90"], v["crps"]), (1, 0, 2, 0.5))
        h = [dict(week=i, team="T", opponent="O", event=str(i)) for i in range(1, 5)]
        a = scenarios(h, 5, "T", "O")
        b = scenarios(h[::-1], 5, "T", "O")
        self.assertEqual(a["matchup"], b["matchup"])
        with self.assertRaises(ValueError):
            scenarios(h, 4, "T", "O")

    def test_chart_masks_and_missing_values(self):
        from lab.play_distribution import ROLE_CATS, PERIOD_TARGETS

        stats = {k: 0 for k in EXCLUSIVE}
        stats.update(
            plays=2,
            pass_play=1,
            kneel_play=1,
            known_is_motion=2,
            is_motion=1,
            qualified_is_motion=1,
            ordinary_is_motion=1,
        )
        team = [dict(event="g", week=1, team="a", opponent="b", periods={"FULL": stats})]
        roles = [
            dict(event="g", team="a", position=p, category=c, period=q, actual=None)
            for p, c in ROLE_CATS
            for q in PERIOD_TARGETS
        ]
        self.assertIsNone(game_vectors(team, roles)[0]["v"]["is_motion"])
        self.assertEqual(game_vectors(team, roles, ordinary_chart=True)[0]["v"]["is_motion"], 1)
        stats["qualified_is_motion"] = 0
        self.assertIsNone(game_vectors(team, roles, ordinary_chart=True)[0]["v"]["is_motion"])

    def test_grade_correction_retains_known_zero_and_distinct_people(self):
        key = dict(event="a", team="b", category="pass_yd.Q1", model="m")
        old = [dict(key, actual=0, player_id="p1"), dict(key, actual=5, player_id="p2")]
        new = [dict(key, actual=None, player_id="p1"), dict(key, actual=8, player_id="p2")]
        self.assertEqual([x["actual"] for x in merge_state(old, new)], [0, 8])
        with self.assertRaises(ValueError):
            merge_state([], old[:1] * 2)

    def test_checked_in_forecasts_conserve_snap_and_regulation_counts(self):
        pkt, w = load_packet(ROOT, git_check=False)
        by = defaultdict(dict)
        for r in pkt["team_forecasts"]:
            by[r["event"], r["team"]][r["category"]] = r["point"]
        self.assertEqual(len(by), 28)
        for v in by.values():
            self.assertAlmostEqual(v["plays"], sum(v[k] for k in EXCLUSIVE))
            self.assertAlmostEqual(v["QB.pass_yd.H1"] + v["QB.pass_yd.H2"], v["QB.pass_yd.REG"])
        for p in pkt["player_forecasts"]:
            f = p["forecasts"]
            if "halves_100_joint" in f:
                self.assertAlmostEqual(sum(f["halves_100_joint"]), 1)
        a = json.loads((ROOT / REL).read_bytes())
        self.assertEqual(a["parent_sha256"], w["sha256"])
        self.assertEqual(len(a["team_forecasts"]), 28 * len(FLAGS))

    def test_credit_grader_keeps_player_identity_and_scores_only_eligible_final_components(self):
        r = {
            "event": "1",
            "nflverse_game": "g",
            "team": "A",
            "opponent": "B",
            "category": "pass_att",
            "point": 30,
        }
        pkt = {
            "version": "v1",
            "team_forecasts": [r],
            "player_forecasts": [
                dict(
                    event="1",
                    team="A",
                    opponent="B",
                    gsis="x",
                    player_id="1",
                    player="Example",
                    position="QB",
                    forecasts={
                        "pass_yd.H1": 90,
                        "halves_100_joint": [0.25, 0.5, 0.25],
                        "expected_passer_rating": 98,
                    },
                )
            ],
        }
        ps = [
            dict(
                event="g",
                team="A",
                gsis_id="x",
                periods={"H1": {"pass_yd": 100}, "H2": {"pass_yd": 30}},
                halves_100=1,
                passer_rating=None,
            )
        ]
        rows = exact_grades(
            pkt,
            {"version": "v2", "team_forecasts": []},
            [{"event": "g", "team": "A", "v": {"pass_att": 40}}],
            ps,
        )
        self.assertEqual(len(rows), 5)
        self.assertEqual(
            {q["category"]: q["actual"] for q in rows},
            {
                "pass_att": 40,
                "pass_yd.H1": 100,
                "halves_100_joint.0": 0,
                "halves_100_joint.1": 1,
                "halves_100_joint.2": 0,
            },
        )
        self.assertEqual(sum("player_id" in q for q in rows), 4)

    def test_first_capture_reopened_with_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel in (ORIGIN, WITNESS):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes((ROOT / rel).read_bytes())
            p = json.loads((root / ORIGIN).read_bytes())
            p["team_forecasts"][0]["point"] += 1
            (root / ORIGIN).write_text(json.dumps(p))
            with self.assertRaises(ValueError):
                load_packet(root, git_check=False)
            f = root / "new.json"
            a = immutable(f, {"p": 0})
            self.assertEqual(a, immutable(f, {"p": 0}))
            with self.assertRaises(ValueError):
                immutable(f, {"p": 1})

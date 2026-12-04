from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from lab.s77_windows import (
    Panel,
    Timeline,
    arm_registry,
    case_predictions,
    decision,
    original_models,
    paired,
    point_side,
    put,
)


def schedule(end=13):
    rows = []
    for w in range(1, end + 1):
        rows.append(
            dict(
                season=2026,
                week=w,
                event=f"E{w:02}",
                home="A",
                away="B",
                kickoff=f"2026-09-{w:02}T12:00:00Z",
                completed=True,
            )
        )
    return rows


def player(w, p, club, y, opp=None, snaps=32, role="RB"):
    return dict(
        season=2026,
        week=w,
        event=f"E{w:02}",
        team=club,
        opponent=opp or ("A" if club == "B" else "B"),
        player=p,
        role=role,
        positive=True,
        snaps=snaps,
        values={"rush_yd": y},
    )


def case(w=9):
    return dict(
        season=2026,
        week=w,
        gsis="r",
        role="RB",
        category="rush_yd",
        opponent="B",
        line=5.5,
        literal_provider=7,
        full=8,
    )


class WindowTests(unittest.TestCase):
    def test_complete_calendar_counts_not_equivalent_to_appearances(self):
        t = Timeline([player(w, "r", "A", w) for w in (1, 2, 4, 6, 8)], schedule())
        self.assertEqual(
            t.player(2026, 7, "r", "RB", "rush_yd", "c", 8).reason,
            "incomplete_calendar",
        )
        self.assertEqual(t.player(2026, 9, "r", "RB", "rush_yd", "c", 8).known, 5)
        self.assertEqual(
            t.player(2026, 9, "r", "RB", "rush_yd", "a", 8).reason,
            "incomplete_player_appearances",
        )
        self.assertEqual(
            t.defense(2026, 6, "B", "RB", "rush_yd", "g", 8).reason,
            "incomplete_defense_games",
        )
        self.assertEqual(t.player(2026, 9, "r", "RB", "rush_yd", "a", 3).mean, 6)
        self.assertEqual(t.player(2026, 13, "r", "RB", "rush_yd", "c", 12).known, 5)

    def test_verified_zeros_and_shortening_are_preserved(self):
        history = [
            player(w, "r", "A", v, snaps=s)
            for w, v, s in (
                (1, 0, 1),
                (2, 8, 40),
                (3, None, 41),
                (4, 0, 25),
                (5, 7, 30),
            )
        ]
        t = Timeline(history, schedule())
        law = t.player(2026, 6, "r", "RB", "rush_yd", "c", 5)
        self.assertEqual(law.at(0), (3.75, 0.5, 0, 0.5))
        self.assertEqual((law.known, law.eligible, law.games, law.blocks), (4, 5, 4, 5))
        self.assertEqual(
            t.player(2026, 5, "r", "RB", "rush_yd", "c", 4).reason,
            "insufficient_known_outcomes",
        )

    def test_equal_game_and_equal_player_distributions(self):
        rows = [player(1, f"r{n}", "A", 0) for n in range(3)] + [
            player(2, "r", "A", 6),
            player(3, "r", "A", 12),
        ]
        t = Timeline(rows, schedule())
        game = t.defense(2026, 4, "B", "RB", "rush_yd", "c", 3)
        people = t.defense(2026, 4, "B", "RB", "rush_yd", "c", 3, equal_game=False)
        self.assertEqual((game.known, game.games, game.blocks), (5, 3, 3))
        self.assertAlmostEqual(game.mean, 6)
        self.assertAlmostEqual(people.mean, 18 / 5)
        self.assertAlmostEqual(game.ess, 3)
        self.assertLess(people.ess, 3)

    def test_expected_workload_never_uses_donor_game_realized_snaps(self):
        history = [player(w, "r", "A", w, snaps=30) for w in range(1, 9)] + [
            player(w, "other", "A", 100, snaps=3 if w < 6 else 30) for w in range(1, 9)
        ]
        t = Timeline(history, schedule())
        a = t.defense(2026, 9, "B", "RB", "rush_yd", "c", 8, 30, "expected")
        b = t.defense(2026, 9, "B", "RB", "rush_yd", "c", 8, 30, "realized")
        self.assertGreater(b.known, a.known)
        self.assertGreater(a.workload_missing, 0)
        self.assertLess(a.mean, b.mean)

    def test_week_and_order_mutations_preserve_earlier_150_arm_issue(self):
        history = [player(w, "r", "A", w) for w in range(1, 13)]
        initial = list(
            case_predictions(Timeline(history, schedule()), case(), arm_registry())
        )
        changed = deepcopy(history)
        for r in changed[8:]:
            r["values"]["rush_yd"] = 100000
            r["snaps"] = 0
        revised = list(
            case_predictions(
                Timeline(changed[::-1], schedule()[::-1]), case(), arm_registry()
            )
        )
        self.assertEqual(initial, revised)
        self.assertEqual(len(initial), 150)
        by = {x["arm_id"]: x for x in initial}
        self.assertEqual(by["window-c08-player"]["point"], 4.5)
        self.assertIsNone(by["window-c12-combined"]["point"])
        self.assertEqual(
            by["window-c08-combined-rank"]["reason"],
            "unsupported_or_neutral_rank_or_direction",
        )
        self.assertLess(
            by["window-decay3-player"]["P"][4], by["window-all-player"]["P"][4]
        )
        self.assertEqual(
            len(
                [
                    a
                    for a in arm_registry()
                    if a.punit == "a"
                    and a.plen in (4, 8, 12)
                    and a.dunit == "g"
                    and a.dlen in (4, 8, 12)
                    and a.component == "combined"
                ]
            ),
            9,
        )

    def test_point_only_controls_and_C_declared_under_push_over(self):
        from collections import Counter

        o = dict(
            category="rush_yd",
            role="RB",
            line=9.5,
            team="LA",
            opponent="KC",
            full=12,
            literal_provider=11,
            half=11.5,
            scaled_gap=0.2,
            gsis="00-a",
        )
        c = dict(
            pos="RB",
            team="LAR",
            opp="KC",
            gsis="00-a",
            points={"0": 11, "0.5": 11.5, "1": 12},
            probs={
                k: [0.1, 0, 0.9]
                for k in ("0_raw", "0.5_raw", "1_raw", "0_cal", "0.5_cal", "1_cal")
            },
        )
        stats = Counter()
        r = {a["arm_id"]: a for a in original_models(o, c, stats)}
        self.assertIsNone(r["saved-raw"]["p_over"])
        self.assertAlmostEqual(r["saved-c-1_cal"]["p_over"], 0.9)
        self.assertAlmostEqual(r["saved-c-1_cal"]["p_under"], 0.1)
        self.assertEqual(stats["explicit_GSIS"], 1)
        c["gsis"] = "00-wrong"
        self.assertIsNone(list(original_models(o, c, stats))[-1]["p_over"])

    def test_offered_integer_push_and_source_zero_log_loss(self):
        p = object.__new__(Panel)
        p.active = np.ones((3, 1), dtype=bool)
        p.y_side = np.array([1, 0, -1])
        p.positive = p.known = p.verifiable_grade = np.ones(3, dtype=bool)
        p.dnp = p.venue = np.zeros(3, dtype=bool)
        p.games = np.arange(3)
        p.people = np.arange(3)
        p.x = {"week": np.arange(3)}
        p.half_point = np.array([True, False, True])
        p.arrays = {
            "point": np.array([[3.0], [1.0], [3.0]]),
            "p_over": np.array([[0.6], [0.2], [1.0]]),
            "p_under": np.array([[0.4], [0.5], [0.0]]),
            "p_push": np.array([[0.0], [0.3], [0.0]]),
        }
        p.side = np.array([[1], [-1], [1]])
        p.err = np.array([[0.0], [0.0], [2.0]])
        p.loss = np.array([[0.32], [0.2**2 + 0.5**2 + 0.7**2], [2.0]])
        result = p.scores(np.arange(3), 0, True)
        self.assertEqual(result["zero_probability_observations"], 1)
        self.assertIsNone(result["natural_log_loss"])
        self.assertAlmostEqual(result["brier_binary_halfpoint"], (0.4**2 + 1) / 2)
        self.assertEqual(
            (result["statistical_pushes"], result["wins"], result["losses"]), (1, 1, 1)
        )

    def test_tied_rank_percentiles_and_duplicate_input(self):
        row = player(1, "r", "A", 4)
        with self.assertRaisesRegex(ValueError, "Duplicate positive"):
            Timeline([row, row], schedule())
        with self.assertRaisesRegex(ValueError, "opponent or event mismatch"):
            Timeline([dict(row, opponent="C")], schedule())
        self.assertEqual(point_side(5, 5), "abstain")
        self.assertEqual(decision("x", (5, 0.5, 0.5, 0), 4)["direction"], "abstain")
        with self.assertRaisesRegex(ValueError, "mass"):
            decision("x", (2, 0.9, 0.5, 0), 4)

    def test_defensive_percentiles_use_all_supported_clubs_and_preserve_ties(self):
        games, rows = [], []
        for w in range(1, 5):
            for j in range(8):
                event = f"g-{w}-{j}"
                ids = (2 * j, 2 * j + 1)
                games.append(
                    dict(
                        season=2026,
                        week=w,
                        event=event,
                        home=str(ids[0]),
                        away=str(ids[1]),
                        kickoff=f"2026-10-{w:02}T12:00:00Z",
                        completed=True,
                    )
                )
                for offense, defense in (ids, ids[::-1]):
                    val = min(max(defense, 1), 14)
                    r = player(
                        w, "r" + str(offense), str(offense), val, opp=str(defense)
                    )
                    rows.append(dict(r, event=event))
        rank = Timeline(rows, games).rank(2026, 4, "RB", "rush_yd", "c", 3)
        self.assertEqual(len(rank), 16)
        self.assertEqual(rank["15"], rank["14"])
        self.assertEqual(rank["0"], rank["1"])
        self.assertEqual(rank["15"], 15 / 16)
        self.assertEqual(rank["0"], 1 / 16)

    def test_immutable_private_replay_never_replaces_changed_predictions(self):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "case.ndjson.gz"
            put(f, [{"point": 1}], True)
            baseline = f.read_bytes()
            put(f, [{"point": 1}], True)
            with self.assertRaisesRegex(ValueError, "frozen"):
                put(f, [{"point": 2}], True)
            self.assertEqual(f.read_bytes(), baseline)

    def test_exact_nonidentical_distributions_share_quartile_boundary(self):
        # Both defenses have per-game averages 0, 1 and 2. A float sum over
        # player credits previously split this true tie across the lower gate.
        games, rows = [], []
        for w in (1, 2, 3):
            for k in range(0, 16, 2):
                e = f"g-{w}-{k}"
                teams = (str(k), str(k + 1))
                games.append(
                    dict(schedule(3)[w - 1], event=e, home=teams[0], away=teams[1])
                )
                for offense, defense in (teams, teams[::-1]):
                    if defense in ("3", "4"):
                        groups = (
                            (0,),
                            (1,),
                            (0, 3, 3) if defense == "3" else (1, 1, 4),
                        )
                        credits = groups[w - 1]
                    else:
                        credits = (0 if int(defense) < 3 else 2,)
                    for j, v in enumerate(credits):
                        rows.append(
                            dict(
                                player(w, f"{offense}-{j}", offense, v, opp=defense),
                                event=e,
                            )
                        )
        original = Timeline(rows, games, "forensic-float").rank(
            2026, 4, "RB", "rush_yd", "c", 3
        )
        corrected = Timeline(rows, games).rank(2026, 4, "RB", "rush_yd", "c", 3)
        self.assertGreater(original["3"], 0.25)
        self.assertEqual(corrected["3"], corrected["4"])
        self.assertEqual(corrected["3"], 0.25)

    def test_paired_uncertainty_uses_distinct_games_and_actual_label_intersection(self):
        p = object.__new__(Panel)
        p.models_n = {"a": 0, "b": 1}
        p.games = np.array([0, 0, 1, 2, 3, 3])
        p.people = np.array([0, 0, 1, 2, 3, 3])
        p.x = {"week": np.array([5, 5, 5, 6, 6, 6])}
        p.active = np.ones((6, 2), dtype=bool)
        p.abs_error = np.array([[1, 0], [1, 0], [1, 2], [5, 2], [2, 0], [np.nan, 0]])
        r = paired(p, np.arange(6), "a", "b", "absolute_error", 12)
        self.assertEqual(
            (r["common_pregrade"], r["matched"], r["distinct_games"], r["weeks"]),
            (6, 5, 4, 2),
        )
        self.assertAlmostEqual(r["difference"], 1.2)
        self.assertEqual(
            r, paired(p, np.arange(6)[::-1], "a", "b", "absolute_error", 12)
        )


if __name__ == "__main__":
    unittest.main()

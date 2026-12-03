from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import a5_expanded as study
from lab import a5_expanded_external as extern
from lab import a5_expanded_grades as grader
from lab import a5_expanded_issue as issue
from lab import expanded_controls as old


def game(week, opponent, receiver, count, maximum, role="WR", team="N"):
    return dict(
        season=2026,
        week=week,
        event="g" + str(week) + team,
        team=team,
        opponent=opponent,
        gsis_id=receiver,
        position=role,
        longest_reception=maximum,
        periods={"FULL": {"rec": count}},
    )


class Science(unittest.TestCase):
    def test_signed_complete_game_blocks_reweighted_without_synthetic_lengths(self):
        blocks = [("g1", 1, -4), ("g2", 3, 10), ("g3", 6, 22)]
        estimate = study.weighted_game_law(blocks, 3)
        weights = [Fraction(1, 3), Fraction(1), Fraction(1, 4)]
        expected = {v: float(w / sum(weights)) for (_, _, v), w in zip(blocks, weights)}
        for yard, p in estimate["law"]:
            self.assertAlmostEqual(p, expected[yard])
        self.assertAlmostEqual(estimate["point"], sum(k * p for k, p in expected.items()))
        paired = study.blend(estimate, old.discrete_forecast(old.law([-4, 100])))
        self.assertAlmostEqual(dict(paired["law"])[100], 0.25)
        self.assertAlmostEqual(sum(p for _, p in paired["law"]), 1)

    def prepare(self):
        players = [game(1, "A", "p", 1, -4), game(2, "A", "p", 3, 10), game(3, "A", "p", 6, 22)]
        players += [game(w, "B", "p2", 7, 30, team="M") for w in (1, 2, 3)]
        prior = dict(
            season=2026,
            week=4,
            event="g4N",
            team="N",
            opponent="B",
            player="p",
            role="WR",
            latest_feature_week=3,
            prior_player_events=["g1N", "g2N", "g3N"],
            target="longest_reception",
            period="GAME",
            forecasts={
                "count_mixture_max": old.discrete_forecast(old.law([-4, 10, 22])),
                "earlier_game_max_mean": old.discrete_forecast(old.law([-4, 10, 22])),
            },
        )
        return prior, players

    def test_earlier_only_game_count_and_opponent_component(self):
        row, players = self.prepare()
        result = study.forecast(row, study.EarlierEvidence(players))
        exposure = result["feature_evidence"]
        self.assertEqual(exposure["own_positive_catches"], 10 / 3)
        self.assertEqual(exposure["opponent_distinct_games"], 3)
        self.assertAlmostEqual(exposure["league_catch_mean"], 31 / 6)
        self.assertAlmostEqual(exposure["opponent_shrunk_catch_mean"], (21 + 10 * 31 / 6) / 13)
        future = [game(4, "B", "p2", 99, 95, team="M"), game(5, "B", "p2", 100, 99, team="M")]
        wrong_role = [game(w, "B", "te", 3, 15, role="TE", team="M") for w in (1, 2, 3)]
        permuted = study.forecast(row, study.EarlierEvidence(list(reversed(players + future + wrong_role))))
        self.assertEqual(permuted, result)
        with self.assertRaises(ValueError):
            study.forecast(
                dict(row, prior_player_events=["g1N", "g2N", "g4M"]), study.EarlierEvidence(players + future)
            )
        with self.assertRaisesRegex(ValueError, "Late"):
            study.forecast(
                dict(row, prior_player_events=["g1N", "g2N", "g4N"]),
                study.EarlierEvidence(players + [game(4, "B", "p", 23, 99)]),
            )
        incomplete = study.forecast(row, study.EarlierEvidence(players[:-1]))
        self.assertNotIn("opponent_volume_game_blocks", incomplete["forecasts"])
        self.assertIn("own_volume_game_blocks", incomplete["forecasts"])

    def test_inherited_abstention_and_unresolved_outcomes(self):
        row, players = self.prepare()
        short = dict(row, prior_player_events=["g1N", "g2N"], forecasts={})
        self.assertEqual(study.forecast(short, study.EarlierEvidence(players))["forecasts"], {})
        with self.assertRaises(ValueError):
            study.forecast(dict(short, forecasts=row["forecasts"]), study.EarlierEvidence(players))
        # Unknown captured player-game outcome does not enter either loss or calibration.
        pred = dict(row, actual=None, outcome_state="unresolved")
        pred = study.forecast(pred, study.EarlierEvidence(players))
        out = study.summarize([pred], infer=False)
        self.assertTrue(all(r["scored"] == 0 and r["forecast_available"] == 1 for r in out["arms"]))
        self.assertTrue(all(r["scored"] == 0 and r["observed"] is None for r in out["reliability"]))

    def test_binary_threshold_tail_counts_and_clean_infinite_loss(self):
        pred = old.discrete_forecast(old.law([1, 20, 30], [0.2, 0.3, 0.5]))
        row = dict(actual=20, forecasts={"a": pred})
        z = study.measurements(row, "a")
        self.assertAlmostEqual(z["brier_ge_20"], 0.04)
        self.assertAlmostEqual(z["brier_ge_30"], 0.25)
        self.assertAlmostEqual(z["log_loss_ge_20"], -math.log(0.8))
        z = study.measurements(
            dict(actual=100, forecasts={"a": old.discrete_forecast(old.law([-5, 0]))}), "a"
        )
        self.assertIsNone(z["log_loss_ge_20"])
        almost = old.discrete_forecast(old.law([1, 100], [1 - 1e-14, 1e-14]))
        self.assertGreater(
            study.measurements(dict(actual=100, forecasts={"a": almost}), "a")["log_loss_ge_30"], 30
        )
        json.dumps(study.aggregate([z]), allow_nan=False)

    def test_prospective_revisions_do_not_remove_verified_zeros(self):
        old_event = {"known_indices": [0, 1], "label_sha256": "first", "known": 2}
        incomplete = {"known_indices": [1], "label_sha256": "partial", "known": 1}
        later = {"known_indices": [0, 1], "label_sha256": "revision", "known": 2}
        accepted, held = grader.select({"g": old_event}, {"g": incomplete, "new": later})
        self.assertEqual(set(accepted), {"new"})
        self.assertEqual(held, ["g"])
        self.assertEqual(grader.select({"g": old_event}, {"g": later}), ({"g": later}, []))

    def test_official_receipts_and_original_pre_kickoff_case_identity(self):
        r, rows = issue.reopen(study.ROOT, require_host=True)
        self.assertEqual((len(rows), r["supported"], r["abstained"]), (253, 132, 121))
        self.assertEqual(
            r["case_ndjson_sha256"], "0fa9b988a6d8951f50d831ca26ac97590a086b24b7d7e94c70e9c5f22ff4e0cf"
        )
        self.assertTrue(all("actual" not in row and "outcome_state" not in row for row in rows))
        self.assertEqual(set(r["arm_estimates"].values()), {132})
        self.assertEqual(sum(r["arm_estimates"].values()), 660)
        public = study.ROOT / issue.ISSUE
        self.assertEqual(sha256(public.read_bytes()).hexdigest(), issue.PUBLIC_SHA)
        recovered = extern.audit(study.ROOT)
        self.assertEqual(recovered["compatible_received_laws"], 0)
        self.assertEqual(
            recovered,
            json.loads((study.ROOT / "reports/audit5/expanded-external-baselines.json").read_bytes()),
        )

    def test_external_inventory_ignores_a_later_board_and_detects_corrupt_archives(self):
        board_path = "site/data/research/players/2026-w13.json"
        historical = json.loads((study.ROOT / "reports/audit5/expanded-external-baselines.json").read_bytes())
        with TemporaryDirectory() as work:
            work = Path(work)
            archive = work / "frozen"
            changed = work / "changed"
            for path in extern.SOURCE_SHA256:
                target = archive / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(extern.pinned_input(study.ROOT, path))
            new_board = changed / board_path
            new_board.parent.mkdir(parents=True)
            new_board.write_text('[{"category":"longest_reception"}]')
            self.assertEqual(extern.audit(changed, archive), historical)
            # Use a local fixture commit so Git-free source archives and shallow CI
            # checkouts exercise the same mutation and object recovery checks.
            subprocess.run(["git", "init", "-q", str(archive)], check=True)
            git = ["git", "-C", str(archive)]
            subprocess.run([*git, "add", "."], check=True)
            subprocess.run(
                [*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "immutable input fixture"],
                check=True,
            )
            revision = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
            (archive / board_path).write_text("[]")
            with self.assertRaisesRegex(ValueError, "Missing immutable input"):
                extern.audit(changed, archive)
            with patch.object(extern, "SOURCE_REVISION", revision):
                self.assertEqual(extern.audit(archive), historical)

    def test_weekly_contrast_combines_at_game_weights(self):
        a = dict(
            contrast="x",
            target="halves_100",
            metric="brier",
            candidate="c",
            baseline="b",
            both_scored=3,
            delta=0.2,
            candidate_scores={"brier": 0.5},
            baseline_scores={"brier": 0.3},
        )
        b = dict(a, both_scored=1, delta=-0.1, candidate_scores={"brier": 0.2})
        final = grader.cumulative_contrasts({"one": {"primary": [a]}, "two": {"primary": [b]}})[0]
        self.assertEqual(final["matched"], 4)
        self.assertAlmostEqual(final["delta"], 0.125)
        self.assertAlmostEqual(final["candidate_score"], 0.425)
        self.assertAlmostEqual(final["baseline_score"], 0.3)
        self.assertAlmostEqual(final["game_cluster_interval"][0], -0.1)
        self.assertAlmostEqual(final["game_cluster_interval"][1], 0.2)

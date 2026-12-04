import hashlib
import json
import unittest
from fractions import Fraction

from lab import expanded_controls as m
from lab import expanded_controls_grade as grade
from lab import expanded_controls_issue as issue
from lab import expanded_controls_hosted as hosted, expanded_controls_hosted_grades as hosted_grades
from lab import expanded_controls_matrix as matrix
from lab import expanded_controls_rating as rating_ref
from lab import period_stats


def box(week, yards, attempts=20):
    quarters = {q: {k: week + j for k in m.PERIOD_FIELDS["QB"]} for j, q in enumerate(m.QTR)}
    full = {k: sum(q[k] for q in quarters.values()) for k in m.PERIOD_FIELDS["QB"]}
    full.update(pass_att=attempts, pass_cmp=10, pass_yd=yards, pass_td=1, pass_int=0)
    return dict(
        week=week,
        event=f"g{week}",
        team="KC",
        gsis_id="g-person",
        position="QB",
        halves_100=0,
        periods=quarters | {"FULL": full},
        passer_rating=period_stats.rating(10, attempts, yards, 1, 0),
        plays={"longest_completion": [0, 3, 7, 15]},
        first_five_qualified=None,
    )


class ExpandedScientificChecks(unittest.TestCase):
    def test_signed_order_statistic_opportunity_mixture(self):
        g = [[-2, 4], [-2, 4, 4], [-2, 4, 4, 4, 4]]
        exact = sum(Fraction(3, 10) ** n for n in (2, 3, 5)) / 3
        dist = dict(m.max_law(g))
        self.assertAlmostEqual(dist[-2], float(exact))
        self.assertAlmostEqual(dist[4], float(1 - exact))
        self.assertIsNone(m.max_law([[0], [0], [0]]))
        self.assertIsNone(m.max_law([[-10] * 10, [], [2]]))
        self.assertEqual(m.max_law([[-5] * 4] * 3), [(-5, 1.0)])

    def test_exact_rating_vs_frozen_legacy_and_official_display(self):
        cases = [
            (22, 34, 146, 2, 1, 81.2, 81.3, 81.2),
            (15, 24, 176, 1, 1, 81.2, 81.3, 81.2),
            (8, 15, 62, 0, 0, 63.7, 63.8, 63.8),
            (15, 26, 138, 0, 1, 56.2, 56.3, 56.2),
            (16, 30, 144, 2, 0, 88.7, 88.8, 88.8),
        ]
        for *values, old, new, official in cases:
            self.assertEqual(period_stats.rating(*values), old)
            self.assertEqual(period_stats.rating_exact_v2(*values), new)
            self.assertEqual(rating_ref.exact_rating(*values), new)
        self.assertIsNone(period_stats.rating_exact_v2(0, 0, 0, 0, 0))
        self.assertEqual(period_stats.rating_exact_v2(5, 5, 100, 2, 0), 158.3)
        self.assertRaises(ValueError, period_stats.rating_exact_v2, 5, 3, 100, 1, 0)
        with self.assertRaises(ValueError):
            period_stats.profile_rates({}, rating_rule="untested")
        pair = [box(1, 10, 10), box(2, 300, 50), box(3, 160, 20)]
        law = m.player_predictions(4, pair, "QB", m.role_state(pair))["passer_rating"]
        self.assertNotEqual(law["joint_game_rating"]["point"], law["pooled_component_rating"]["point"])
        self.assertAlmostEqual(law["joint_game_rating"]["point"], sum(r["passer_rating"] for r in pair) / 3)

    def test_threshold_half_law_scales_and_strict_loss(self):
        hist = [{"halves_100": 0}] * 3 + [{"halves_100": 1}]
        self.assertEqual(m.half_law(hist), [0.75, 0.25, 0])
        smoothed = m.half_law(hist, (1, 1, 1))
        self.assertEqual(smoothed, [4 / 7, 2 / 7, 1 / 7])
        self.assertIsNone(m.scoring(m.classify(m.half_law(hist)), 2)["log_loss"])
        self.assertAlmostEqual(m.scoring(m.classify([0.4, 0.6]), 1)["brier"], 0.16)
        self.assertAlmostEqual(m.scoring(m.classify([0.4, 0.6, 0]), 1)["brier"], 0.32)
        b = m.Book()
        c = dict(
            season=2026,
            week=1,
            event="g",
            player="p",
            target="halves_100",
            period="GAME",
            actual=2,
            outcome_state="qualified",
            forecasts={"own": m.classify([0.5, 0.5, 0])},
        )
        for alt in (c, dict(c, actual=None, outcome_state="unresolved"), dict(c, forecasts={})):
            b.update(alt)
        s = b.export()["scores"][0]
        self.assertEqual(
            (s["eligible"], s["outcome_known"], s["available"], s["scored"], s["infinite_log_loss"]),
            (3, 2, 2, 1, 1),
        )
        self.assertIsNone(s["log_loss"])
        json.dumps(b.export(), allow_nan=False)
        twin = {"periods": {"H1": {"pass_yd": 99}, "H2": {"pass_yd": 100}, "FULL": {}}, "halves_100": 1}
        self.assertEqual(matrix.formula_checks([twin], "halves_100"), 1)

    def test_chronology_and_role_history(self):
        p = [box(w, 100 + w) for w in range(1, 6)]
        hist = p[:3]
        a = m.player_predictions(4, hist, "QB", m.role_state(hist))
        self.assertEqual(a, m.player_predictions(4, list(reversed(hist)), "QB", m.role_state(hist)))
        self.assertRaises(ValueError, m.player_predictions, 4, p, "QB", m.role_state(hist))
        future = [dict(r, passer_rating=999, halves_100=2) for r in p[3:]]
        for edition in (p, hist + future):
            earlier = [r for r in edition if r["week"] < 4]
            self.assertEqual(a, m.player_predictions(4, earlier, "QB", m.role_state(earlier)))
        disputed = dict(hist[-1], team="GB")
        self.assertEqual(list(m.allowed_targets(4, hist + [disputed], {"KC", "GB"})), [])
        self.assertRaises(ValueError, m.earlier_player, 4, hist + [hist[1]], "QB")
        self.assertEqual(list(m.allowed_targets(9, hist, {"KC"})), [])

    def test_period_conservation_and_conditional_OT(self):
        h = [box(1, 100), box(2, 200), box(3, 300)]
        rules = m.period_predictions(h, "QB", m.role_state(h))
        for cat in m.PERIOD_FIELDS["QB"]:
            for arm in ("player_quarters", "role_period_shares"):
                p = lambda q: rules[cat, q][arm]["point"]
                self.assertAlmostEqual(sum(p(q) for q in m.QTR), p("REG"))
                self.assertAlmostEqual(p("H1") + p("H2"), p("REG"))
            self.assertNotIn((cat, "OT"), rules)

    def test_private_grade_exact_qualification_and_prior_known_zero(self):
        base = dict(
            season=2026,
            week=13,
            event="g",
            espn="101",
            team="KC",
            opponent="LAR",
            player="P",
            role="QB",
            period="GAME",
            target="passer_rating",
        )
        team = dict(event="g", team="KC", opponent="LAR", periods={"FULL": {}}, qualified={"punts": True})
        lr = dict(team, team="LAR", opponent="KC")
        p = dict(
            gsis_id="P",
            event="g",
            team="KC",
            position="QB",
            periods={"FULL": dict(pass_cmp=15, pass_att=26, pass_yd=138, pass_td=0, pass_int=1)},
            passer_rating=56.2,
        )
        targets = [
            base,
            dict(base, period="OT", target="pass_att"),
            dict(base, player="MISSING"),
            dict(base, player=None, role="team", target="punts"),
        ]
        admitted = grade.labels(targets, {"g"}, [p], [team, lr])
        pick = lambda row: admitted[issue.canonical(issue.case_key(row)).decode().rstrip()]
        self.assertEqual((pick(base)["retained_profile_rating"], pick(base)["actual"]), (56.2, 56.3))
        self.assertEqual(pick(base)["label_rule"], period_stats.RATING_EXACT_V2)
        self.assertIsNone(pick(targets[1])["actual"])
        self.assertIsNone(pick(targets[2])["actual"])
        self.assertEqual(pick(targets[3])["actual"], 0)
        self.assertEqual(
            grade.state_after({"k": {"actual": 0}}, {"k": {"actual": None}}), {"k": {"actual": 0}}
        )
        self.assertEqual(grade.state_after({"k": {"actual": 0}}, {"k": {"actual": 3}}), {"k": {"actual": 3}})
        self.assertRaises(ValueError, grade.labels, targets, {"g"}, [p], [team])
        self.assertRaises(ValueError, grade.labels, [base, base], {"g"}, [p], [team, lr])

    def test_public_earlier_features_reconstruct_private_issue(self):
        public = json.loads((m.ROOT / issue.REL).read_bytes())
        frozen = hosted.rebuild(m.ROOT, public)
        self.assertEqual(len(frozen), 8489)
        h = hashlib.sha256(b"".join(issue.canonical(r) for r in frozen)).hexdigest()
        self.assertEqual(h, public["case_ndjson_sha256"])
        pool = json.loads((m.ROOT / hosted.CONTROL).read_bytes())
        self.assertEqual(pool["earlier_2025_qb_halves_counts"], [245, 263, 166])
        self.assertEqual(pool["through_week"], 12)
        for group in pool["groups"]:
            self.assertTrue(
                set(group)
                <= {
                    "team",
                    "role",
                    "player",
                    "prior_games_sha256",
                    "signed_yard_frequencies",
                    "qualified_carry_pool",
                }
            )
            if "signed_yard_frequencies" in group:
                self.assertGreaterEqual(sum(n for y, n in group["signed_yard_frequencies"]), 10)
            if "qualified_carry_pool" in group:
                self.assertGreaterEqual(group["qualified_carry_pool"][1], 15)

    def test_hosted_partial_regression_preserves_known_zero_and_other_games(self):
        b = dict(
            season=2026,
            week=13,
            team="KC",
            opponent="LAR",
            role="QB",
            target="sacks_taken",
            period="GAME",
            forecasts={"player_recent8": {"point": 1}, "prior_dropback_rate": {"point": 2}},
        )
        groups = {
            "a": [dict(b, event="a", player=p) for p in ("x", "y")],
            "b": [dict(b, event="b", player="z")],
        }

        def outcomes(event, values):
            return {
                issue.canonical(issue.case_key(r)).decode().rstrip(): {
                    "actual": y,
                    "state": "Final" if y is not None else "Unresolved",
                }
                for r, y in zip(groups[event], values, strict=True)
            }

        original, _ = hosted_grades.update_rows({}, {"a": outcomes("a", [0, 2])}, groups)
        self.assertEqual(original["a"]["known_indices"], [0, 1])
        self.assertTrue("forecasts" not in original["a"] and "player" not in original["a"])
        updates, held = hosted_grades.update_rows(
            original, {"a": outcomes("a", [None, 2]), "b": outcomes("b", [3])}, groups
        )
        self.assertEqual(held, ["a"])
        self.assertEqual(set(updates), {"b"})
        new, held = hosted_grades.update_rows(original, {"a": outcomes("a", [1, 2])}, groups)
        self.assertEqual(held, [])
        self.assertNotEqual(original["a"]["label_sha256"], new["a"]["label_sha256"])

    def test_five_independent_nfl_and_espn_readbacks(self):
        data = json.loads((m.ROOT / "reports/audit4/expanded-rating-audit.json").read_bytes())
        rows = data["rows_with_a_revised_label"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(data["checked_qb_game_rows"], 1104)
        for row in rows:
            self.assertEqual(row["official_nfl_display"], row["independent_espn_display"])
            self.assertEqual(row["correct"], rating_ref.exact_rating(*row["components"]))
            self.assertEqual(row["correct"], period_stats.rating_exact_v2(*row["components"]))
        self.assertEqual(sum(r["official_nfl_display"] == r["correct"] for r in rows), 2)
        self.assertEqual(sum(r["official_nfl_display"] == r["reported"] for r in rows), 3)
        self.assertTrue(all(abs(s["mae_change_from_label_correction"]) < 1e-12 for s in data["scores"]))

    def test_public_witness_and_matrix(self):
        root = m.ROOT
        r = json.loads((root / issue.REL).read_bytes())
        w = json.loads((root / grade.WITNESS).read_bytes())
        self.assertEqual(hashlib.sha256((root / issue.REL).read_bytes()).hexdigest(), grade.ORIGIN)
        self.assertEqual(w["host_commit"], grade.HOST)
        self.assertEqual((r["case_records"], r["supported_cases"], r["abstentions"]), (8489, 7839, 650))
        s = json.loads((root / "reports/audit4/expanded-target-matrix.json").read_bytes())
        expected = json.loads((root / matrix.REG).read_bytes())["targets"]
        self.assertEqual([v["id"] for v in s["targets"]], [v["id"] for v in expected])
        for v in s["targets"]:
            self.assertEqual([a["name"] for a in v["stages"]], matrix.NAMES)
            self.assertEqual(v["stages"][-1]["status"], "NOT STARTED")
            self.assertTrue(
                all(q["evidence"] and all((root / p).exists() for p in q["refs"]) for q in v["stages"])
            )
        self.assertEqual(matrix.checkpoint_bindings(), s["source_bindings"])
        for rel, digest in s["source_bindings"].items():
            self.assertEqual(hashlib.sha256(matrix.checkpoint_bytes(rel, digest)).hexdigest(), digest)
        self.assertEqual(len(s["targets"]), 53)
        self.assertEqual(next(v for v in s["targets"] if v["id"] == "fpts")["stages"][1]["status"], "BLOCKED")

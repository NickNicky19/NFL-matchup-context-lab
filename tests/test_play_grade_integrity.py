import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lab import play_grade as pg, play_grade_integrity as valid, play_grade_extended as detail
from lab import tactical_inputs as src, outcome_feed, opportunity_allocation, chart_amendment


class ProspectiveGradeTest(unittest.TestCase):
    def setUp(self):
        self.kick = "2026-12-04T01:15:00Z"
        self.final = "2026-12-04T05:00:00Z"
        self.graded = "2026-12-04T06:00:00Z"
        self.g = "2026_13_KC_LA"
        self.r = dict(
            event="401873096",
            team="KC",
            opponent="LAR",
            kickoff=self.kick,
            nflverse_game=self.g,
            category="pass_att",
            point=30,
        )
        self.p = dict(version="play-distribution-period-v1", team_forecasts=[self.r], player_forecasts=[])
        self.m = dict(version="play-distribution-ftn-ordinary-v2", team_forecasts=[])
        self.a = dict(version="coherent-opportunity-allocation-v1", groups=[])
        self.assets = {
            name: dict(
                url=(src.REVISIONS if name == "play_stats_2026.rds" else src.LOCK)[name]["url"],
                updated_at="2026-12-04T05:40:00Z",
                sha256="a" * 64,
                asset_id=101,
                bytes=10,
            )
            for name in valid.ASSETS
        }
        self.game = dict(
            state="post", home="LAR", away="KC", kickoff=self.kick, completed=True, detail="Final"
        )
        receipt = dict(source_committed_at=self.final, first_observed_at="2026-12-04T05:05:00Z")
        self.batch = outcome_feed.Week(receipt, {self.r["event"]: self.game}, {})
        self.batches = [self.batch]
        self.hashes = {"frozen": "b" * 64}
        self.s = dict(
            assets=self.assets, packets=self.hashes, outcome_receipts=[valid.digest(valid.encode(receipt))]
        )
        self.rev = valid.digest(valid.encode(self.s))
        self.t = valid.targets(self.p, self.m, self.a)
        self.row = dict(
            event=self.r["event"],
            team="KC",
            opponent="LAR",
            category="pass_att",
            model=self.p["version"],
            point=30,
            actual=32,
            error=-2,
            grade_source="official_team_box",
            stat_revision=self.rev,
            graded=1,
            week=13,
            season=2026,
            status="Authenticated final statistic",
        )
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def validate(self, rows=None, source=None, batches=None, when=None):
        s = self.s if source is None else source
        rev = valid.digest(valid.encode(s))
        rr = [dict(r, stat_revision=rev) for r in (rows if rows is not None else [self.row])]
        return valid.validate_rows(
            rr, s, rev, when or self.graded, self.t, self.batches if batches is None else batches, self.hashes
        )

    def test_source_qualification_and_mutated_original_values(self):
        self.validate()
        for mod in (
            dict(point=33, error=1),
            dict(error=0),
            dict(event="other"),
            dict(team="DAL"),
            dict(opponent="DAL"),
            dict(player_id="INJECTED"),
            dict(model="another"),
            dict(actual=True),
            dict(status="claimed"),
            dict(grade_source="reconciled_chart"),
        ):
            with self.subTest(mod=mod), self.assertRaises(ValueError):
                self.validate([dict(self.row, **mod)])
        with self.assertRaises(ValueError):
            self.validate([self.row, self.row])

    def test_requires_post_final_relevant_asset_and_authentic_event(self):
        s = copy.deepcopy(self.s)
        s["assets"][src.TEAM]["updated_at"] = "2026-12-04T04:50:00Z"
        with self.assertRaisesRegex(ValueError, "independently authenticated final"):
            self.validate(source=s)
        # Unrelated chart clock does not block the independently sourced official team box.
        s = copy.deepcopy(self.s)
        s["assets"][src.CHART]["updated_at"] = "2026-11-01T00:00:00Z"
        self.validate(source=s)
        for mod in (
            dict(completed=False),
            dict(state="pre"),
            dict(detail="cancelled"),
            dict(kickoff="2026-12-07T01:30:00Z"),
            dict(home="DET"),
        ):
            b = outcome_feed.Week(self.batch.receipt, {self.r["event"]: dict(self.game, **mod)}, {})
            with (
                self.subTest(mod=mod),
                self.assertRaisesRegex(ValueError, "independently authenticated final"),
            ):
                self.validate(batches=[b])
        with self.assertRaises(ValueError):
            self.validate(when=self.kick)
        s = copy.deepcopy(self.s)
        s["assets"][src.TEAM]["url"] = "https://example.invalid/"
        with self.assertRaises(ValueError):
            self.validate(source=s)
        s = copy.deepcopy(self.s)
        s["outcome_receipts"] = ["d" * 64]
        with self.assertRaises(ValueError):
            self.validate(source=s)

    def write(self, body):
        raw = valid.encode(body)
        file = self.root / valid.FOLDER / (valid.digest(raw) + ".json")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw)
        return file

    def test_content_hash_protects_row_clock_and_previous_link(self):
        rec = valid.record(self.s, [self.row], self.graded, None)
        f = self.write(rec)
        self.assertEqual(len(valid.history(self.root, self.graded, git_check=False)), 1)
        changed = copy.deepcopy(rec)
        changed["rows"][0]["actual"] = 100
        f.write_bytes(valid.encode(changed))
        with self.assertRaises(ValueError):
            valid.history(self.root, self.graded, git_check=False)
        f.unlink()
        f = self.write(changed)
        with self.assertRaises(ValueError):
            valid.history(self.root, self.graded, git_check=False)
        f.unlink()
        self.write(dict(rec, previous="f" * 64))
        with self.assertRaisesRegex(ValueError, "Missing play grade predecessor"):
            valid.history(self.root, self.graded, git_check=False)

    def test_git_rejects_change_and_complete_removal(self):
        def command(*args):
            subprocess.run(
                ["git", "-C", str(self.root), *args],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        command("init", "-q")
        command("config", "user.name", "Tests")
        command("config", "user.email", "test@example.invalid")
        rec = valid.record(self.s, [self.row], "2000-01-01T12:00:00Z", None)
        f = self.write(rec)
        command("add", ".")
        command("commit", "-qm", "First immutable grade")
        self.assertTrue(valid.history(self.root, self.graded)[0][2])
        f.write_text("altered")
        with self.assertRaises(ValueError):
            valid.history(self.root, self.graded)
        command("restore", str(f))
        command("rm", str(f))
        command("commit", "-qm", "Counterfactual removal")
        with self.assertRaisesRegex(ValueError, "changed or was removed"):
            valid.history(self.root, self.graded)

    def test_uncommitted_retry_requires_matching_independent_source_and_values(self):
        rec = valid.record(self.s, [self.row], self.graded, None)
        chain = [("initial", rec, False)]
        valid.ensure_retries_verified(chain, self.rev, [self.row])
        with self.assertRaises(ValueError):
            valid.ensure_retries_verified(chain, self.rev, [dict(self.row, actual=33, error=-3)])
        with self.assertRaises(ValueError):
            valid.ensure_retries_verified(chain, "x", [])

    def test_known_zero_survives_partial_revision_and_stale_source_rejected(self):
        zero = dict(self.row, actual=0, error=30)
        self.assertEqual(pg.merge_state([zero], [dict(self.row, actual=None)])[0]["actual"], 0)
        self.assertEqual(pg.merge_state([zero], [dict(self.row, actual=1, error=29)])[0]["actual"], 1)
        with self.assertRaises(ValueError):
            pg.merge_state([zero, zero], [])
        old = copy.deepcopy(self.assets)
        new = copy.deepcopy(old)
        new[src.TEAM].update(sha256="e" * 64, updated_at="2026-12-04T04:40Z")
        with self.assertRaisesRegex(ValueError, "older conflicting"):
            valid.check_asset_clocks(old, new)

    def test_frozen_allocation_requires_every_member_and_correct_budget(self):
        g = dict(
            self.r,
            budget=dict(point=30),
            members=[
                dict(player_id="P1", player="One", gsis="00-1", position="QB", point=22),
                dict(player_id="other", player="All others", gsis=None, position=None, point=8),
            ],
        )
        self.a["groups"] = [g]
        self.t = valid.targets(self.p, self.m, self.a)
        base = dict(self.row, model=self.a["version"], grade_source="reconciled_plays")

        def member(name, pos, player, point, actual):
            return dict(
                base,
                player_id=name,
                player=player,
                position=pos,
                point=point,
                actual=actual,
                error=point - actual,
            )

        rows = [base, member("P1", "QB", "One", 22, 30), member("other", None, "All others", 8, 2)]
        self.validate(rows)
        self.validate([base])  # Qualified team-only grade when member identities cannot be certified.
        for invalid in (rows[1:], rows[:-1], [*rows[:-1], dict(rows[-1], actual=3, error=5)]):
            with self.assertRaises(ValueError):
                self.validate(invalid)

    def test_completed_box_requires_correct_teams(self):
        rows = [
            dict(game_id=self.g, team="KC", opponent_team="DAL", season="2026", week="13", season_type="REG")
        ]
        with self.assertRaisesRegex(ValueError, "opponent"):
            pg.team_actuals(rows, [])

    def test_pregame_never_publishes_fabricated_grades(self):
        self.write(valid.record(self.s, [self.row], self.kick, None))
        with patch.object(
            pg, "load_packet", return_value=(self.p, dict(expected_first_kickoff=self.kick, sha256="p"))
        ):
            with self.assertRaises(ValueError):
                pg.run(self.root, self.root / "cache", now="2026-12-04T00:00:00Z", git_check=False)
        self.assertFalse((self.root / "site/data/play_grades/grades.json").exists())

    def test_revised_team_budget_retains_prior_members_without_scoring_a_mixed_group(self):
        model = "coherent-opportunity-allocation-v1"
        team = dict(self.row, model=model, actual=26, stat_revision="next")
        member = dict(team, player_id="p", actual=27, stat_revision="old")
        remaining = dict(team, player_id="other", actual=0, stat_revision="old")
        original = [team, member, remaining]
        displayed = valid.current_allocations(original)
        self.assertEqual([r["actual"] for r in displayed], [26, 27, 0])
        self.assertEqual([r["graded"] for r in displayed], [1, 0, 0])
        self.assertEqual([r["graded"] for r in original], [1, 1, 1])
        complete = [
            team,
            dict(member, actual=25, stat_revision="next"),
            dict(remaining, actual=1, stat_revision="next"),
        ]
        self.assertEqual(valid.current_allocations(complete), complete)

    def test_full_public_entrypoint_official_box_safe_retry_and_changed_rows_rejected(self):
        for path, doc in [
            (pg.ORIGIN, self.p),
            (chart_amendment.REL, self.m),
            (opportunity_allocation.REL, self.a),
        ]:
            f = self.root / path
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(valid.encode(doc))
        boxrow = {
            "game_id": self.g,
            "team": "KC",
            "opponent_team": "LAR",
            "season": "2026",
            "week": "13",
            "season_type": "REG",
            "attempts": "32",
        }

        def official(_path, spec):
            return [boxrow] if spec == src.LOCK[src.TEAM] else []

        with (
            patch.object(
                pg, "load_packet", return_value=(self.p, dict(expected_first_kickoff=self.kick, sha256="p"))
            ),
            patch.object(detail, "load_amendment", return_value=self.m),
            patch.object(opportunity_allocation, "load", return_value=self.a),
            patch.object(outcome_feed, "history", return_value=[self.batch.receipt]),
            patch.object(outcome_feed, "materialize", return_value=self.batch),
            patch.object(detail, "acquire", side_effect=lambda n, _c: (self.assets[n], self.root / n)),
            patch.object(detail, "collect", return_value=([], self.assets)),
            patch.object(pg, "read_csv", side_effect=official),
        ):
            self.assertEqual(
                pg.run(self.root, self.root / "cache", now=self.graded, git_check=False),
                "1 authenticated final targets",
            )
            self.assertEqual(
                pg.run(self.root, self.root / "cache", now=self.graded, git_check=False),
                "1 authenticated final targets",
            )
            rows = json.loads((self.root / "site/data/play_grades/grades.json").read_bytes())
            self.assertEqual((rows[0]["actual"], rows[0]["error"]), (32, -2))
            boxrow["attempts"] = "31"
            with self.assertRaisesRegex(ValueError, "independent replay"):
                pg.run(self.root, self.root / "cache", now=self.graded, git_check=False)

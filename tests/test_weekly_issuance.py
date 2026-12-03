"""Exercise a subsequent eligible week without fetches, fits, or real issued forecasts."""

import copy
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from lab import weekly_issuance as weekly, weekly_issuance_evidence as ev
from lab import weekly_issuance_results as results, play_distribution as distribution
from lab import play_grade, play_grade_extended as detail, play_grade_integrity as grading
from lab import outcome_feed, opportunity_allocation, tactical_inputs as src
from lab.period_stats import GROUPS

STAMP = "2026-12-08T20:00:00Z"
ALLOC = "2026-12-08T20:00:01Z"
KICK = "2026-12-11T01:15:00Z"
EVENT = "401999998"
GAME = "2026_14_KC_LA"


def source_test(root):
    for f in ev.REGISTRATIONS.values():
        file = root / f
        file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src.ROOT / f, file)
    players = [
        dict(id="p1", team="KC", opp="LAR", pos="QB", name="Test QB", game_id=EVENT),
        dict(id="p2", team="LAR", opp="KC", pos="WR", name="Unbound WR", game_id=EVENT),
    ]
    board = dict(
        season=2026,
        week=14,
        games=[dict(id=EVENT, home="LAR", away="KC", state="pre", kickoff=KICK)],
        players=players,
    )
    raw = ev.encode(board)
    origin = dict(
        source_board="b" * 40,
        board_sha256=ev.digest(raw),
        board_blob=src.sources.git_blob(raw),
        producer_issued_utc="2026-12-08T19:30:00Z",
        producer_first_capture="2026-12-08T19:32:00Z",
        producer_checked_utc="2026-12-08T19:45:00Z",
    )
    job = root / "releases/2026/w14" / origin["source_board"]
    job.mkdir(parents=True)
    src.put(
        job / "origin.json",
        dict(
            season=2026,
            week=14,
            revision=origin["source_board"],
            issued_at=origin["producer_issued_utc"],
            first_captured_at=origin["producer_first_capture"],
            board_blob=origin["board_blob"],
            points=[[EVENT, "p1", "pass_yd", 223, KICK, "pregame"]],
        ),
    )
    src.put(
        job / "sources.json",
        dict(
            source_repository=src.sources.REPO,
            revision=origin["source_board"],
            files=[
                dict(
                    path=src.sources.BOARD_PATH,
                    sha256=origin["board_sha256"],
                    git_blob=origin["board_blob"],
                )
            ],
        ),
    )
    schedule = {
        EVENT: dict(
            espn=EVENT,
            game_id=GAME,
            game_type="REG",
            week="14",
            season="2026",
            home_team="LA",
            away_team="KC",
            gameday="2026-12-10",
            gametime="20:15",
        )
    }
    periods = []
    positions = []
    athletes = []
    credit = []
    for week in range(10, 14):
        game = f"2026_{week}_KC_LA"
        for club, opp in (("KC", "LAR"), ("LAR", "KC")):
            full = dict(plays=60, pass_att=35, rush_att=25, rec_tgt=28, other_rush=25, pass_play=35)
            for flag in weekly.FLAGS:
                full["ordinary_" + flag] = 1
                full["qualified_" + flag] = 60
            periods.append(
                dict(
                    week=week,
                    event=game,
                    team=club,
                    opponent=opp,
                    periods={"FULL": full},
                    qualified={k: True for k in opportunity_allocation.CATEGORIES},
                )
            )
            for role, cat in distribution.ROLE_CATS:
                for per in distribution.PERIOD_TARGETS:
                    positions.append(
                        dict(
                            week=week,
                            event=game,
                            team=club,
                            opponent=opp,
                            position=role,
                            category=cat,
                            period=per,
                            actual=21,
                        )
                    )
        per = {t: {c: 120 for c in GROUPS["QB"]} for t in distribution.PERIOD_TARGETS}
        per["FULL"].update(pass_cmp=15, pass_att=26, pass_yd=138, pass_td=0, pass_int=1)
        athletes.append(
            dict(
                week=week,
                event=game,
                team="KC",
                position="QB",
                gsis_id="00-001",
                periods=per,
                halves_100=2,
                passer_rating=56.2,
                longest_completion=28,
            )
        )
        credit.append(
            [
                game,
                1,
                "FULL",
                None,
                [
                    ["KC", "00-001", dict(pass_att=35, rush_att=25, rec_tgt=28)],
                    ["LAR", None, dict(pass_att=35, rush_att=25, rec_tgt=28)],
                ],
            ]
        )
    inputs = dict(
        period_team_games=periods,
        period_position_games=positions,
        period_player_games=athletes,
        period_credit_plays=credit,
    )
    refs = {
        k: dict(
            url=(src.REVISIONS[k] if k == "play_stats_2026.rds" else src.LOCK[k])["url"],
            updated_at="2026-12-08T19:20:00Z",
            observed_at="2026-12-08T19:46:00Z",
            sha256="e" * 64,
            bytes=1,
            asset_id=123,
        )
        for k in weekly.ASSETS
    }
    return board, origin, inputs, schedule, {("KC", "p1"): "00-001"}, refs


class SuccessorWeek(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.args = source_test(self.root)
        self.issue = self.make()
        self.rel = ev.folder(2026, 14)
        self.cache = self.root / "cache"
        self.cache.mkdir()

    def make(self, fixture=False):
        return weekly.make_issue(self.root, *self.args, STAMP, ALLOC, test_fixture=fixture)

    def git(self, *args, when="2026-12-08T20:06:00Z"):
        env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        return subprocess.check_output(
            ["git", "-C", str(self.root), *args], env=env, stderr=subprocess.DEVNULL
        )

    def repository(self):
        self.git("init", "-q")
        self.git("config", "user.name", "Tests")
        self.git("config", "user.email", "test@example.invalid")
        self.git("add", "docs", "releases")
        self.git("commit", "-qm", "Existing producer", when="2026-12-08T19:42:00Z")

    def artifact(self, raw=None, at="2026-12-08T20:01:01Z", trigger="schedule"):
        stream = BytesIO()
        with ZipFile(stream, "w") as z:
            for k, b in (raw or ev.bodies(self.issue)).items():
                z.writestr(ZipInfo(k, (2026, 12, 8, 20, 1, 0)), b)
        data = stream.getvalue()
        ref = dict(
            name=ev.name(2026, 14),
            expired=False,
            digest="sha256:" + ev.digest(data),
            size_in_bytes=len(data),
            workflow_run={"id": 77},
            id=500,
            created_at="2026-12-08T20:01:00Z",
            updated_at=at,
        )
        run = dict(
            repository={"full_name": ev.REPO},
            head_branch="main",
            path=".github/workflows/research.yml",
            event=trigger,
            id=77,
            created_at="2026-12-08T19:25:00Z",
            html_url=f"https://github.com/{ev.REPO}/actions/runs/77",
            head_sha="a" * 40,
        )
        return ref, run, data

    def witness(self, **kwargs):
        ref, run, data = self.artifact(**kwargs)
        return ev.witness_archive(self.root, ref, 2026, 14, fetch=lambda _: run, read=lambda _: data)

    def initial(self):
        self.repository()
        raw, proof = self.witness()
        ev.persist(self.root, 2026, 14, raw, proof)
        self.assertEqual(ev.admitted(self.root, self.rel, self.issue), "PENDING_FIRST_GIT")
        self.git("add", "releases")
        self.git("commit", "-qm", "First weekly receipt")
        self.assertEqual(ev.admitted(self.root, self.rel, self.issue), "VERIFIED_PREGAME")
        return proof

    def test_earlier_only_immutable_laws_with_known_zeros_and_unbound_players(self):
        t = self.issue["team_player"]
        m = self.issue["meta"]
        self.assertEqual(
            (m["week"], m["eligible_players"], m["supported_players"], m["team_sides"]), (14, 2, 1, 2)
        )
        sums = [
            a
            for a in self.issue["allocation"]["groups"]
            if a["team"] == "KC" and a["category"] == "pass_att"
        ][0]
        self.assertEqual([p["point"] for p in sums["members"]], [35, 0])
        self.assertEqual(len(self.issue["allocation"]["abstentions"]), 1)
        old = ev.bodies(self.issue)
        inputs = self.args[2]
        inputs["period_player_games"].reverse()
        inputs["period_team_games"].reverse()
        inputs["period_team_games"].append(dict(week=14, event=GAME))
        inputs["period_position_games"].append(dict(week=14, event=GAME))
        inputs["period_player_games"].append(dict(week=14, event=GAME))
        inputs["period_credit_plays"].append([GAME, 999, 0, None, []])
        self.assertEqual(ev.bodies(self.make()), old)
        self.assertTrue(
            all(g[0].split("_")[1] != "14" for sample in t["sampling_support"].values() for g in sample)
        )

    def test_canonical_producer_and_registrations_must_match_on_every_reopen(self):
        job = self.root / "releases/2026/w14" / self.args[1]["source_board"]
        for file, field, value in (
            ("origin.json", "issued_at", STAMP),
            ("origin.json", "board_blob", "a" * 40),
            ("sources.json", "source_repository", "different"),
        ):
            p = job / file
            raw = p.read_bytes()
            d = json.loads(raw)
            d[field] = value
            src.put(p, d)
            with self.assertRaisesRegex(ValueError, "Original Website"):
                ev.validate_issue(self.root, ev.bodies(self.issue))
            p.write_bytes(raw)
        p = self.root / ev.REGISTRATIONS["team_player"]
        p.write_bytes(p.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "registered procedure changed"):
            ev.validate_issue(self.root, ev.bodies(self.issue))

    def test_duplicate_wrong_kickoff_and_future_upstream_are_rejected(self):
        q = self.args[0]["players"]
        q.append(copy.deepcopy(q[0]))
        with self.assertRaisesRegex(ValueError, "Duplicate player"):
            self.make()
        q.pop()
        self.args[3][EVENT]["gametime"] = "18:15"
        with self.assertRaisesRegex(ValueError, "schedule identity/kickoff"):
            self.make()
        self.args[3][EVENT]["gametime"] = "20:15"
        self.args[5][src.PLAY]["updated_at"] = "2026-12-11T08:01:02Z"
        with self.assertRaisesRegex(ValueError, "clock"):
            self.make()

    def test_explicit_fixture_cannot_be_uploaded_persisted_or_graded(self):
        f = self.make(fixture=True)
        raw = ev.bodies(f)
        for action in (lambda: self.witness(raw=raw), lambda: ev.persist(self.root, 2026, 14, raw, {})):
            with self.assertRaisesRegex(ValueError, "fixtures are ineligible"):
                action()
        with self.assertRaises((FileNotFoundError, ValueError)):
            play_grade.run(self.root, self.cache, issue=f)

    def test_resolution_of_prior_artifacts_sorts_first_and_rejects_changed_bytes_or_trigger(self):
        ref, run, b = self.artifact()
        refs = ev.artifacts(
            2026,
            14,
            fetch=lambda _: {
                "total_count": 2,
                "artifacts": [dict(ref, id=501, created_at="2026-12-08T20:02:00Z"), ref],
            },
        )
        self.assertEqual([r["id"] for r in refs], [500, 501])
        with self.assertRaisesRegex(ValueError, "archive differs"):
            ev.witness_archive(self.root, ref, 2026, 14, fetch=lambda _: run, read=lambda _: b[:-1])
        with self.assertRaisesRegex(ValueError, "unauthorized producer"):
            self.witness(trigger="push")
        with self.assertRaisesRegex(ValueError, "payload has changed"):
            raw = ev.bodies(self.issue)
            p = json.loads(raw["chart.json"])
            p["team_forecasts"][0]["point"] = 9
            raw["chart.json"] = ev.encode(p)
            self.witness(raw=raw)

    def test_early_github_witness_and_predeadline_git_required_and_modification_rejected(self):
        self.initial()
        self.assertEqual(ev.all_issues(self.root), [self.rel])
        file = self.root / self.rel / "chart.json"
        file.write_text("changed")
        with self.assertRaisesRegex(ValueError, "Working copy"):
            ev.all_issues(self.root)
        self.git("restore", str(file))
        self.git("rm", str(file))
        self.git("commit", "-qm", "Invalid removal")
        with self.assertRaisesRegex(ValueError, "changed or removed"):
            ev.all_issues(self.root)

    def test_rollover_writer_paths_retry_and_recover_first_server_artifact(self):
        self.repository()
        state = self.root / "site/data/status.json"
        src.put(state, {"season": 2026, "week": 14})
        stage = self.cache / "stage"
        out = self.cache / "outputs"
        items = self.args
        stamps = iter(["2026-12-08T19:49Z", "2026-12-08T19:50Z", STAMP, ALLOC, "2026-12-08T20:00:02Z"])
        with (
            patch.object(ev, "artifacts", return_value=[]),
            patch.object(weekly, "choose_board", return_value=items[:2]),
            patch.object(weekly, "acquire", return_value=({}, None)),
            patch.object(weekly, "history_features", return_value=(items[2], items[3], items[4], items[5])),
            patch.object(ev, "utc", side_effect=lambda: next(stamps)),
        ):
            self.assertIn("Staged a fresh", weekly.prepare(self.root, self.cache, stage, out))
        self.assertEqual({p.name: p.read_bytes() for p in stage.iterdir()}, ev.bodies(self.issue))
        with (
            patch.object(ev, "artifacts", return_value=[]),
            patch.object(weekly, "choose_board", return_value=items[:2]),
            patch.object(ev, "utc", return_value="2026-12-08T20:00:03Z"),
        ):
            self.assertIn("Retrying exact", weekly.prepare(self.root, self.cache, stage, out))
        ref, run, data = self.artifact()
        with (
            patch.object(ev, "artifacts", return_value=[ref]),
            patch.object(ev, "fetch_json", side_effect=lambda p: run if "/runs/" in p else ref),
            patch.object(ev.sources, "read_url", return_value=data),
        ):
            self.assertIn("Recovered", weekly.prepare(self.root, self.cache, stage, out))
            self.assertEqual(weekly.receive(self.root, 500), "PREGAME")
        src.put(state, {"season": 2026, "week": 13})
        self.assertIn("previously frozen Week 13", weekly.prepare(self.root, self.cache, stage, out))

    def test_late_artifact_is_never_a_pregame_origin(self):
        self.repository()
        raw, proof = self.witness(at=KICK)
        ev.persist(self.root, 2026, 14, raw, proof)
        self.git("add", "releases")
        self.git("commit", "-qm", "Delayed writer", when="2026-12-11T01:16:00Z")
        self.assertEqual(ev.admitted(self.root, self.rel, self.issue), "LATE_PERSISTENCE")
        with self.assertRaisesRegex(ValueError, "independently witnessed pregame"):
            play_grade.run(self.root, self.cache, issue=self.issue)

    def test_later_git_recovery_preserves_proven_predeadline_server_bytes(self):
        self.repository()
        raw, proof = self.witness()
        ev.persist(self.root, 2026, 14, raw, proof)
        self.git("add", "releases")
        self.git("commit", "-qm", "Recovered known pregame artifact", when="2026-12-11T05:01Z")
        self.assertEqual(ev.admitted(self.root, self.rel, self.issue), "VERIFIED_PREGAME")
        ref, run, data = self.artifact()
        self.assertEqual(
            ev.remote_grade_gate(
                self.root,
                self.rel,
                self.issue,
                "2026-12-11T06:00Z",
                fetch=lambda path: run if "/runs/" in path else ref,
                read=lambda _: data,
            ),
            "VERIFIED_PREGAME",
        )

    def test_fabricated_or_expired_server_metadata_cannot_first_qualify_a_committed_origin(self):
        self.initial()
        ref, run, raw = self.artifact()
        when = "2026-12-08T20:09Z"
        self.assertEqual(
            ev.remote_grade_gate(
                self.root, self.rel, self.issue, when, fetch=lambda _: dict(ref, expired=True)
            ),
            "EXTERNAL_ARCHIVE_UNAVAILABLE",
        )
        with self.assertRaisesRegex(ValueError, "server artifact metadata"):
            ev.remote_grade_gate(
                self.root,
                self.rel,
                self.issue,
                when,
                fetch=lambda _: dict(ref, digest="sha256:" + "c" * 64),
            )

        def get(path):
            return run if "/runs/" in path else ref

        self.assertEqual(
            ev.remote_grade_gate(self.root, self.rel, self.issue, when, fetch=get, read=lambda _: raw),
            "VERIFIED_PREGAME",
        )
        self.git("add", "releases/weekly-play-attestations")
        self.git("commit", "-qm", "Recorded independent audit", when="2026-12-08T20:10:00Z")
        self.assertEqual(
            ev.remote_grade_gate(
                self.root,
                self.rel,
                self.issue,
                "2027-03-12T20:00Z",
                fetch=lambda _: dict(ref, expired=True),
            ),
            "VERIFIED_PREGAME",
        )

    def test_passer_rating_preserves_original_point_and_retains_versioned_label(self):
        from lab.period_stats import RATING_EXACT_V2

        t = self.issue["team_player"]
        qb = t["player_forecasts"][0]
        self.assertEqual(qb["forecasts"]["expected_passer_rating"], 56.3)
        self.assertEqual(self.issue["meta"]["target_rules"]["expected_passer_rating"], RATING_EXACT_V2)
        expected = copy.deepcopy(t)
        q = expected["player_forecasts"][0]
        q["forecasts"] = {"expected_passer_rating": 56.2}
        actual = dict(self.args[2]["period_player_games"][0], event=GAME)
        rows = detail.exact_grades(expected, self.issue["chart"], [], [actual])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["point"], row["actual"], row["retained_rating_v1"]), (56.2, 56.3, 56.2))
        self.assertEqual(
            (row["outcome_rule"], row["rating_components"]), (RATING_EXACT_V2, [15, 26, 138, 0, 1])
        )

    def test_model_binary_and_multiclass_laws_do_not_admit_negative_probabilities(self):
        for key, value in (("halves_100_joint", [-0.1, 0.5, 0.6]), ("h1_ge100", 1.1)):
            t = copy.deepcopy(self.issue["team_player"])
            t["player_forecasts"][0]["forecasts"][key] = value
            with self.assertRaisesRegex(ValueError, "Invalid frozen"):
                grading.targets(t, self.issue["chart"], self.issue["allocation"])

    def test_week14_entrypoint_pregame_final_zero_partial_correction_and_clock(self):
        self.initial()
        archive, run, bytes_ = self.artifact()
        query = patch.object(ev, "fetch_json", side_effect=lambda p: run if "/runs/" in p else archive)
        download = patch.object(ev.sources, "read_url", return_value=bytes_)
        query.start()
        download.start()
        self.addCleanup(query.stop)
        self.addCleanup(download.stop)
        self.assertEqual(
            play_grade.run(self.root, self.cache, now="2026-12-08T20:08:00Z", issue=self.issue), "Pregame"
        )
        self.git("add", "releases/weekly-play-attestations")
        self.git("commit", "-qm", "Independent GitHub readback", when="2026-12-08T20:09:00Z")
        ref = dict(
            season=2026,
            week=14,
            source_committed_at="2026-12-11T05:00:00Z",
            first_observed_at="2026-12-11T05:01:00Z",
        )
        g = dict(state="post", completed=True, detail="Final", kickoff=KICK, home="LAR", away="KC")
        b = outcome_feed.Week(ref, {EVENT: g}, {})
        assets = {k: dict(v, updated_at="2026-12-11T05:02:00Z") for k, v in self.args[-1].items()}
        acquired = {k: (v, None) for k, v in assets.items()}
        box = dict(
            season="2026",
            week="14",
            season_type="REG",
            team="KC",
            opponent_team="LAR",
            game_id=GAME,
            attempts="0",
        )
        tier = self.root / "releases/weekly-play-grades/2026/w14"

        def consume():
            with (
                patch.object(outcome_feed, "history", return_value=[ref]),
                patch.object(outcome_feed, "materialize", return_value=b),
                patch.object(play_grade, "read_csv", side_effect=[[box], []]),
                patch.object(detail, "collect", return_value=([], assets)),
            ):
                return play_grade.run(
                    self.root,
                    self.cache,
                    now="2026-12-11T05:07:00Z",
                    issue=self.issue,
                    asset_cache=acquired,
                )

        self.assertEqual(consume(), "1 authenticated final targets")

        def actual():
            return json.loads(next((self.cache / "weekly-grade-view").glob("*/grades.json")).read_bytes())

        self.assertEqual(actual()[0]["actual"], 0)
        self.assertEqual(len(list(tier.glob("*.json"))), 1)
        self.git("add", str(tier))
        self.git("commit", "-qm", "First later grade", when="2026-12-11T05:08:00Z")
        box["attempts"] = ""
        assets[src.TEAM].update(sha256="f" * 64, updated_at="2026-12-11T05:03:00Z")
        self.assertEqual(consume(), "1 authenticated final targets")
        self.assertEqual(actual()[0]["actual"], 0)
        box["attempts"] = "31"
        assets[src.TEAM].update(sha256="9" * 64, updated_at="2026-12-11T05:04:00Z")
        self.assertEqual(consume(), "1 authenticated final targets")
        self.assertEqual(actual()[0]["actual"], 31)
        self.assertEqual(len(list(tier.glob("*.json"))), 2)
        # A receipt from another slate or for a rescheduled kickoff cannot settle this origin.
        for label, game, receipt in (
            ("week", g, dict(ref, week=13)),
            ("kickoff", dict(g, kickoff="2026-12-11T02:15Z"), ref),
        ):
            with self.subTest(label=label):
                target = dict(espn=EVENT, team="KC", opponent="LAR", game=GAME, kickoff=KICK)
                self.assertEqual(
                    play_grade.event_status(
                        target,
                        [outcome_feed.Week(receipt, {EVENT: game}, {})],
                        "2026-12-11T05:07:00Z",
                        season=2026,
                        week=14,
                    ),
                    "Event or kickoff changed",
                )

    def test_forecast_abstention_can_have_an_independently_known_zero_without_a_score(self):
        from lab import weekly_issuance_labels as labels

        self.args[4][("LAR", "p2")] = "00-002"
        issue = self.make()
        eligible = labels.available_targets(issue["team_player"], issue["allocation"])
        person = dict(
            event=GAME,
            team="LAR",
            gsis_id="00-002",
            position="WR",
            periods={"FULL": {"rec": 0, "rec_tgt": 0}, "Q1": {"rec": 0}},
            longest_reception=None,
        )
        rows = labels.observe(eligible, {GAME}, [person])
        self.assertTrue(rows)
        self.assertEqual([r["actual"] for r in rows if r["category"] == "rec.Q1"], [0])
        self.assertFalse(any(r["category"] == "rec.H1" for r in rows))
        self.assertEqual(labels.observe(eligible, {GAME}, [dict(person, position="RB")]), [])
        b = outcome_feed.Week(
            dict(week=14, season=2026, source_committed_at="2026-12-11T05:15Z"),
            {
                EVENT: dict(
                    home="LAR", away="KC", completed=True, state="post", detail="Final", kickoff=KICK
                )
            },
            {},
        )
        source = dict(
            outcome_receipts=["a"],
            assets={k: dict(updated_at="2026-12-11T05:25Z") for k in grading.CREDIT_CLOCKS},
        )
        labels.validate(rows, eligible, source, [b], 2026, 14)
        with self.assertRaisesRegex(ValueError, "duplicated"):
            labels.validate(rows + rows, eligible, source, [b], 2026, 14)
        with self.assertRaisesRegex(ValueError, "authenticated final"):
            labels.validate(rows, eligible, source, [], 2026, 14)
        folder = self.root / "availability"
        folder.mkdir()
        content = ev.encode(
            dict(
                previous=None,
                revision="observed",
                observed_at="2026-12-11T06:00Z",
                abstention_outcomes=rows,
            )
        )
        (folder / (ev.digest(content) + ".json")).write_bytes(content)
        availability = labels.read_active(folder, {(EVENT, "KC")})
        emitted = results.emit_cases(issue, [], 2026, 14, availability)
        cohort = [r for r in emitted if (r["player_id"], r["category"], r["period"]) == ("p2", "rec", "Q1")]
        scored = results.evaluate(cohort, {"observed": "2026-12-11T06:00Z"})[0]
        self.assertEqual(
            (scored["known_outcomes"], scored["known_without_forecast"], scored["known_with_forecast"]),
            (1, 1, 0),
        )
        self.assertEqual(
            (scored["eligible"], scored["support_abstentions"], scored["coverage"], scored["mae"]),
            (1, 1, 0, None),
        )
        self.assertEqual(labels.read_active(folder, set()), {})

    def test_coverage_scores_keep_eligible_abstention_and_true_zero_independent(self):
        cases = results.emit_cases(self.issue, [], 2026, 14)
        c = next(
            r for r in cases if r["category"] == "pass_att" and r["scope"] == "Team" and r["team"] == "KC"
        )
        a = dict(c, actual=0, error=c["point"], outcome_revision="r")
        z = dict(c, _supported=False, point=None)
        aggregate = results.evaluate([a, c, z], {"r": "2026-12-11T06:00Z"})[0]
        self.assertEqual(
            (
                aggregate["eligible"],
                aggregate["issued"],
                aggregate["known_with_forecast"],
                aggregate["support_abstentions"],
            ),
            (3, 2, 1, 1),
        )
        self.assertEqual(aggregate["crps_cases"], 1)
        self.assertIsNone(aggregate["dnp_verified"])

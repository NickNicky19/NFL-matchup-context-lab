"""Event-only intake cannot manufacture player credit or alter the original issue."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab import sources, weekly_play_finals as finals
from lab.outcome_feed import Week, digest, encode
from lab.statistical_grades import event_status


class WeeklyFinals(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.cache = Path(temp.name) / "lab", Path(temp.name) / "private"
        self.issued = "2026-12-13T22:00:00Z"
        self.now = "2026-12-14T15:00:00Z"
        self.game = dict(
            id="123", away="KC", home="LAR", kickoff="2026-12-13T18:00Z",
            state="post", completed=True, detail="Final", home_score=0, away_score=7,
            odds=dict(spread=1),
        )
        self.case = dict(
            espn="123", game="2026_14_KC_LA", team="KC", opponent="LAR", kickoff=self.game["kickoff"]
        )
        self.packet = dict(
            season=2026, week=14, team_forecasts=[dict(event="123", kickoff=self.game["kickoff"])]
        )
        self.absent = Week(dict(state="FILE_ABSENT", first_observed_at="2026-12-09T00:00Z"), {}, {})

    def persist(self, mark="a", observed="2026-12-13T22:03Z", games=None):
        revision = mark * 40
        folder = self.root / "releases/2026/w14" / revision
        board = dict(
            season=2026, week=14, generated_at=self.issued, games=games or [self.game],
            players=[dict(player_id="untrusted", stats=dict(rec=99))],
        )
        data = encode(board)
        ref = dict(path=sources.BOARD_PATH, git_blob=sources.git_blob(data), bytes=len(data), sha256=digest(data))
        catalog = dict(files=[ref], source_repository=sources.REPO, revision=revision, git_tree="d" * 40)
        origin = dict(
            revision=revision, season=2026, week=14, first_captured_at=observed,
            issued_at=self.issued, board_blob=ref["git_blob"],
        )
        producer = dict(source_revision=revision, source_commit_at="2026-12-13T22:01:00Z")
        for name, doc in (("sources", catalog), ("producer", producer), ("origin", origin)):
            sources.immutable_write(folder / (name + ".json"), encode(doc))
        path = self.cache / revision / sources.BOARD_PATH
        sources.immutable_write(path, data)
        return path

    def read(self, batches=None):
        return finals.supplement(
            self.root, self.cache, batches or [self.absent], self.packet, self.now, git_check=False
        )

    def status(self, batches, case=None, at=None):
        return event_status(case or self.case, batches, at or self.now, season=2026, week=14)

    def test_only_event_status_with_exact_identity_and_postfinal_official_clocks(self):
        self.persist()
        batches = self.read()
        self.assertEqual(self.status(batches), "Qualified final")
        self.assertEqual(self.status(batches, at=self.issued), "Awaiting post-final statistical revision")
        self.assertEqual(self.status(batches, dict(self.case, opponent="ARI")), "Event or kickoff changed")
        self.assertEqual(self.status(batches, dict(self.case, kickoff=self.now)), "Event or kickoff changed")
        self.assertEqual(self.status(batches, dict(self.case, espn="124")), "Awaiting final")
        self.assertEqual(batches[1].players, {})
        self.assertNotIn("odds", batches[1].games["123"])
        self.assertEqual(batches[1].receipt["previous"], digest(encode(self.absent.receipt)))
        self.assertEqual(self.read(), batches)

    def test_earlier_status_preserved_when_correction_or_native_week_arrives(self):
        self.persist()
        prior = self.read()
        self.persist("b", "2026-12-14T02:00Z", [dict(self.game, completed=False)])
        corrected = self.read()
        self.assertEqual(corrected[:-1], prior)
        self.assertEqual(self.status(corrected), "Awaiting confirmed final")
        final = Week(
            dict(state="FILE_PRESENT", source_committed_at="2026-12-14T06:00Z",
                 first_observed_at="2026-12-14T06:10Z"),
            {"123": self.game},
            {},
        )
        canonical = self.read([self.absent, final])
        self.assertEqual(canonical[:-1], corrected)
        self.assertEqual(self.status(canonical), "Qualified final")
        self.assertEqual(self.read([final]), [final])

    def test_digest_reopened_before_previous_state_is_used(self):
        path = self.persist()
        self.read()
        path.write_bytes(b"unrelated")
        with self.assertRaisesRegex(ValueError, "bytes"):
            self.read()

    def test_duplicate_game_fails_closed(self):
        self.persist(games=[self.game, self.game])
        with self.assertRaisesRegex(ValueError, "duplicated"):
            self.read()

    def test_pregame_final_rejected(self):
        self.persist(games=[dict(self.game, kickoff=self.now)])
        with self.assertRaisesRegex(ValueError, "before kickoff"):
            self.read()

    def test_unknown_score_postponement_and_live_game_are_not_finals(self):
        self.persist(games=[
            dict(self.game, away_score=None),
            dict(self.game, id="124", detail="Postponed"),
            dict(self.game, id="125", state="in"),
        ])
        history = self.read()
        for event in ("123", "124", "125"):
            self.assertEqual(self.status(history, dict(self.case, espn=event)), "Awaiting confirmed final")

    def test_unseen_evidence_cannot_enter_earlier_observation(self):
        self.persist()
        self.now = "2026-12-13T22:02Z"
        self.assertEqual(self.read(), [self.absent])

    def test_receipt_tampering_is_rejected(self):
        self.persist()
        self.read()
        f = next((self.root / "releases/weekly-play-finals").rglob("*.json"))
        f.write_bytes(f.read_bytes().replace(b"KC", b"SF"))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.read()

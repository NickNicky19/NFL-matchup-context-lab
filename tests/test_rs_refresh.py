import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from lab import rs_refresh as rf, rs_source as source
from lab.release import validate_pack

CLOCK = "2026-12-03T23:24:08+00:00"


class RankingLifecycle(unittest.TestCase):
    def test_complete_final_requires_end_and_four_periods_and_unique_play_ids(self):
        schedule = [
            dict(
                season="2026",
                game_type="REG",
                game_id="g",
                home_score="0",
                away_score="14",
                gameday="2026-10-01",
                gametime="12:00",
            )
        ]
        plays = [
            dict(game_id="g", play_id=str(q), qtr=str(q), game_end=str(int(q == 4)))
            for q in range(1, 5)
        ]

        def read(_, key):
            return schedule if key == source.src.SCHEDULE else plays

        self.assertEqual(set(source.complete_events(read, 2026, CLOCK)[0]), {"g"})
        plays.append(plays[0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            source.complete_events(read, 2026, CLOCK)
        plays.pop()
        plays.pop()
        with self.assertRaisesRegex(ValueError, "four regulation"):
            source.complete_events(read, 2026, CLOCK)

    def test_rescheduled_or_misidentified_final_preserves_original_issue(self):
        fixture = {
            "2026_13_X": dict(
                week="13",
                espn="77",
                gameday="2026-12-03",
                gametime="20:15",
                home_team="NE",
                away_team="BUF",
            )
        }
        frozen = {
            "2026_13_X": dict(
                teams=["BUF", "NE"], espn="77", kickoff="2026-12-04T01:15Z"
            )
        }
        finals = {"2026_13_X": {"game_id": "2026_13_X"}}
        clock = "2026-12-04T05:30Z"
        self.assertEqual(
            rf.gradeable_events(fixture, frozen, finals, clock), (finals, {})
        )
        for delta in [
            {"gametime": "20:16"},
            {"espn": "78"},
            {"away_team": "NYJ"},
            {"week": "14"},
        ]:
            changed = {"2026_13_X": fixture["2026_13_X"] | delta}
            eligible, held = rf.gradeable_events(changed, frozen, finals, clock)
            self.assertFalse(eligible)
            self.assertIn("2026_13_X", held)
        self.assertFalse(
            rf.gradeable_events(fixture, frozen, finals, "2026-12-04T01:00Z")[0]
        )

    def test_asset_clock_and_previous_game_identity_cannot_regress(self):
        old = dict(updated_at="2026-11-30T21:00:00Z", sha256="a", asset_id=3)
        prior = {"events": ["g1"], "assets": {"stat": old}}
        with self.assertRaisesRegex(ValueError, "disappeared"):
            rf.verify_progress(prior, {"stat": old}, {})
        for update in [{"updated_at": "2026-11-01T00:00:00Z"}, {"sha256": "altered"}]:
            with self.assertRaises(ValueError):
                rf.verify_progress(prior, {"stat": old | update}, {"g1"})
        rf.verify_progress(
            prior,
            {
                "stat": old
                | {"sha256": "corrected", "updated_at": "2026-12-01T01:00:00Z"}
            },
            {"g1", "g2"},
        )

    def test_partial_source_cannot_remove_a_known_week_or_opportunity_denominator(self):
        before = {"player1": (2, 1), "team1": (1, 0)}
        rf.verify_support(before, {"player1": (2, 2), "team1": (1, 0)})
        for incomplete in [{"team1": (1, 0)}, {"team1": (1, 0), "player1": (2, 0)}]:
            with self.assertRaisesRegex(ValueError, "lost historical support"):
                rf.verify_support(before, incomplete)

    def test_partial_swap_restores_both_old_packs(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            for f in ["previous1", "previous2", "new1"]:
                (root / f).write_text(f)
            with self.assertRaises(FileNotFoundError):
                rf.safe_repo_update(
                    [
                        (root / "new1", root / "previous1"),
                        (root / "no-stage", root / "previous2"),
                    ],
                    root,
                )
            self.assertEqual((root / "previous1").read_text(), "previous1")
            self.assertEqual((root / "previous2").read_text(), "previous2")

    def test_unavailable_source_preserves_previous_edition_and_marks_site(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            parent = root / rf.BASE / "2026"
            first = parent / "a" / "source.json"
            proof = dict(
                revision="a",
                events=["g1"],
                as_of=CLOCK,
                last_week=12,
                source_url="https://example.org/source",
            )
            rf.put(first, proof)
            rf.put(
                parent / "current.json",
                dict(
                    revision="a",
                    receipt_sha256=rf.hashlib.sha256(first.read_bytes()).hexdigest(),
                ),
            )
            before = first.read_bytes()
            with patch.object(
                source, "load_assets", side_effect=OSError("source unavailable")
            ):
                self.assertEqual(rf.run(root, root / "cache", 2026, CLOCK), 2)
            self.assertEqual(first.read_bytes(), before)
            status = root / rf.SITE / "ranking_updates"
            validate_pack(status / "index.json")
            self.assertEqual(
                json.loads((status / "current.json").read_bytes())[0]["state"],
                "Degraded",
            )

    def test_freshness_pack_keeps_other_seasons(self):
        with TemporaryDirectory() as t:
            root = Path(t)
            p = dict(
                events=["g1"],
                as_of=CLOCK,
                last_week=12,
                source_url="https://example.org/source",
                revision="a",
            )
            rf.status(root, 2025, "Qualified", CLOCK, p, "verified")
            rf.status(root, 2026, "Qualified", CLOCK, p | {"revision": "b"}, "verified")
            rf.status(
                root, 2026, "Verified unchanged", CLOCK, p | {"revision": "b"}, "same"
            )
            rows = rf.load(root / rf.SITE / "ranking_updates/current.json")
            self.assertEqual(
                [(r["season"], r["revision"], r["state"]) for r in rows],
                [(2025, "a", "Qualified"), (2026, "b", "Verified unchanged")],
            )


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path
from lab.s81a_capture import encode, scan
from lab.s82_board_capture import capture
from lab.s82_publisher import Tables, CURRENT, stamp
from lab.sources import git_blob


class PublisherCaptureTests(unittest.TestCase):
    def test_rendered_headers_ignore_comments(self):
        t = Tables()
        t.feed(
            "<table><tr>"
            + "".join("<th>" + x + "</th>" for x in CURRENT)
            + "</tr><tr><td>3<!-- -->.5</td></tr></table>"
        )
        self.assertEqual(t.tables, [[list(CURRENT), ["3.5"]]])

    def test_timezone_required(self):
        with self.assertRaises(ValueError):
            stamp("2026-12-05T21:00:00")

    def test_separate_identity_native_terms_and_temporal_state(self):
        prop = dict(
            key="rush_yd", line=-0.5, line_from="PrizePicks", lean="Over", over=1
        )
        b = dict(
            season=2026,
            week=13,
            generated_at="2026-12-05T10:00:00Z",
            games=[dict(id="g", away="GB", home="NO", kickoff="2026-12-06T18:00:00Z")],
            players=[dict(id="p", game_id="g", team="NO", opp="GB", props=[prop])],
        )
        data = encode(b)
        origin = dict(
            board_blob=git_blob(data), season=2026, week=13, revision="a" * 40
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)

            def save(clock):
                receipt = scan(data, origin, clock)
                return capture(data, receipt, path / "public", path / "private")

            first = save("2026-12-05T11:00:00Z")
            self.assertEqual(first, save("2026-12-05T13:00:00Z"))
            final = save("2026-12-06T18:00:00Z")
            self.assertEqual(
                (first["pregame"], final["elapsed"], first["venue_qualified"]),
                (1, 1, 0),
            )
            self.assertEqual(len(list((path / "public").rglob("*.json"))), 2)
            import json

            for p in (path / "private").rglob("private-rows.json"):
                row = json.loads(p.read_bytes())[0]
                self.assertIsNone(row["source_reported_sides"])
                self.assertIsNone(row["source_quote_at"])
            receipt = scan(data, origin, "2026-12-05T20:00:00Z")
            with self.assertRaises(ValueError):
                capture(data + b" ", receipt, path / "public")
            with self.assertRaises(ValueError):
                save("2026-12-05T10:30:00Z")

import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from lab.export import Snapshot, exact_offers
from lab.export_history import (category_pair, event_map, identify,
                                observed_stats, participation, rank, summarize_history, timestamp)
from lab.export_personnel import status_transitions
from lab.sources import PIN, REPO, checked_payload, git_blob, immutable_revision, immutable_write, selected

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "site/data/research"


class SourceInputs(unittest.TestCase):
    def test_known_git_blob_and_allowed_paths(self):
        self.assertEqual(git_blob(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")
        self.assertTrue(selected("output/data/weeks/2026_w05.json"))
        self.assertFalse(selected("output/data/weeks/../secret.json"))
        self.assertFalse(selected("output/data/weeks/2026_w05.json.bak"))
        with self.assertRaises(ValueError):
            immutable_revision("main")
        self.assertEqual(immutable_revision(PIN), PIN)

    def test_atomic_concurrent_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "snapshot"
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(immutable_write, p, value) for value in (b"a", b"b")]
                exceptions = [f.exception() for f in futures]
            self.assertEqual(sum(isinstance(e, ValueError) for e in exceptions), 1)
            immutable_write(p, p.read_bytes())
            with self.assertRaises(ValueError):
                checked_payload(Path(tmp), p.name, git_blob(b"unexpected"))
            self.assertEqual(list(p.parent.iterdir()), [p])

    def test_tampered_sha256_or_snapshot_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / PIN
            root.mkdir()
            (root / "README.md").write_bytes(b"{}")
            record = {"source_repository": REPO, "revision": PIN, "files": [{
                "path": "README.md", "git_blob": git_blob(b"{}"), "sha256": "incorrect", "bytes": 2}]}
            receipt = root / "sources.json"
            receipt.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                Snapshot(tmp, PIN).json("README.md")
            record["revision"] = "unrelated"
            receipt.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, "provenance"):
                Snapshot(tmp, PIN)

    def test_event_identity_and_conflicts(self):
        game = {"id": "7", "away": "LAR", "home": "NYG", "kickoff": "2026-10-11T17:00Z"}
        maps = event_map([game])
        player = {"id": "41", "game_id": "7", "team": "LA", "opp": "NYG",
                  "pos": "RB", "name": "Test", "home": False}
        row = identify(player, maps, 2026, 7)
        self.assertEqual((row["event"], row["team"], row["player_id"]), ("7", "LAR", "41"))
        for bad in ({"game_id": "8"}, {"opp": "NE"}, {"home": True}, {"id": None}):
            with self.assertRaises(ValueError):
                identify(dict(player, **bad), maps, 2026, 7)
        with self.assertRaises(ValueError):
            event_map([game, game])

    def test_native_zeros_combined_stat_and_short_appearance(self):
        st = {"pass_yd": 20, "pass_att": 5, "off_snp": 7, "tm_off_snp": 58, "pass_int": 0}
        self.assertEqual(participation(st), "Positive appearance evidence")
        self.assertEqual(category_pair(st, "pass_int"), (0, 5))
        self.assertEqual(category_pair(st, "pass_td"), (None, 5))
        self.assertEqual(category_pair(st, "pass_yd"), (20, 5))
        self.assertEqual(category_pair(dict(rush_yd=0, rec_yd=0, rec_tgt=1), "rush_rec_yd"), (0, None))
        self.assertEqual(category_pair(dict(pass_att=3, pass_cmp=5), "pass_cmp"), (5, None))
        self.assertEqual(participation({"off_snp": 0}), "Appearance unresolved")
        self.assertEqual(observed_stats({"st": {"_presence": {"original_row": {"stats": st}}, "pass_yd": 245}}), st)
        self.assertEqual(observed_stats({"st": {"_presence": {}, "pass_yd": 245}}), {})

    def test_distinct_exact_offers_and_no_implied_prices(self):
        prop = {"line_from": "sleeper", "line": 42.5, "sleeper": {"line": 42.5}}
        self.assertEqual(exact_offers(prop), {("sleeper", 42.5)})
        self.assertEqual(exact_offers(dict(prop, line_from="dk")), {("sleeper", 42.5), ("dk", 42.5)})
        self.assertEqual(exact_offers({"line_from": "ours", "line": 42.5}), set())
        self.assertEqual(exact_offers({"line_from": "dk", "line": float("nan")}), set())

    def test_status_revisions_are_chronological(self):
        obs = [{"t": "2026-12-01T10:00Z", "status": "Out"}, {"t": "2026-12-01T09:00Z", "status": "Out"},
               {"t": "2026-12-01T09:05Z", "status": "Out"}, {"t": "2026-12-01T11:00Z", "status": "Active"}]
        cutoff = timestamp("2026-12-02T10:00Z")
        self.assertEqual([v for _, v in status_transitions(obs, cutoff)], ["Out", "Active"])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            list(status_transitions(obs + [dict(obs[0], status="Active")], cutoff))
        with self.assertRaisesRegex(ValueError, "later"):
            list(status_transitions(obs, timestamp("2026-11-30T10:00Z")))

    def test_earlier_weeks_only_and_interception_pressure(self):
        game = {"id": "7", "away": "KC", "home": "NYG", "state": "post", "kickoff": "2026-09-10T17:00Z",
                "home_score": 10, "away_score": 7}
        base = {"game_id": "7", "pos": "QB", "name": "Case"}
        rows = [
            dict(base, id="1", team="KC", opp="NYG", st={"off_snp": 7, "pass_att": 5, "pass_int": 1}),
            dict(base, id="2", team="NYG", opp="KC", st={"off_snp": 8, "pass_att": 6, "pass_int": 0}),
        ]
        stored = {}
        n = summarize_history({"KC", "NYG"}, {1: {"games": [game], "players": rows}}, 2026, 2,
                              lambda d, w, r: stored.update({(d, w): r}))
        self.assertEqual(n, 2)
        self.assertTrue(all(r["rank"] is None for r in stored["defense", 1]))
        self.assertTrue(all(r["points_for"] is None for r in stored["offense", 1]))
        pressure = {r["team"]: r for r in stored["defense", 2] if r["category"] == "pass_int"}
        self.assertEqual(pressure["NYG"]["rate_rank"], 1)
        self.assertEqual(pressure["KC"]["allowed_mean"], 0)
        self.assertEqual(pressure["NYG"]["per_opportunity"], 0.2)
        self.assertEqual(sum(x["games"] for x in stored["offense", 2]), 2)
        with self.assertRaisesRegex(ValueError, "Duplicate native"):
            summarize_history({"KC", "NYG"}, {1: {"games": [game], "players": rows + [rows[0]]}},
                              2026, 2, lambda *_: None)

    def test_rank_ties_and_missing(self):
        rows = [{"value": v} for v in [1, None, 1, 3, 2]]
        rank(rows, (), "value", "rank", descending=lambda _: False)
        self.assertEqual([r["rank"] for r in rows], [1, None, 1, 4, 3])


class PublishedContract(unittest.TestCase):
    def test_partition_hashes_schema_and_source_projection(self):
        manifest = json.loads((PUBLIC / "manifest.json").read_bytes())
        forbidden = {"odds", "proj", "inj_timeline", "inj_report", "stats", "long", "short", "line", "over", "under",
                     "_presence", "values", "original_row", "price", "opinion", "league_id", "username"}
        for dataset in manifest["datasets"]:
            self.assertEqual(dataset["row_count"], sum(p["rows"] for p in dataset["partitions"]))
            keys = {c["key"] for c in dataset["columns"]}
            self.assertFalse(keys & forbidden)
            for part in dataset["partitions"]:
                with self.subTest(dataset=dataset["id"], path=part["path"]):
                    payload = (PUBLIC / part["path"]).read_bytes()
                    self.assertEqual(hashlib.sha256(payload).hexdigest(), part["sha256"])
                    rows = json.loads(payload)
                    self.assertEqual(len(rows), part["rows"])
                    self.assertTrue(all(set(r) == keys for r in rows))

    def test_first_published_checkpoint_after_rollover(self):
        manifest = json.loads((PUBLIC / "manifest.json").read_bytes())
        if manifest["revision"] != PIN:
            receipt = json.loads((ROOT / "reports/initial-board-checkpoint.json").read_bytes())
            self.assertEqual(receipt["revision"],PIN)
            if (ROOT / ".git").exists():
                raw = subprocess.check_output(["git","-C",str(ROOT),"show",receipt["lab_commit"]+":site/data/research/manifest.json"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(),receipt["manifest_sha256"])
                manifest = json.loads(raw)
                self.assertEqual(manifest["summary"],receipt["summary"])
            else:
                manifest = receipt
        summary = manifest["summary"]
        self.assertEqual((summary["numerical_forecasts"], summary["current_offers"], summary["retained_player_games"],
                          summary["retained_archived_factors"], summary["qualified_probabilities"]),
                         (1499, 837, 4646, 13649, 0))
        self.assertEqual(summary["missing_archive_weeks"], [1, 2, 3])
        self.assertEqual(summary["archived_ppr_contract_unresolved"], 2193)
        self.assertEqual(manifest["board_blob"], "58414b695b8937d78ff6dcf582da21b23889bb3f")

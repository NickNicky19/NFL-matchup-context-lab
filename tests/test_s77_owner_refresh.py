import base64
from copy import deepcopy
import csv
import gzip
import json
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from lab import rs_source, s77_grade as grade, s77_owner_refresh as owner
from lab.selection_policy import encoded
from lab.sources import git_blob

SOURCE_REV = "28c9d928538eba524aacf3b336e54ad7656ceac0be58c42e0fc914af2aab1ed4"
COMMIT = "a" * 40
NOW = "2026-12-04T03:18:00+00:00"
GAME = "2026_13_BUF_NE"
CAPSULE = "example-private-sentinel"


def baseline():
    return json.loads((grade.ROOT / owner.BASE / SOURCE_REV / "source.json").read_bytes())


def mock_remote(source, *, bad_blob=None):
    body = encoded(source)
    revision = source["revision"]
    pointer = encoded({"revision": revision, "receipt_sha256": grade.hashed(body)})
    prefix = owner.API + "/contents/"
    documents = {f"{owner.BASE}/current.json": pointer,
                 f"{owner.BASE}/{revision}/source.json": body}
    requests = []

    def receive(url, *, maximum, accept=None):
        requests.append(url)
        if url == owner.API + "/git/ref/heads/main":
            raw = encoded({"ref": "refs/heads/main", "object": {"type": "commit", "sha": COMMIT}})
        else:
            if not url.startswith(prefix) or not url.endswith("?ref=" + COMMIT):
                raise AssertionError("Unexpected network destination " + url)
            path = url[len(prefix):].split("?")[0]
            content = documents[path]
            sha = "b" * 40 if path == bad_blob else git_blob(content)
            raw = encoded({"path": path, "type": "file", "encoding": "base64", "size": len(content),
                           "sha": sha, "content": base64.b64encode(content).decode()})
        assert len(raw) <= maximum
        return raw, {"url": url, "http_date": "Fri, 04 Dec 2026 03:18:00 GMT",
                     "http_status": 200, "read_started": NOW, "read_completed": NOW}

    return receive, requests


def sample_packet():
    cases = [{"offer_id": "private-offer", "game": GAME, "team": "BUF", "category": "rec",
              "sides": {"mixed-all": "over", "player-all": "under"}}]
    return cases, {"models": ["mixed-all", "player-all"], "commitment_salt": "01" * 32,
                   "lists": [["mixed-all", "over", 6, [0]]]}


class OwnerRefresh(unittest.TestCase):
    def test_no_matching_final_is_idempotent_and_submits_no_private_values(self):
        receive, requests = mock_remote(baseline())
        issue = {"games": [GAME], "cohort_first_kickoff": "2026-12-06T18:00Z", "case_count": 1}
        with tempfile.TemporaryDirectory() as tmp, patch.object(grade, "unpack", return_value=sample_packet()), \
                patch.object(grade, "binding", return_value=issue):
            path = Path(tmp) / "private.b64"
            path.write_text(CAPSULE)
            out = Path(tmp) / "owner"
            first = owner.local_run(path, out, receive=receive, clock=lambda: NOW)
            again = owner.local_run(path, out, receive=receive, clock=lambda: "2026-12-04T03:20Z")
            self.assertEqual(first["grade_sha256"], again["grade_sha256"])
            self.assertEqual(first["grade_observed_at"], again["grade_observed_at"])
            self.assertEqual((len(requests), first["canonical_final_games"], first["graded_known"]), (6, 179, 0))
            self.assertEqual(first["source_final_games_in_original_scope"], [])
            self.assertEqual(len(list((out / "checks").glob("*.json"))), 2)
            self.assertEqual(len(list((out / "grades").glob("*.json"))), 2)
            for secret in (CAPSULE, "private-offer", str(path)):
                self.assertNotIn(secret, " ".join(requests))
                self.assertNotIn(secret, json.dumps(first))
            self.assertEqual(owner.previous_source(out)["revision"], SOURCE_REV)
            accepted = (out / "last-source.json").read_bytes()
            prior = json.loads((out / "grades/current.json").read_bytes())
            regressed = baseline()
            regressed["events"].pop()
            with self.assertRaisesRegex(ValueError, "disappeared"):
                owner.local_run(path, out, receive=mock_remote(regressed)[0], clock=lambda: NOW)
            self.assertEqual(accepted, (out / "last-source.json").read_bytes())
            self.assertEqual(prior, json.loads((out / "grades/current.json").read_bytes()))

    def test_source_documents_and_asset_metadata_bound_to_one_git_revision(self):
        source = baseline()
        self.assertEqual(owner.resolve(mock_remote(source)[0])[2], source)
        with self.assertRaisesRegex(ValueError, "blob"):
            owner.resolve(mock_remote(source, bad_blob=f"{owner.BASE}/current.json")[0])
        body = encoded(source)
        with self.assertRaisesRegex(ValueError, "canonical public pointer"):
            owner.validate_source({"revision": SOURCE_REV, "receipt_sha256": "0" * 64}, body)
        invalid = deepcopy(source)
        any_name = next(iter(invalid["assets"]))
        invalid["assets"][any_name]["url"] = "https://example.invalid/foreign"
        invalid["revision"] = rs_source.digest([invalid["model"], 2026, invalid["assets"]])
        with self.assertRaisesRegex(ValueError, "publisher path"):
            owner.resolve(mock_remote(invalid)[0])
        invalid = deepcopy(source)
        invalid["events"].append(invalid["events"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            owner.resolve(mock_remote(invalid)[0])

    def test_invalid_capsule_never_opens_a_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.b64"
            path.write_bytes(base64.b64encode(gzip.compress(b"{}")))
            network = Mock(side_effect=AssertionError("No remote read should occur"))
            with self.assertRaisesRegex(ValueError, "capsule"):
                owner.local_run(path, Path(tmp) / "output", receive=network)
            network.assert_not_called()
            self.assertFalse((Path(tmp) / "output").exists())

    def test_release_name_fallback_requires_exact_source_bytes_and_rechecks_cache(self):
        data = b"expected-bytes"
        spec = dict(asset_id=1, bytes=len(data), sha256=grade.hashed(data),
                    url="https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv.gz")
        bad = Mock(return_value=(b"corrupted-body", {}))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaisesRegex(ValueError, "Exact canonical asset unavailable"):
                owner.qualified_assets({"games.csv.gz": spec}, folder, bad)
            self.assertEqual(bad.call_count, 2)
            self.assertFalse((folder / spec["sha256"] / "games.csv.gz").exists())
            ok = Mock(side_effect=[(b"corrupted-body", {}), (data, {"http_status": 200})])
            assets, receipts = owner.qualified_assets({"games.csv.gz": spec}, folder, ok)
            self.assertEqual(ok.call_args_list[1].args[0], spec["url"])
            self.assertEqual(assets["games.csv.gz"][1].read_bytes(), data)
            self.assertEqual(receipts[0]["http_status"], 200)
            no_network = Mock(side_effect=AssertionError())
            owner.qualified_assets({"games.csv.gz": spec}, folder, no_network)
            no_network.assert_not_called()
            assets["games.csv.gz"][1].write_bytes(b"corrupted")
            with self.assertRaisesRegex(ValueError, "Release has changed"):
                owner.qualified_assets({"games.csv.gz": spec}, folder, no_network)

    def test_final_intersection_requires_reconciled_canonical_events_before_grading(self):
        source = baseline()
        source["events"].append(GAME)
        receive, _ = mock_remote(source)
        issue = {"games": [GAME], "cohort_first_kickoff": "2026-12-06T18:00Z", "case_count": 1}
        with tempfile.TemporaryDirectory() as tmp, patch.object(grade, "unpack", return_value=sample_packet()), \
                patch.object(grade, "binding", return_value=issue), \
                patch.object(owner, "qualified_assets", return_value=({}, [])) as assets, \
                patch.object(rs_source, "prepare", return_value={"events": {}}) as reopen, \
                patch.object(grade, "hosted") as grader:
            out = Path(tmp) / "owner"
            path = Path(tmp) / "private.b64"
            path.write_text(CAPSULE)
            with self.assertRaisesRegex(ValueError, "finals disagree"):
                owner.local_run(path, out, receive=receive, clock=lambda: "2026-12-07T06:00Z")
            assets.assert_called_once()
            self.assertEqual(set(assets.call_args.args[0]), set(rs_source.NAMES))
            reopen.assert_called_once()
            grader.assert_not_called()
            self.assertFalse((out / "last-source.json").exists())
            self.assertFalse((out / "grades/current.json").exists())

    def test_owner_grade_promotes_certified_credits_to_the_original_statistical_target(self):
        clock = "2026-12-07T06:00:00Z"
        kickoff = "2026-12-06T21:25:00Z"
        schedule = dict(game_id=GAME, game_type="REG", season=2026, week=13, home_team="NE",
                        away_team="BUF", espn="42", gameday="2026-12-06", gametime="16:25")
        csv_file = io.StringIO(newline="")
        name = rs_source.src.SCHEDULE
        writer = csv.DictWriter(csv_file, fieldnames=rs_source.src.LOCK[name]["fields"])
        writer.writeheader()
        writer.writerow(schedule)
        source = baseline()
        source["events"] = [GAME]
        by_url = {}
        for key, spec in source["assets"].items():
            content = gzip.compress(csv_file.getvalue().encode(), mtime=0) if key == name else key.encode()
            spec.update(bytes=len(content), sha256=grade.hashed(content))
            org = "nflverse-pbp" if key == rs_source.CREDIT else "nflverse-data"
            by_url[f"https://api.github.com/repos/nflverse/{org}/releases/assets/{spec['asset_id']}"] = content
        source["revision"] = rs_source.digest([source["model"], 2026, source["assets"]])
        public, _ = mock_remote(source)

        def receive(url, **kwargs):
            if url in by_url:
                return by_url[url], {"url": url, "http_status": 200}
            return public(url, **kwargs)

        cases, packet = sample_packet()
        cases[0].update(event="42", kickoff=kickoff, gsis="g1", player="s1", opponent="NE",
                        role="WR", line=1.5)
        issue = {"games": [GAME], "cohort_first_kickoff": kickoff, "case_count": 1}
        all_periods = {x: {} for x in ("Q1", "Q2", "Q3", "Q4", "FULL")}
        data = {"events": {GAME: schedule}, "period_team_games": [
            dict(event=GAME, week=13, team=t, opponent=o, qualified={"rec": True}, periods=all_periods)
            for t, o in (("BUF", "NE"), ("NE", "BUF"))],
                "period_player_games": [dict(event=GAME, week=13, team="BUF", opponent="NE",
                                             gsis_id="g1", position="WR", appearance="Positive offensive participation",
                                             periods={"FULL": {"rec": 2}})]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(grade, "unpack", return_value=(cases, packet)), \
                patch.object(grade, "binding", return_value=issue), patch.object(rs_source, "prepare", return_value=data), \
                patch("lab.rs_period_ranks_roles.correct_roles", side_effect=lambda data, **kwargs: data):
            out = Path(tmp) / "owner"
            path = Path(tmp) / "private.b64"
            path.write_text(CAPSULE)
            result = owner.local_run(path, out, receive=receive, clock=lambda: clock)
            self.assertEqual((result["graded_known"], result["source_final_games_in_original_scope"]), (1, [GAME]))
            self.assertEqual(len(result["statistic_asset_intake"]), len(rs_source.NAMES))
            body = (out / "grades" / (result["grade_sha256"] + ".json")).read_bytes()
            self.assertEqual(grade.hashed(body), result["grade_sha256"])
            current = json.loads(body)
            self.assertEqual(current["ordered_lists"][0]["win"], 1)
            self.assertEqual(current["venue_settlements_verified"], 0)
            self.assertNotIn("private-offer", body.decode())

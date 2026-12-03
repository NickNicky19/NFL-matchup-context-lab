import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from lab import origin_audit as audit
from lab import sources


ISSUED = "2026-12-02T12:00:00Z"
CUTOFF = "2026-12-02T11:59:00Z"
COMMITTED = "2026-12-02T12:00:02Z"
RUN = "2026-12-02T12:00:20Z"
OBSERVED = "2026-12-02T12:05:00.500000Z"
ANCHOR = "2026-12-02T12:06:00Z"
KICKOFF = "2026-12-03T18:00:00Z"
NOW = "2026-12-04T12:00:00Z"
MODEL = "sleeper-matchup-classic-verified-history-v3"


def git(path, *args, at=COMMITTED):
    env = dict(os.environ, GIT_AUTHOR_DATE=at, GIT_COMMITTER_DATE=at)
    return subprocess.check_output(["git", "-C", str(path), "-c", "user.name=Unit Tester",
        "-c", "user.email=tests@example.invalid", *args], env=env, stderr=subprocess.DEVNULL)


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(audit.encode(value))


def make_board():
    return {"season":2026, "week":13, "generated_at":ISSUED,
            "execution_model":{"model":MODEL}, "history_admission":{"forecast_cutoff_utc":CUTOFF},
            "games":[{"id":"100", "home":"NYG", "away":"SF", "kickoff":KICKOFF,
                      "state":"pre", "completed":False, "reference_model":MODEL}],
            "players":[{"id":"23", "name":"Player", "team":"NYG", "opp":"SF", "pos":"QB",
                        "home":True, "reference_model":MODEL, "game_id":"100", "props":[
                             {"key":"pass_yd","adj":224.0,"mf":1.04},{"key":"pass_int","adj":0,"mf":1.0},
                             {"key":"rush_yd","adj":None},{"key":"anytime_td","adj":0.5},
                             {"key":"fpts","adj":11.2}]}]}


class OriginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name)
        self.root, self.store, self.upstream = path/"lab",path/"cache",path/"source"
        self.root.mkdir()
        self.upstream.mkdir()
        for directory in (self.root,self.upstream):
            git(directory,"init","-q")
        self.board = make_board()
        self.publish_source(self.board)
        self.capture(OBSERVED)

    def publish_source(self, board):
        """Use native Git to build the independent tree expected by the validator."""
        dump(self.upstream/sources.BOARD_PATH,board)
        (self.upstream/"output"/"data-name.txt").write_text("directory collation fixture\n")
        git(self.upstream,"add",".")
        git(self.upstream,"commit","--allow-empty","-qm","Publish source board")
        self.revision = git(self.upstream,"rev-parse","HEAD").decode().strip()
        self.cache = self.store/self.revision
        self.body = (self.upstream/sources.BOARD_PATH).read_bytes()
        tree_id = git(self.upstream,"rev-parse","HEAD^{tree}").decode().strip()
        self.archive = self.root/"releases"/"2026"/"w13"/self.revision
        entries = []
        for line in git(self.upstream,"ls-tree","-rtl","HEAD").decode().splitlines():
            attrs, path = line.split("\t")
            mode, kind, oid, size = attrs.split()
            entry = {"path":path,"mode":mode,"type":kind,"sha":oid}
            if size != "-":
                entry["size"] = int(size)
            entries.append(entry)
        self.tree_file = self.cache/f"tree-{tree_id}.json"
        dump(self.tree_file,{"sha":tree_id,"truncated":False,"tree":entries})
        dump(self.cache/"commit.json",{"revision":self.revision,"tree":tree_id,"committed_at":COMMITTED})
        dump(self.cache/sources.BOARD_PATH,board)
        self.source_desc = {"path":sources.BOARD_PATH, "git_blob":sources.git_blob(self.body),
                            "sha256":audit.sha(self.body), "bytes":len(self.body)}
        self.proof = {"revision":self.revision, "git_tree":tree_id,
                      "source_repository":sources.REPO, "files":[self.source_desc]}
        self.producer = {"source_revision":self.revision,"source_commit_at":COMMITTED,"upstream_run_at":RUN}
        self.url = f"https://github.com/{sources.REPO}/blob/{self.revision}/{sources.BOARD_PATH}"

    def capture(self, observed, kickoff=KICKOFF):
        scope = audit.OBSERVED if audit.clock(observed)<audit.clock(kickoff) else "LATE"
        self.origin = {"schema_version":"lab-observed-point-v1", "season":2026, "week":13,
                       "revision":self.revision, "board_blob":self.source_desc["git_blob"], "source_url":self.url,
                       "issued_at":ISSUED,"first_captured_at":observed,"model":MODEL,"columns":audit.COLUMNS,
                       "points":[["100","23","pass_int",0,kickoff,scope],["100","23","pass_yd",224.0,kickoff,scope]]}
        self.manifest = {"revision":self.revision,"source_tree":self.proof["git_tree"],"season":2026,"week":13,
                         "board_blob":self.source_desc["git_blob"],"source_url":self.url,"as_of":ISSUED,
                         "summary":{"numerical_forecasts":2,"forecast_cutoff_utc":CUTOFF}}
        self.status = {"state":"Current", "checked_at":observed, "source_revision":self.revision, "issued_at":ISSUED}
        self.write_archive()

    def write_archive(self):
        for name,value in (("origin",self.origin),("sources",self.proof),("producer",self.producer)):
            dump(self.archive/(name+".json"),value)
        dump(self.root/"site/data/research/manifest.json",self.manifest)
        dump(self.root/"site/data/status.json",self.status)

    def persist(self, at=ANCHOR):
        git(self.root,"add",".")
        git(self.root,"commit","-qm","Persist evidence",at=at)
        return git(self.root,"rev-parse","HEAD").decode().strip()

    def replay(self):
        return audit.validate_archive(self.archive,root=self.root,cache_root=self.store,checked_at=NOW,fetch=False)

    def provisional(self, origin=None, **updates):
        args = dict(board_bytes=self.body,producer=self.producer,proof=self.proof,archive=self.archive,
                    checked_at=self.origin["first_captured_at"],cache_root=self.store)
        args.update(updates)
        return audit.validate_new_origin(origin or self.origin,**args)

    def test_origin_and_view_are_separate_before_and_after_first_git_commit(self):
        before = (self.archive/"origin.json").read_bytes()
        view,pending = self.provisional()
        self.assertIsNone(pending["first_lab_persistence"])
        self.assertEqual(pending["grading_scopes"],{audit.HELD:2})
        self.assertEqual(view["points"][0][3],0)
        first = self.persist()
        view,confirmed = self.replay()
        self.assertEqual(confirmed["grading_scopes"],{audit.OBSERVED:2})
        self.assertEqual(view,self.origin)
        self.assertEqual(confirmed["point_count"],2)
        self.assertEqual(confirmed["first_lab_persistence"]["commit"],first)
        self.assertEqual(confirmed["first_lab_persistence"]["origin_sha256"],audit.sha(before))
        self.assertEqual(confirmed["forecast_cutoff"],CUTOFF)
        self.assertEqual(audit.persisted_archives(self.root),[self.archive])
        self.assertEqual((view,confirmed),self.replay())
        self.assertEqual(before,(self.archive/"origin.json").read_bytes())

    def test_original_points_are_a_complete_exact_ordered_cohort(self):
        attacks = []
        for i,bad in enumerate(["101","24","rush_yd",15,"2026-12-06T18:00:00Z","LATE"]):
            changed = copy.deepcopy(self.origin)
            changed["points"][0][i]=bad
            attacks.append(changed)
        for points in ([],list(reversed(self.origin["points"])),self.origin["points"]*2,
                       [self.origin["points"][0]], [["100","23","pass_int",False,KICKOFF,audit.OBSERVED],self.origin["points"][1]]):
            attacks.append(dict(self.origin,points=points))
        for target in attacks:
            with self.subTest(points=target["points"]), self.assertRaises(ValueError):
                self.provisional(target)

    def test_source_timestamp_model_season_and_revision_cannot_be_relabelled(self):
        for field,value in (("source_url","https://example.invalid"),("board_blob","f"*40),
                            ("model","other"),("season",2025),("week",12),("issued_at",CUTOFF),
                            ("revision","e"*40),("first_captured_at",CUTOFF),
                            ("schema_version","v2"),("columns",audit.COLUMNS[:-1])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.provisional(dict(self.origin,**{field:value}))
        with self.assertRaises(ValueError):
            self.provisional(archive=self.root/"releases/2026/w12"/self.revision)
        with self.assertRaises(ValueError):
            self.provisional(checked_at=NOW)

    def test_reject_native_category_model_identity_or_game_state_conflict(self):
        for change in ("mixed player model","mixed event model","not pregame","unknown completion",
                       "duplicate event","duplicate player","substituted role/game side","bad player",
                       "invalid category","duplicate category","boolean","string","null factor"):
            board = copy.deepcopy(self.board)
            player,game = board["players"][0],board["games"][0]
            if change=="mixed player model": player["reference_model"]="different"
            if change=="mixed event model": game["reference_model"]="different"
            if change=="not pregame": game["state"]="in"
            if change=="unknown completion": game["completed"]=None
            if change=="duplicate event": board["games"].append(dict(game))
            if change=="duplicate player": board["players"].append(dict(player))
            if change=="substituted role/game side": player["opp"]="DAL"
            if change=="bad player": player["id"]=True
            if change=="invalid category": player["props"][0]["key"]="fantasy_points"
            if change=="duplicate category": player["props"][1]["key"]="pass_yd"
            if change=="boolean": player["props"][0]["adj"]=True
            if change=="string": player["props"][0]["adj"]="224.0"
            if change=="null factor": player["props"][0]["mf"]=None
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.canonical_points(board,audit.clock(OBSERVED))

    def test_no_reconstructed_scope_if_first_git_write_is_late(self):
        self.persist(at=KICKOFF)
        view,receipt = self.replay()
        self.assertEqual(receipt["recorded_scopes"],{audit.OBSERVED:2})
        self.assertEqual(receipt["grading_scopes"],{audit.HELD:2})
        self.assertNotEqual(view["points"],self.origin["points"])

    def test_capture_at_kickoff_is_late(self):
        self.capture(KICKOFF)
        self.persist(at=KICKOFF)
        view,receipt = self.replay()
        self.assertEqual(receipt["grading_scopes"],{"LATE":2})
        self.assertEqual(view,self.origin)

    def test_git_second_precision_is_conservative(self):
        board = copy.deepcopy(self.board)
        k = "2026-12-02T12:05:00.900000Z"
        board["games"][0]["kickoff"]=k
        self.publish_source(board)
        self.capture(OBSERVED,k)
        self.persist(at="2026-12-02T12:05:00Z")
        self.assertEqual(self.replay()[1]["grading_scopes"],{audit.HELD:2})

    def test_forged_or_missing_cutoff_capture_and_manifest_fail_closed(self):
        for field,value in (("forecast_cutoff_utc",None),("forecast_cutoff_utc",KICKOFF),("numerical_forecasts",1)):
            old = self.manifest["summary"][field]
            self.manifest["summary"][field]=value
            # Each forged manifest is part of this independently-created first commit.
            self.write_archive()
            self.persist()
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.replay()
            git(self.root,"update-ref","-d","HEAD")
            self.manifest["summary"][field]=old
        self.status["checked_at"]=CUTOFF
        self.write_archive()
        self.persist()
        with self.assertRaisesRegex(ValueError,"capture lacks"):
            self.replay()

    def test_pre_source_and_future_cutoff_or_run_do_not_qualify(self):
        for field,value in (("source_commit_at",CUTOFF),("upstream_run_at",NOW),("upstream_run_at",ISSUED)):
            with self.subTest(field=field),self.assertRaises(ValueError):
                self.provisional(producer=dict(self.producer,**{field:value}))
        board = copy.deepcopy(self.board)
        board["history_admission"]["forecast_cutoff_utc"]=KICKOFF
        self.publish_source(board)
        self.capture(OBSERVED)
        with self.assertRaisesRegex(ValueError,"cutoff"):
            self.provisional()
        self.persist(at=ISSUED)
        with self.assertRaises(ValueError):
            self.replay()

    def test_double_bound_board_and_git_tree(self):
        self.persist()
        board_file=self.cache/sources.BOARD_PATH
        board_file.write_bytes(self.body+b" ")
        with self.assertRaisesRegex(ValueError,"bytes disagree"):
            self.replay()
        board_file.unlink()
        with self.assertRaises(FileNotFoundError):
            self.replay()
        board_file.write_bytes(self.body)
        tree=json.loads(self.tree_file.read_bytes())
        next(e for e in tree["tree"] if e["path"]=="output/data-name.txt")["sha"]="0"*40
        dump(self.tree_file,tree)
        with self.assertRaisesRegex(ValueError,"Git hash"):
            self.replay()

    def test_source_proof_bytes_committer_and_tree_identity(self):
        self.persist()
        for key,value in (("tree","a"*40),("revision","b"*40),("committed_at",ISSUED)):
            path=self.cache/"commit.json"
            old=path.read_bytes()
            dump(path,dict(json.loads(old),**{key:value}))
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.replay()
            path.write_bytes(old)
        for key,value in (("sha256","a"*64),("bytes",678),("git_blob","b"*40)):
            proof = dict(self.proof,files=[dict(self.source_desc,**{key:value})])
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.provisional(proof=proof)
        with self.assertRaises(ValueError):
            self.provisional(proof=dict(self.proof,files=self.proof["files"]*2))
        with self.assertRaises(ValueError):
            self.provisional(proof=dict(self.proof,source_repository="other/repo"))

    def test_archived_original_and_sidecars_are_byte_immutable_in_worktree(self):
        dump(self.archive/"factor_input.json",None)
        self.persist()
        for filename in ("origin.json","sources.json","producer.json","factor_input.json"):
            path=self.archive/filename
            before=path.read_bytes()
            path.write_bytes(before+b"\n")
            with self.subTest(filename=filename),self.assertRaisesRegex(ValueError,"first Git persistence"):
                self.replay()
            path.write_bytes(before)
        (self.archive/"origin.json").unlink()
        with self.assertRaises(ValueError):
            audit.persisted_archives(self.root)

    def test_revert_does_not_hide_intervening_persisted_mutation(self):
        self.persist()
        file=self.archive/"origin.json"
        original=file.read_bytes()
        file.write_bytes(original+b" ")
        self.persist()
        file.write_bytes(original)
        self.persist()
        with self.assertRaisesRegex(ValueError,"changed after first persistence"):
            self.replay()

    def test_first_status_history_can_corroborate_first_capture(self):
        self.status=dict(self.status,checked_at=ANCHOR,history=[dict(self.status)])
        self.write_archive()
        self.persist()
        self.assertEqual(self.replay()[1]["point_count"],2)

    def test_new_release_cannot_change_prior_origin_evidence_or_values(self):
        first = self.persist()
        prior_archive = self.archive
        prior = self.replay()
        board = copy.deepcopy(self.board)
        board["players"][0]["props"][0]["adj"]=740.5
        self.publish_source(board)
        self.capture("2026-12-02T13:00:00Z")
        self.origin["points"][1][3]=740.5
        self.write_archive()
        self.persist(at="2026-12-02T13:02:00Z")
        revised = self.replay()
        self.assertEqual(revised[0]["points"][1][3],740.5)
        untouched = audit.validate_archive(prior_archive,root=self.root,cache_root=self.store,checked_at=NOW,fetch=False)
        self.assertEqual(untouched,prior)
        self.assertEqual(untouched[0]["points"][1][3],224.0)
        self.assertEqual(untouched[1]["first_lab_persistence"]["commit"],first)
        self.assertEqual(set(audit.persisted_archives(self.root)),{self.archive,prior_archive})

    def test_genuine_missing_source_cutoff_retains_unknown(self):
        board = copy.deepcopy(self.board)
        del board["history_admission"]
        self.publish_source(board)
        self.capture(OBSERVED)
        del self.manifest["summary"]["forecast_cutoff_utc"]
        self.write_archive()
        self.persist()
        self.assertIsNone(self.replay()[1]["forecast_cutoff"])

    def test_shallow_checkout_refuses_to_infer_first_persistence(self):
        self.persist()
        shallow = self.root.parent/"partial"
        git(self.root,"clone","--depth","1",self.root.as_uri(),str(shallow))
        with self.assertRaisesRegex(ValueError,"Full Lab Git history"):
            audit.persisted_archives(shallow)

    def test_duplicate_json_keys_and_nonfinite_raw_numbers(self):
        for payload in (b'{"generated_at":"x","generated_at":"y"}',b'{"value":NaN}',b'{"value":-Infinity}'):
            with self.subTest(payload=payload),self.assertRaises(ValueError):
                audit.parse(payload)

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import unittest

from lab import context_snapshot as cs
from lab.context_audit import perturb_week, ranking_views
from lab.evaluate import instant


EDITION = "2026-12-02T12:00:00Z"
REPORT = "2026-12-01T15:23:00Z"
AVAILABLE = "2026-12-02T12:01:00Z"
COLLECTED = "2026-12-02T12:03:00Z"
PERSISTED = "2026-12-02T12:04:00Z"
EARLY = "2026-12-02T11:59:59Z"
LATER = "2026-12-02T12:05:00Z"
KICKOFF = "2026-12-03T19:00:00Z"
REVISION = "e"*40


def boards():
    board={"season":2026,"week":13,"generated_at":EDITION,
           "games":[{"id":"100","home":"NYG","away":"SF","kickoff":KICKOFF}],
           "players":[{"id":"42","team":"NYG","opp":"SF","name":"A","game_id":"100","pos":"QB",
                       "inj_report":{"date":REPORT,"status":"Questionable"}}]}
    depth={"season":2026,"week":13,"generated_at":EDITION,
           "teams":{"NYG":{"depth":[{"kind":"offense","formation":"base","rows":[
                   {"slot":"QB","players":[{"id":"42"},{"id":"77"}]}]}]},
                    "SF":{"depth":[{"kind":"defense","formation":"base","rows":[
                   {"slot":"DB","players":[{"id":"42"}]}]}]}}}
    return board,depth


def packet():
    start="2026-12-02T12:01:00Z"
    return {"season":2026,"week":13,"completed_at":COLLECTED,
            "sources":[{"sha256":"a"*64,"captured_at":start},{"sha256":"b"*64,"captured_at":start}],
            "events":[{"event":"100","status":"ELIGIBLE_CONTEXT","cutoff":"2026-12-02T12:02:00Z",
                       "fields":{"game_id":"100","kickoff_utc":KICKOFF,"home_team":"NYG","away_team":"SF",
                                 "season":2026,"week":13},
                       "source_hashes":{"hourly":"a"*64,"points":"b"*64},
                       "period_spec":{"valid_until_utc":"2026-12-03T23:00:00Z","max_forecast_age_seconds":21600},
                       "weather":{"periods":[{"temperature":0}],"full_window_covered":True,
                                  "forecast_updated_at":EDITION,"hourly_source_sha256":"a"*64,
                                  "points_source_sha256":"b"*64}}]}


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.board,self.depth=boards()
        self.target=cs.events_for(self.board)["100"]
        self.facts=cs.board_context(self.board,self.depth,revision=REVISION,available=AVAILABLE,
                                    first_captured=COLLECTED,first_persisted=PERSISTED)
        self.weather=cs.area_forecasts(packet(),revision="c"*64,first_persisted=PERSISTED)[0]
        self.facts.append(self.weather)

    def snapshot(self,rows=None,at=LATER,target=None):
        return cs.context_as_of(self.facts if rows is None else rows,target or self.target,cutoff=at,issued=at)

    def test_original_window_and_later_window(self):
        self.assertEqual(self.snapshot(at=EARLY),{})
        result=self.snapshot()
        self.assertEqual(len(result),3)
        self.assertEqual(result[("100","pregame_injury_report","NYG","42")],"Questionable")
        self.assertEqual(result[("100","forecast_weather","area_hourly")],[{"temperature":0}])
        self.assertEqual({v for k,v in result.items() if k[1]=="pregame_roster"},{"42"})

    def test_facts_have_exclusive_fully_bound_target_event_and_no_named_roster_join(self):
        for field,value in (("event","101"),("season",2025),("week",12),("home","NYJ"),("away","SEA"),
                            ("kickoff","2026-12-03T18:00:00Z")):
            with self.subTest(field=field):
                self.assertEqual(self.snapshot(target=replace(self.target,**{field:value})),{})
        equivalent = replace(self.target,kickoff="2026-12-03T14:00:00-05:00")
        self.assertEqual(self.snapshot(target=equivalent),self.snapshot())
        self.assertFalse(any("SF" in key for key in self.snapshot()))
        self.assertFalse(any(value=="77" for value in self.snapshot().values()))

    def test_each_unknown_or_late_clock_excluded_and_later_snapshot_cannot_change_prior(self):
        old=self.facts[0]
        prior=self.snapshot()
        for attr in ("observed_at","updated_at","available_at","collected_at","persisted_at"):
            for value in (None,"2026-12-03T12:03:00Z"):
                poisoned=replace(old,evidence=replace(old.evidence,**{attr:value,"value":"Out"}))
                with self.subTest(attr=attr,value=value):
                    self.assertEqual(self.snapshot([*reversed(self.facts),poisoned]),prior)
                    self.assertEqual(self.snapshot([poisoned]),{})
        unfrozen=replace(old,evidence=replace(old.evidence,revision="latest",value="Out"))
        self.assertEqual(self.snapshot([unfrozen]),{})
        self.assertEqual(self.snapshot(at=KICKOFF),{})

    def test_fresh_eligible_status_replaces_old_and_conflict_fails(self):
        old=self.facts[0]
        new=replace(old,evidence=replace(old.evidence,value="Out",revision="a"*40,updated_at=AVAILABLE))
        self.assertEqual(self.snapshot([new,old])[old.evidence.key],"Out")
        conflict=replace(old,evidence=replace(old.evidence,value="Out"))
        with self.assertRaisesRegex(ValueError,"conflicting eligible"):
            self.snapshot([old,conflict])

    def test_forecast_source_age_and_unknown_weather_are_checked_at_forecast_use(self):
        expiry=(instant(EDITION)+timedelta(hours=6)).isoformat()
        later=(instant(expiry)+timedelta(microseconds=1)).isoformat()
        self.assertEqual(len(self.snapshot([self.weather],at=expiry)),1)
        self.assertEqual(self.snapshot([self.weather],at=later),{})
        self.assertEqual(self.snapshot([replace(self.weather,evidence=replace(
            self.weather.evidence,updated_at=None))]),{})
        self.assertFalse(any("roof" in key for key in self.snapshot()))
        wrong=packet()
        wrong["events"][0]["weather"]["full_window_covered"]=False
        self.assertEqual(cs.area_forecasts(wrong,revision="c"*64,first_persisted=PERSISTED),[])

    def test_malformed_packet_and_mixed_depth_board_fail(self):
        for edit in ("source","event","cutoff","window","duplicate"):
            obj=packet()
            row=obj["events"][0]
            if edit=="source": row["weather"]["hourly_source_sha256"]="1"*64
            if edit=="event": row["fields"]["game_id"]="101"
            if edit=="cutoff": row["cutoff"]=EARLY
            if edit=="window": row["period_spec"]["valid_until_utc"]=KICKOFF
            if edit=="duplicate": obj["events"].append(deepcopy(row))
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                cs.area_forecasts(obj,revision="c"*64,first_persisted=PERSISTED)
        self.depth["generated_at"]=AVAILABLE
        with self.assertRaises(ValueError):
            cs.board_context(self.board,self.depth,revision=REVISION,available=AVAILABLE,
                             first_captured=COLLECTED,first_persisted=PERSISTED)

    def test_later_roster_membership_without_prior_stamps_remains_unknown(self):
        self.board["players"][0]["inj_report"]["date"]=None
        rows=cs.board_context(self.board,self.depth,revision=REVISION,available=AVAILABLE,
                              first_captured=COLLECTED,first_persisted=None)
        self.assertEqual(self.snapshot(rows),{})

    def test_raw_focal_week_mutation_changes_next_week_and_preserves_earlier_ranks(self):
        weeks={}
        for w in range(1,6):
            event={"id":str(100+w),"home":"NYG","away":"SF","kickoff":KICKOFF,
                   "home_score":12+w,"away_score":18-w,"state":"post"}
            player={"id":"42","game_id":str(100+w),"team":"NYG","opp":"SF","name":"A","pos":"QB",
                    "st":{"gp":1,"off_snp":20,"pass_att":10,"pass_yd":200,"pass_int":0}}
            weeks[w]={"season":2026,"week":w,"games":[event],"players":[player]}
        def render(changes):
            return ranking_views({"NYG","SF"},weeks|changes,2026,6)
        before=render({})
        future=render({w:perturb_week(weeks[w],w) for w in (4,5)})
        self.assertTrue(all(before[w,k]==future[w,k] for w in range(1,5) for k in ("offense","defense")))
        self.assertTrue(all(before[5,k]!=future[5,k] for k in ("offense","defense")))

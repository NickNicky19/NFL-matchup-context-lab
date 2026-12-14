"""Offline acceptance checks for published context and ablation boundaries."""
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from lab.environment import PACKET_SHA, PUBLIC_WEATHER
from lab.environment_analysis import contrast, station_context, workload
from lab.environment_db import SCHEMA, start_utc, team_binding
from lab.environment_io import REGISTRY, encoded, get, obtain, sealed, verify
from lab.environment_refresh import cached_observations, capture_health, forecast_rows_live, publish, window_state
from lab.environment_weather import UnmappedVenue, Venues, bind, capture_key, clock, faa_center, km_between
from lab.release import validate_pack


class HistoricalResearch(unittest.TestCase):
    def test_weather_intake_uses_github_identity_only_for_github_api(self):
        with patch.dict("os.environ", {"GITHUB_TOKEN": "test-identity"}):
            with patch("lab.sources.urlopen", return_value=io.BytesIO(b"schedule")) as service:
                self.assertEqual(get("https://api.github.com/repos/nflverse/nfldata/git/ref/heads/master"), b"schedule")
                request = service.call_args.args[0]
                self.assertEqual(request.unredirected_hdrs["Authorization"], "Bearer test-identity")
                self.assertNotIn("Authorization", request.headers)
            for url in ("https://api.weather.gov/points/40,-74", "https://site.api.espn.com/sports"):
                with patch("lab.environment_io.urlopen", return_value=io.BytesIO(b"public")) as service:
                    self.assertEqual(get(url), b"public")
                    self.assertIsNone(service.call_args.args[0].get_header("Authorization"))

    def test_immutability_and_rejected_source_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)/"source"
            raw = b"original"
            spec = {"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
            sealed(dest,raw)
            sealed(dest,raw)
            self.assertEqual(obtain(dest,spec),raw)
            with self.assertRaisesRegex(ValueError,"collision"):
                sealed(dest,b"revised")
            with self.assertRaisesRegex(ValueError,"SHA-256"):
                verify(b"revision",spec)

    def test_crosswalk_requires_both_teams_and_preserves_relocation(self):
        g = {"away_team":"OAK","home_team":"LA"}
        self.assertEqual(team_binding(g,"LV","LAR"),("OAK","LA"))
        self.assertIsNone(team_binding(g,"LV","LAC"))
        self.assertIsNone(team_binding(g,"LV","OAK"))

    def test_schedule_daylight_saving_from_eastern(self):
        self.assertTrue(start_utc({"gameday":"2026-10-25","gametime":"13:00"}).endswith("17:00:00+00:00"))
        self.assertTrue(start_utc({"gameday":"2026-11-01","gametime":"13:00"}).endswith("18:00:00+00:00"))

    def test_shared_stadium_same_point_and_alias_ambiguity(self):
        sc = [{"stadium_id":"A","stadium":"New field"},{"stadium_id":"A","stadium":"Old field"}]
        coords = [dict(StadiumName="Old field",Latitude="41",Longitude="-80")]*2
        self.assertEqual(Venues(sc,coords).match("A","New field","New field")[:2],(41,-80))
        sc.append({"stadium_id":"B","stadium":"Old field"})
        with self.assertRaisesRegex(ValueError,"unique"):
            Venues(sc,coords).match("A","New field","New field")

    def test_neutral_binding_cannot_disagree(self):
        game=dict(id="E1",home="NYG",away="SF",kickoff="2026-12-06T18:00Z",venue="MetLife Stadium")
        schedule=dict(home_team="NYG",away_team="SF",week="13",season="2026",espn="E1",location="Neutral")
        board=dict(season=2026,week=13)
        comps=[dict(homeAway=side,team=dict(abbreviation=game[side])) for side in ("home","away")]
        event=dict(id="E1",date=game["kickoff"],competitors=comps,neutralSite=False)
        row=dict(id="E1",season=dict(year=2026,type=2),week=dict(number=13),competitions=[event])
        with self.assertRaisesRegex(ValueError,"Neutral-site"):
            bind(board,game,schedule,row)

    def test_airport_reports_do_not_leak_later_observations(self):
        game=dict(game_type="REG",season="2026",week="6",stadium_id="NYC01",stadium="MetLife Stadium",
                  espn="E1",gameday="2026-10-18",gametime="13:00",home_team="NYG",away_team="NO",temp="",wind="")
        obs = dict(station="TEB",lat="40.8590",lon="-74.0562",tmpf="62",feel="62",relh="55",
                   sknt="0",gust="M",drct="0",p01i="T",valid="2026-10-18 16:51")
        rows=station_context([game],[obs,dict(obs,valid="2026-10-18 17:51",tmpf="90")],(40.8135,-74.0744))
        self.assertEqual(rows[0]["temperature_f"],62)
        self.assertEqual(rows[0]["wind_knots"],0)
        self.assertIsNone(rows[0]["gust_knots"])
        self.assertEqual(rows[0]["precip_state"],"Trace")
        self.assertIsNone(rows[0]["precip_in_previous_hour"])

    def test_constant_season_block_contrast(self):
        groups={s:[[1,3],[1]] for s in [2016,2017,2018]}
        r=contrast(range(2016,2019),"x","yards",groups,2,"test","events")
        self.assertEqual((r["difference"],r["upper_95"],r["lower_95"]),(1,1,1))
        self.assertEqual((r["sample_a"],r["sample_b"]),(6,3))

    def test_low_volume_and_missing_denominators(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        db.executescript(SCHEMA)
        db.execute("INSERT INTO games(game_id,season) VALUES('g',2026)")
        for n,(yds,atts) in enumerate([(20,5),(None,None),(0,0),(None,4)]):
            sid=str(n)
            db.execute("INSERT INTO athletes VALUES(?)",(sid,))
            db.execute("INSERT INTO player_game(game_id,gsis_id,position,passing_yards,attempts,source_row) VALUES('g',?,'QB',?,?,?)",
                       (sid,yds,atts,n))
        passing=next(r for r in workload(db) if r["category"]=="Passing yards")
        self.assertEqual([passing[k] for k in ("eligible","incomplete","zero_volume","per_opportunity")],[1,2,1,4])
        self.assertEqual(passing["production"],20)

    def test_sparse_scoreboard_rows_remain_visible(self):
        packet=dict(season=2026,week=15,events=[{"event":"foreign","status":"Unsupported"}],sources=[])
        self.assertEqual(forecast_rows_live(packet)[0]["event"],"foreign")
        board={"games":[dict(kickoff="2026-10-01T01:00Z"),dict(kickoff="2026-10-01T00:00Z")]}
        self.assertEqual(window_state(board,clock("2026-10-01T00:00Z")),1)

    def test_loss_of_source_preserves_existing_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"site/data/weather_live"
            row={"season":2026,"week":13,"event":"E","status":"Experimental"}
            s={"attempted_at":"2026-12-02T22:29:45Z","status":"Current"}
            publish(out,{},[row],s)
            before=(out/"forecasts.json").read_bytes()
            old=validate_pack(out/"index.json")
            publish(out,old,None,dict(s,status="Degraded"))
            self.assertEqual((out/"forecasts.json").read_bytes(),before)
            self.assertEqual(validate_pack(out/"index.json")["weather"]["status"],"Degraded")

    def test_no_mapping_is_distinct_from_fetch_failure_or_incomplete_hours(self):
        missing = {"unmapped_venue": True, "fetch_failed": False}
        packet = {"events": [{"reason": "Game started"}, missing]}
        self.assertEqual(capture_health(packet, 1, 0)[0], "Unsupported")
        self.assertEqual(capture_health(packet, 2, 0)[0], "Degraded")
        self.assertEqual(capture_health(packet, 2, 1)[0], "Partial")
        for good in (0, 1):
            packet["events"].append({"fetch_failed": True})
            self.assertEqual(capture_health(packet, 2, good)[0], "Degraded")
        self.assertEqual(capture_health({"events": [{}]}, 1, 1)[0], "Current")


class PublicReceipts(unittest.TestCase):
    def test_jacksonville_requires_both_names_and_exact_event_venue_and_feature(self):
        spec = json.loads(REGISTRY.read_bytes())["context"]["faa-all.json"]
        faa = json.loads(obtain(PUBLIC_WEATHER/"faa"/(spec["sha256"]+".json"), spec))
        fixture = dict(season=2026, venue_name="EverBank Stadium", stadium_id="JAX00",
                       venue_city="Jacksonville", venue_state="FL", venue_id="3712",
                       home_team="JAX", neutral_site=False)
        names = [dict(stadium_id="JAX00", stadium=s) for s in ("EverBank Field", "EverBank Stadium")]
        venues = Venues(names, [])
        with self.assertRaises(UnmappedVenue):
            faa_center(fixture, faa)
        lat, lon, feature = faa_center(fixture, faa, venues)
        self.assertEqual((round(lat,4), round(lon,4)), (30.3239, -81.6374))
        for change in (dict(venue_id="1"), dict(season=2027), dict(neutral_site=True),
                       dict(home_team="PIT"), dict(stadium_id="OTHER"), dict(venue_city="London"),
                       dict(venue_state="GA"), dict(venue_name="EverBank")):
            with self.subTest(change=change), self.assertRaises(UnmappedVenue):
                faa_center(fixture | change, faa, venues)
        for history in [names[1:], names + [dict(stadium_id="OTHER", stadium="EverBank Field")]]:
            with self.assertRaises(UnmappedVenue):
                faa_center(fixture, faa, Venues(history, []))
        candidate = next(f for f in faa["features"] if f["attributes"]["GLOBAL_ID"] == feature)
        with self.assertRaisesRegex(ValueError, "unique"):
            faa_center(fixture, faa | {"features":[candidate, candidate]}, venues)
        candidate["attributes"]["GLOBAL_ID"] = "UNREVIEWED"
        with self.assertRaisesRegex(ValueError, "feature ID"):
            faa_center(fixture, faa, venues)

    def test_government_sources_and_clocks_reopen(self):
        path=PUBLIC_WEATHER/(PACKET_SHA+".json")
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),PACKET_SHA)
        packet=json.loads(path.read_bytes())
        for src in packet["sources"]:
            raw=(PUBLIC_WEATHER/"nws"/(src["sha256"]+".json")).read_bytes()
            verify(raw,src)
            self.assertTrue(src["url"].startswith("https://api.weather.gov/"))
            props=json.loads(raw)["properties"]
            for k in ("updateTime","generatedAt"):
                if props.get(k):
                    self.assertLessEqual(clock(props[k]),clock(src["available_not_after"]))
        self.assertEqual(len(packet["events"]),14)
        self.assertEqual(sum(e["status"]=="ELIGIBLE_CONTEXT" for e in packet["events"]),14)
        self.assertTrue(all(e["weather"]["roof_state"]=="unknown" for e in packet["events"]))
        self.assertTrue(all(clock(e["cutoff"]) < clock(e["fields"]["kickoff_utc"]) for e in packet["events"]))

    def test_faa_matches_and_separates_bad_secondary_coordinate(self):
        packet=json.loads((PUBLIC_WEATHER/(PACKET_SHA+".json")).read_bytes())
        spec=json.loads(REGISTRY.read_bytes())["context"]["faa-all.json"]
        faa=json.loads(obtain(PUBLIC_WEATHER/"faa"/(spec["sha256"]+".json"),spec))
        row=next(r for r in packet["events"] if r["fields"]["venue_name"]=="Caesars Superdome")
        latitude,longitude,_=faa_center(row["fields"],faa)
        self.assertLess(km_between(latitude,longitude,29.951464,-90.078542),0.5)
        self.assertGreater(row["secondary_distance_km"],70)
        with self.assertRaises(ValueError):
            faa_center(dict(row["fields"],venue_city="Other city"),faa)

    def test_checkpoint_checksums_and_exposed_sample_sizes(self):
        root=Path(__file__).resolve().parents[1]
        manifest=validate_pack(root/"site/data/environment/index.json")
        summaries=next(d for d in manifest["datasets"] if d["id"]=="environment_results")
        rows=json.loads((root/"site/data/environment"/summaries["partitions"][0]["path"]).read_bytes())
        self.assertEqual([(v["sample_a"],v["sample_b"]) for v in rows],
                         [(171,760),(171,760),(699,1638),(699,1638),(425,None),(96,None)])
        self.assertEqual([round(r["difference"],2) for r in rows],[-4.27,-3.17,3.4,1.62,1.53,2.2])
        e=next(d for d in manifest["datasets"] if d["id"]=="event_identity")
        self.assertEqual(e["row_count"],193)

    def test_first_seen_stays_bounded_to_exact_url_and_bytes(self):
        root=Path(__file__).resolve().parents[1]
        live=root/"evidence-public/weather/live"
        known=cached_observations(root,live)
        p=json.loads((PUBLIC_WEATHER/(PACKET_SHA+".json")).read_bytes())
        self.assertIn(capture_key(p["sources"][0]["url"],p["sources"][0]["sha256"]),known)
        self.assertNotIn(capture_key("https://api.weather.gov/other",p["sources"][0]["sha256"]),known)


if __name__ == "__main__":
    unittest.main()

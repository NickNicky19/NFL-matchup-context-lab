"""Build the multi-season context database and public, attributed descriptive tables."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .environment_analysis import context_splits, historical_contrasts, personnel, station_context, workload
from .environment_db import build
from .environment_io import REGISTRY, encoded, obtain, rows, sealed, sha
from .environment_weather import replay

PACKAGE = Path(__file__).resolve().parents[1]
SCHEDULE_SOURCE = "https://github.com/nflverse/nfldata"
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/tag/"
FAA = "https://www.arcgis.com/home/item.html?id=67af16061c014365ae9218c489a321be"
PACKET_SHA = "26ca04ad9a7f3b7b731de9a99b301f6dd7b9662c24ff2dc58c023a1c0ab5ae4e"
PUBLIC_WEATHER = PACKAGE / "evidence-public/weather"
CHECKPOINT = "2026-12-02"
DESCRIPTIONS = {
    "environment_results": ("Scoring and the environment", "Game-level mean differences; intervals resample complete seasons. These comparisons use observed conditions and source roof codes. Weather and scoring covary with venue, season and teams.", SCHEDULE_SOURCE,
         "comparison category seasons sample_a sample_b difference lower_95 upper_95 season_blocks denominator status"),
    "context_splits": ("Team scoring by game context", "One team-game per split, including all completed regular-season games in each season and 2026 through W12. Contexts overlap. Home and away exclude neutral sites. Short rest and wind describe observed groups.", SCHEDULE_SOURCE,
         "team context_type season games points_scored points_allowed margin status"),
    "workload_history": ("Workload by team and position", "Yards per attempt, carry or target among player-games with positive observed volume and known production. Zero-volume and missing rows stay visible. These are retrospective, role-specific estimates pooled over a season.", NFLVERSE+"stats_player",
         "team position category season records zero_volume incomplete eligible games volume denominator production per_opportunity status"),
    "personnel_reports": ("Personnel and practice report coverage", "Source-listed weekly reports, including offensive linemen and opposing defenders. Counts are reported statuses at retained revisions. A player can have several reports. Available-clock evidence for a historical forecast remains unknown.", NFLVERSE+"injuries",
         "team position season reports players with_designation reported_out with_practice linked dated_reports status"),
    "station_observations": ("Teterboro weather near MetLife games", "Iowa Environmental Mesonet archive of standard airport ASOS observations. Latest report within 60 minutes before kickoff. Distances use the FAA facility center. Wind uses knots. Hourly precipitation uses inches. Values describe airport conditions and were retrieved after the games.", "https://mesonet.agron.iastate.edu/request/download.phtml",
         "venue team opponent season week event station distance_km observed_at kickoff temperature_f apparent_f humidity_pct wind_knots gust_knots direction_deg precip_in_previous_hour precip_state schedule_had_temp_wind status"),
    "event_identity": ("Schedule and event evidence", "Checkpoint season, week, both designated teams, ESPN game ID and UTC kickoff must agree. Per-game observations remain distinct from forecasts. A retrospective schedule roof code does not establish game-time field exposure.", SCHEDULE_SOURCE,
         "venue team opponent season week event schedule_id kickoff context_type roof_code surface team_rest_days opponent_rest_days schedule_weather actual_roof status"),
    "weather_forecasts": ("FAA-bound NWS forecasts", "Outdoor area forecasts at FAA facility centers, captured at a later W13 origin. These are the first valid hourly period at kickoff and its matching grid interval where available. A four-hour coverage check applies. See the public replay packet for all intervals. Actual roof and field exposure remain unknown.", FAA,
         "venue team opponent week event season status temperature_f wind wind_direction precipitation_pct gust_valid gust_unit gust_value grid_precip_valid grid_precip_unit grid_precip_value valid_from forecast_update collected_at window_hours context_type roof_state field_exposure geographic_check_km source_url"),
}
LABELS = {
    "temperature_f": "Temperature (°F)", "apparent_f": "Apparent temperature (°F)",
    "gust_knots": "Gust (kn)", "wind_knots": "Wind (kn)", "distance_km": "Station distance (km)",
    "geographic_check_km": "Secondary coordinate difference (km)", "precip_in_previous_hour": "Previous hour rain (in)",
    "humidity_pct": "Relative humidity (%)", "direction_deg": "Wind direction (°)", "season_blocks": "Season clusters",
    "lower_95": "95% lower", "upper_95": "95% upper", "reported_out": "Out designations",
    "window_hours": "Game window (h)", "points_scored": "Points scored / game", "points_allowed": "Points allowed / game",
    "forecast_update": "NWS update UTC", "margin": "Mean margin", "volume": "Total opportunities",
    "production": "Total yards", "eligible": "Known positive-volume rows", "records": "Player-games",
    "incomplete": "Incomplete rows", "schedule_weather": "Schedule observations",
    "precipitation_pct": "Precipitation chance (%)", "sample_a": "Group A / pairs", "sample_b": "Group B",
    "per_opportunity": "Yards / opportunity", "team_rest_days": "Designated home rest (days)",
    "opponent_rest_days": "Designated away rest (days)",
}


def get_weather(cache, lock, fetch):
    packet_path = cache / "faa-weather" / (PACKET_SHA + ".json")
    obtain(cache / "reviewed-weather.py", lock["context"]["reviewed-weather.py"], fetch)
    packet_raw = (PUBLIC_WEATHER / (PACKET_SHA + ".json")).read_bytes()
    if sha(packet_raw) != PACKET_SHA:
        raise ValueError("Public weather packet checksum mismatch")
    sealed(packet_path, packet_raw)
    for src in json.loads(packet_raw)["sources"]:
        digest = src["sha256"]
        raw = (PUBLIC_WEATHER / "nws" / (digest + ".json")).read_bytes()
        if len(raw) != src["bytes"] or sha(raw) != digest:
            raise ValueError("Public weather source checksum mismatch")
        sealed(packet_path.parent / "nws" / (digest + ".json.gz"), gzip.compress(raw, mtime=0))
    return replay(packet_path, cache)


def forecast_rows(packet):
    sources = {r["sha256"]: r for r in packet["sources"]}
    result = []
    for row in packet["events"]:
        ev = row["fields"]
        wx = row.get("weather", {})
        detail = dict(venue=ev["venue_name"], team=ev["home_team"], opponent=ev["away_team"],
                      event=ev["game_id"], season=ev["season"], week=ev["week"], context_type="Separate late origin",
                      geographic_check_km=row.get("secondary_distance_km"), roof_state="Unknown",
                      field_exposure="Unknown", status="Unsupported", collected_at=row.get("cutoff"))
        if wx.get("status") == "ELIGIBLE_CONTEXT":
            p = wx["periods"][0]
            t = p["temperature"]
            detail.update(status="Experimental", valid_from=p["start"], forecast_update=wx["forecast_updated_at"],
                          window_hours=4, temperature_f=t["value"] if t["unit"] == "F" else
                          (t["celsius"]*9/5+32 if t.get("celsius") is not None else None),
                          wind=p["wind"].get("raw"), wind_direction=p.get("wind_direction"),
                          precipitation_pct=p["precipitation_probability"].get("value"),
                          source_url=sources[wx["hourly_source_sha256"]]["url"])
            # Each grid variable carries its own period, not necessarily one hour.
            for key, prefix in (("windGust","gust"),("quantitativePrecipitation","grid_precip")):
                grid = wx["grid"].get(key, {})
                if grid.get("source_eligible") and grid.get("grid_body_identity") == "MATCHED" and grid.get("values"):
                    first = grid["values"][0]
                    detail[prefix+"_valid"] = first["valid_time"]
                    detail[prefix+"_unit"] = first["unit"]
                    detail[prefix+"_value"] = first["value"] if first["state"] == "KNOWN" else None
        result.append(detail)
    return result


def publish_dataset(out, id_, data):
    title, desc, source, cols = DESCRIPTIONS[id_]
    columns = [{"key": k, "label": LABELS.get(k, k.replace("_", " ").capitalize())} for k in cols.split()]
    groups = defaultdict(list)
    for row in data:
        groups[row.get("season")].append({c["key"]: row.get(c["key"]) for c in columns})
    if not groups:
        raise ValueError(f"Empty dataset: {id_}")
    parts = []
    for season, records in sorted(groups.items()):
        raw = encoded(records)
        digest = sha(raw)
        path = f"{id_}/{season or 'study'}-{digest[:12]}.json"
        sealed(out/path, raw)
        weeks = {r.get("week") for r in records}
        parts.append({"path": path, "season": season, "week": next(iter(weeks)) if len(weeks)==1 else None,
                      "rows": len(records), "sha256": digest, "bytes": len(raw)})
    return dict(id=id_, title=title, columns=columns, row_count=len(data), partitions=parts,
                source_url=source, description=desc, status="Research")


def identity_rows(db):
    q = """SELECT s.*, g.venue, g.location AS context_type, g.schedule_roof AS roof_code,
                    g.surface,g.home AS team,g.away AS opponent,g.home_rest AS team_rest_days,
                    g.away_rest AS opponent_rest_days, w.temperature_f,w.wind_mph
             FROM website_event s LEFT JOIN games g USING(game_id)
             LEFT JOIN schedule_weather w USING(game_id) ORDER BY s.season,s.week,s.espn"""
    rows_out = []
    for row in db.execute(q):
        values = dict(row)
        vals = [values.pop(k) is not None for k in ("temperature_f","wind_mph")]
        rows_out.append(dict(values, event=row["espn"], kickoff=row["kickoff_utc"], actual_roof="Unknown",
                             schedule_id=row["game_id"], schedule_weather=("Temperature and wind" if all(vals)
                             else "Partial" if any(vals) else "Missing"), status=row["identity"]))
    return rows_out


def revision_diff(a, b):
    left, right = ({r["game_id"]: r for r in table} for table in (a, b))
    changes = Counter()
    keys = sorted(left.keys() & right.keys())
    for k in keys:
        for field in left[k]:
            if left[k][field] != right[k].get(field):
                changes[field] += 1
    return {"added_events": len(right.keys()-left.keys()), "removed_events": len(left.keys()-right.keys()),
            "changed_events": sum(left[k] != right[k] for k in keys), "changed_fields": dict(changes)}


def database(cache, website_cache, lock, fetch):
    # The data lock and builder version define an immutable database generation.
    source_files = [Path(__file__).with_name(n) for n in ("environment_db.py","environment_io.py",
                                                           "environment_weather.py")]
    digest = sha(encoded(lock) + b"".join(p.read_bytes() for p in source_files))
    path = cache / ("context-history-"+digest[:16]+".sqlite")
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=cache, suffix=".sqlite")
        os.close(fd)
        tmp = Path(name)
        try:
            db = sqlite3.connect(tmp)
            try:
                build(db, cache, website_cache, lock, fetch)
            finally:
                db.close()
            try:
                os.link(tmp, path)
            except FileExistsError:
                pass
        finally:
            tmp.unlink(missing_ok=True)
    db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db, path


def run(cache, website_cache, out, receipt, fetch=False):
    lock = json.loads(REGISTRY.read_text())
    packet = get_weather(cache, lock, fetch)
    schedules = {}
    for name, spec in lock["schedule_blobs"].items():
        schedules[name] = list(rows(obtain(cache/(spec["git_blob"]+".csv"), spec, fetch)))
    db, dbfile = database(cache, website_cache, lock, fetch)
    try:
        faa_spec = lock["context"]["faa-all.json"]
        faa_body = obtain(PUBLIC_WEATHER/"faa"/(faa_spec["sha256"]+".json"), faa_spec)
        faa = json.loads(faa_body)
        center = next(row["geometry"] for row in faa["features"] if row["attributes"]["GLOBAL_ID"] ==
                      next(e["faa_feature"] for e in packet["events"] if e["fields"]["stadium_id"] == "NYC01"))
        station = rows(obtain(cache/"teb.csv", lock["context"]["teb.csv"], fetch))
        data = {"environment_results":historical_contrasts(schedules["environment_study"]),
                "context_splits":context_splits(db), "workload_history":workload(db),
                "personnel_reports":personnel(db), "event_identity":identity_rows(db),
                "station_observations":station_context(schedules["checkpoint"], station, (center["y"],center["x"])),
                "weather_forecasts":forecast_rows(packet)}
        summary = {"snapshot": CHECKPOINT, "input_lock_sha256": sha(REGISTRY.read_bytes()),
                   "database_generation": dbfile.name, "schedule_revision_diff": {
                       "exposed_study_to_checkpoint":revision_diff(schedules["environment_study"],schedules["checkpoint"]),
                       "checkpoint_to_newer":revision_diff(schedules["checkpoint"],schedules["revision_check"])},
                   "registered_results": data["environment_results"],
                   "tables": {t:db.execute("SELECT COUNT(*) FROM "+t).fetchone()[0] for t in (
                       "games","schedule_weather","player_game","athletes","injury_report","unresolved","website_event")},
                   "source_counts": [dict(r) for r in db.execute("SELECT label, measure, records FROM source_counts JOIN sources ON sources.sha256 = source_counts.source_hash ORDER BY label,measure")],
                   "weather": {"packet": PACKET_SHA, "completion": packet["completed_at"],
                               "events":len(packet["events"]), "nws_bodies":len(packet["sources"]),
                               "qualified":sum(r["status"] == "ELIGIBLE_CONTEXT" for r in packet["events"]),
                               "coordinates": "FAA center matched by facility name, city, state; ESPN and nflverse identity"},
                   "station_observations": len(data["station_observations"]),
                   "station_fills": sum(not r["schedule_had_temp_wind"] for r in data["station_observations"] if r["status"]!="Missing"),
                   "linked_website_events":sum(r["schedule_id"] is not None for r in data["event_identity"])}
        datasets = [publish_dataset(out, key, values) for key, values in data.items()]
        index = {"schema_version":1, "season":2026, "week":13, "as_of":packet["completed_at"],
                 "revision":summary["input_lock_sha256"], "datasets":datasets}
        for p, raw in ((out/"index.json", encoded(index)),
                       (receipt,(json.dumps(summary,indent=2,sort_keys=True)+"\n").encode())):
            p.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as fp:
                fp.write(raw)
            os.replace(fp.name,p)
        print(dbfile, json.dumps(summary["tables"]), json.dumps({ds["id"]:ds["row_count"] for ds in datasets}))
    finally:
        db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache",type=Path,required=True)
    ap.add_argument("--website-cache",type=Path,required=True,help="Root of pinned checkpoint source cache")
    ap.add_argument("--out",type=Path,default=PACKAGE/"site/data/environment")
    ap.add_argument("--receipt",type=Path,default=PACKAGE/"reports/environment-results.json")
    ap.add_argument("--fetch",action="store_true",help="Fetch missing locked bytes; reject revisions")
    args=ap.parse_args()
    run(args.cache.resolve(),args.website_cache.resolve(),args.out,args.receipt,args.fetch)

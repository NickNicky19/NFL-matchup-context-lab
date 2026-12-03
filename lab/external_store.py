"""Private player, role and charting evidence from the external source release lock."""
from collections import Counter, defaultdict
from contextlib import contextmanager
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3

from .environment_db import franchise
from .environment_io import encoded, obtain

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE source(name TEXT PRIMARY KEY,digest TEXT NOT NULL,asset_id INTEGER,collected TEXT,
                   updated TEXT,source_url TEXT);
CREATE TABLE event(id TEXT PRIMARY KEY,season INTEGER,week INTEGER,home TEXT,away TEXT,espn TEXT);
CREATE INDEX event_week ON event(season,week);
CREATE TABLE provider_identity(pfr TEXT,gsis TEXT,sleeper TEXT,espn TEXT,revision TEXT REFERENCES source,
                               source_row INTEGER,PRIMARY KEY(revision,source_row));
CREATE TABLE player_native(event TEXT REFERENCES event,native_id TEXT,team TEXT,position TEXT,kind TEXT,
                          metrics TEXT NOT NULL,revision TEXT REFERENCES source,source_row INTEGER,
                          PRIMARY KEY(revision,source_row));
CREATE TABLE roster(season INTEGER,week INTEGER,team TEXT,gsis TEXT,pfr TEXT,sleeper TEXT,espn TEXT,
                    position TEXT,listed_status TEXT,revision TEXT REFERENCES source,source_row INTEGER,
                    PRIMARY KEY(revision,source_row));
CREATE INDEX roster_key ON roster(season,week,team,pfr);
CREATE TABLE player_fact(event TEXT REFERENCES event,gsis TEXT,team TEXT,kind TEXT,
                        metrics TEXT NOT NULL,binding TEXT NOT NULL,revision TEXT REFERENCES source,source_row INTEGER,
                        PRIMARY KEY(revision,source_row));
CREATE INDEX fact_event_player ON player_fact(event,gsis,kind);
CREATE TABLE depth(version TEXT REFERENCES source,season INTEGER,week INTEGER,dt TEXT,team TEXT,gsis TEXT,
                   espn TEXT,formation TEXT,position TEXT,slot TEXT,rank TEXT,source_row INTEGER,
                   PRIMARY KEY(version,source_row));
CREATE INDEX depth_asof ON depth(team,dt,rank);
CREATE TABLE plays(event TEXT REFERENCES event,play_id TEXT,offense TEXT,defense TEXT,
                   play_type TEXT,scrimmage INTEGER,revision TEXT REFERENCES source,source_row INTEGER,
                   PRIMARY KEY(revision,source_row));
CREATE TABLE chart(event TEXT REFERENCES event,play_id TEXT,kind TEXT,metrics TEXT,raw_updated TEXT,
                   revision TEXT REFERENCES source,source_row INTEGER,PRIMARY KEY(revision,source_row));
CREATE TABLE coverage(revision TEXT REFERENCES source,season INTEGER,scope TEXT,n INTEGER);
CREATE TABLE rejected(revision TEXT REFERENCES source,source_row INTEGER,reason TEXT,
                      PRIMARY KEY(revision,source_row));
"""

METRICS = {
    "snap_counts": ("offense_snaps","offense_pct","defense_snaps","defense_pct","st_snaps","st_pct"),
    "ngs_passing": ("attempts","avg_time_to_throw","aggressiveness","avg_intended_air_yards","completion_percentage_above_expectation"),
    "ngs_receiving": ("targets","avg_cushion","avg_separation","avg_intended_air_yards","avg_yac_above_expectation"),
    "ngs_rushing": ("rush_attempts","efficiency","percent_attempts_gte_eight_defenders","rush_yards_over_expected_per_att"),
    "pfr_pass": ("times_pressured","times_pressured_pct","times_sacked","passing_bad_throws","times_blitzed"),
    "pfr_rush": ("rushing_yards_before_contact","rushing_yards_after_contact","rushing_broken_tackles"),
    "pfr_rec": ("receiving_broken_tackles","passing_drops","receiving_drop_pct"),
    "pfr_def": ("def_times_blitzed","def_times_hurried","def_times_hitqb","def_targets"),
    "expected_opportunity": ("pass_attempt","rec_attempt","rush_attempt","pass_yards_gained_exp","rec_yards_gained_exp","rush_yards_gained_exp"),
}
FTN_FIELDS = ("n_defense_box","n_blitzers","n_pass_rushers","is_motion","is_play_action","is_rpo")
PART_FIELDS = ("offense_formation","offense_personnel","defense_personnel","defense_man_zone_type","defense_coverage_type",
               "route","n_offense","n_defense","was_pressure")


def source_file(cache, name, spec, fetch):
    path=cache/name
    if not path.exists():
        if spec["bytes"] > 32*1024*1024 and fetch:
            import os
            import tempfile
            from urllib.request import Request, urlopen
            with tempfile.NamedTemporaryFile(dir=cache,delete=False) as f:
                temp=Path(f.name)
                try:
                    with urlopen(Request(spec["url"],headers={"User-Agent":"NFL Matchup Context Lab"}),timeout=90) as req:
                        read=0
                        while chunk:=req.read(1024*1024):
                            read+=len(chunk)
                            if read>spec["bytes"]:raise ValueError("Release grew beyond its locked length")
                            f.write(chunk)
                    f.flush()
                    verify_file(temp,spec)
                    try:os.link(temp,path)
                    except FileExistsError:pass
                finally:temp.unlink(missing_ok=True)
        else:
            obtain(path,spec,fetch)
    verify_file(path,spec)
    return path


def verify_file(path,spec):
    with path.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=spec["sha256"] or path.stat().st_size!=spec["bytes"]:
        raise ValueError(f"Release has changed: {path.name}")


@contextmanager
def records(path, spec):
    stream=gzip.open(path,"rt",encoding="utf-8-sig",newline="") if path.suffix==".gz" else path.open(encoding="utf-8-sig",newline="")
    with stream:
        reader=csv.DictReader(stream)
        if reader.fieldnames!=spec["fields"]:raise ValueError("Release header does not match lock")
        yield reader


def exact_mapping(index,key):
    ids=index.get(key,set())
    return next(iter(ids)) if len(ids)==1 else None


def bind_player(week_ids, static_ids, week_roster):
    candidates = week_ids | static_ids
    if len(candidates) != 1:
        return None, "Missing or conflicting provider IDs"
    player = next(iter(candidates))
    if player not in week_roster:
        return None, "Player absent from exact team-week roster"
    return player, "Team-week PFR/GSIS" if week_ids else "Later ID crosswalk plus team-week GSIS"


def number(s):
    if s in ("","NA",None):return None
    v=float(s)
    if not math.isfinite(v):raise ValueError("Non-finite source number")
    return int(v) if v.is_integer() else v


def build(db,cache,lock,fetch=False):
    db.executescript(SCHEMA)
    by_club=defaultdict(set)
    games={}
    players=defaultdict(set)
    pfr=defaultdict(set)
    static=defaultdict(set)
    postseason=set()
    playkeys=defaultdict(set)
    families=["schedules","players","crosswalk","weekly_rosters","snap_counts","pbp","nextgen_stats","pfr_advstats","v1.0.0-data","ftn_charting","pbp_participation","depth_charts"]
    order={f:i for i,f in enumerate(families)}
    for name,spec in sorted(lock.items(),key=lambda v:(order.get(v[1]["family"],99),v[0])):
        tag=spec["family"]
        path=source_file(cache,name,spec,fetch)
        db.execute("INSERT INTO source VALUES(?,?,?,?,?,?)",(name,spec["sha256"],spec.get("asset_id"),spec["observed_at"],spec["source_updated_at"],spec["url"]))
        years=re.findall(r'20[0-9][0-9]',name)
        file_year=int(years[-1]) if years else 0
        counts=Counter()
        with records(path,spec) as rs:
            for i,r in enumerate(rs,2):
                season=int(r.get("season") or file_year)
                event=r.get("game_id") or r.get("nflverse_game_id")
                if not season and event and event[:4].isdigit():season=int(event[:4])
                counts[season,"source_rows"]+=1
                week=int(r.get("week") or 0)
                if not week and event in games:week=games[event][1]
                typ=r.get("game_type") or r.get("season_type")
                if tag in {"players","crosswalk"}:
                    if r["pfr_id"] and r["gsis_id"]:
                        static[r["pfr_id"]].add(r["gsis_id"])
                    db.execute("INSERT INTO provider_identity VALUES(?,?,?,?,?,?)",(r["pfr_id"] or None,
                               r["gsis_id"] or None,r.get("sleeper_id") or None,r["espn_id"] or None,name,i))
                    counts[season,"ingested"]+=1
                    continue
                if tag=="schedules" and typ!="REG":
                    postseason.add(event)
                if typ and typ!="REG" or season not in range(2017,2027) or event in postseason:
                    counts[season,"outside_scope"]+=1
                    continue
                if (season==2026 and week>13) or (week==0 and tag=="nextgen_stats"):
                    counts[season,"outside_scope"]+=1
                    continue
                if week:counts[season,"week_"+str(week)]+=1
                club=franchise(r.get("team") or r.get("club_code") or r.get("posteam") or r.get("team_abbr") or "")
                key=season,week,club
                reject=None
                if tag=="schedules":
                    h,a=franchise(r["home_team"]),franchise(r["away_team"])
                    if event in games:raise ValueError("Duplicate schedule identity")
                    games[event]=(season,week,h,a)
                    for t in [h,a]:by_club[season,week,t].add(event)
                    db.execute("INSERT INTO event VALUES(?,?,?,?,?,?)",(event,season,week,h,a,r["espn"]))
                elif tag=="weekly_rosters":
                    if r["gsis_id"]:
                        players[key].add(r["gsis_id"])
                        if r["pfr_id"]:pfr[key+(r["pfr_id"],)].add(r["gsis_id"])
                    db.execute("INSERT INTO roster VALUES(?,?,?,?,?,?,?,?,?,?,?)",(*key,r["gsis_id"] or None,
                         r["pfr_id"] or None,r["sleeper_id"] or None,r["espn_id"] or None,r["position"],r["status"] or None,name,i))
                elif tag=="depth_charts":
                    dt=r.get("dt")
                    db.execute("INSERT INTO depth VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(name,season,week or None,
                          dt,club,r["gsis_id"] or None,r.get("espn_id") or None,r.get("pos_grp") or r.get("formation"),
                          r.get("pos_abb") or r.get("depth_position"),r.get("pos_slot"),r.get("pos_rank") or r.get("depth_team"),i))
                elif tag=="pbp":
                    if event not in games or games[event][:2]!=(season,week):reject="Schedule identity"
                    else:
                        play_id=r["play_id"]
                        playkeys[event,play_id].add((club,franchise(r.get("defteam") or "")))
                        db.execute("INSERT INTO plays VALUES(?,?,?,?,?,?,?,?)",(event,play_id,club,franchise(r.get("defteam") or ""),
                                r["play_type"] or None,int(r["play_type"] in {"pass","run"}),name,i))
                elif tag in {"pbp_participation","ftn_charting"}:
                    if event not in games or games[event][:2]!=(season,week):reject="No regular-season event"
                    else:
                        part=tag=="pbp_participation"
                        pid=r["play_id" if part else "nflverse_play_id"]
                        if not part and season==2026 and len(playkeys.get((event,pid),set()))!=1:
                            reject="Charted play missing unique PBP binding"
                        else:
                            fields=PART_FIELDS if part else FTN_FIELDS
                            metrics={k:r[k] or None for k in fields}
                            db.execute("INSERT INTO chart VALUES(?,?,?,?,?,?,?)",(event,pid,tag,json.dumps(metrics,sort_keys=True),
                                       r.get("date_pulled") or None,name,i))
                elif tag in {"snap_counts","nextgen_stats","pfr_advstats","v1.0.0-data"}:
                    bound="Source GSIS plus team-week roster"
                    mapped=exact_mapping(by_club,key)
                    if tag=="nextgen_stats":
                        event=mapped
                        kind="ngs_"+name.split("_")[1].split(".")[0]
                        player=r["player_gsis_id"]
                    elif tag=="v1.0.0-data":
                        kind="expected_opportunity"
                        player=r["player_id"]
                    else:
                        kind="snap_counts" if tag=="snap_counts" else "pfr_"+name.split("_")[2]
                        native_id=r["pfr_player_id"]
                        player,bound=bind_player(pfr[key+(native_id,)],static[native_id],players[key])
                    metrics={k:number(r[k]) for k in METRICS[kind] if k in r}
                    if not event or event!=mapped:reject="Club/event/week mismatch"
                    elif r.get("opponent") and {club,franchise(r["opponent"])}!=set(games[event][2:]):reject="Opponent conflict"
                    else:
                        if tag in {"snap_counts","pfr_advstats"}:
                            db.execute("INSERT INTO player_native VALUES(?,?,?,?,?,?,?,?)",(event,native_id,club,
                                      r.get("position") or None,kind,json.dumps(metrics,sort_keys=True),name,i))
                        if not player or player not in players[key]:
                            reject=bound if not player and tag in {"snap_counts","pfr_advstats"} else "No exact team-week GSIS"
                        else:
                            db.execute("INSERT INTO player_fact VALUES(?,?,?,?,?,?,?,?)",(event,player,club,kind,
                                       json.dumps(metrics,sort_keys=True),bound,name,i))
                else:
                    # Already imported by the historical store or inspected as a supplemental source.
                    counts[season,"verified_inventory_only"]+=1
                    continue
                if reject:
                    db.execute("INSERT INTO rejected VALUES(?,?,?)",(name,i,reject))
                    counts[season,reject]+=1
                else:counts[season,"ingested"]+=1
        db.executemany("INSERT INTO coverage VALUES(?,?,?,?)",[(name,y,why,n) for (y,why),n in counts.items()])
    if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
        raise ValueError("External source integrity check failed")
    db.commit()

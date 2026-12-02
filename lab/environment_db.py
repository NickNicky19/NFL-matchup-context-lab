"""Rebuild historical evidence privately from revision-locked nflverse data."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import sqlite3
from zoneinfo import ZoneInfo

from .environment_io import encoded, num, obtain, rows, sha
from .environment_weather import canonical_club, same_teams

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE sources(sha256 TEXT PRIMARY KEY, label TEXT NOT NULL, url TEXT NOT NULL,
 source_updated_at TEXT, collection_receipt_at TEXT, vintage TEXT NOT NULL);
CREATE TABLE teams(team TEXT PRIMARY KEY, franchise TEXT NOT NULL);
CREATE TABLE stadiums(stadium_id TEXT, schedule_name TEXT, PRIMARY KEY(stadium_id,schedule_name));
CREATE TABLE games(game_id TEXT PRIMARY KEY, espn TEXT, season INTEGER, week INTEGER, kickoff TEXT,
 home TEXT REFERENCES teams, away TEXT REFERENCES teams, location TEXT, stadium_id TEXT, venue TEXT,
 schedule_roof TEXT, actual_roof TEXT, surface TEXT, home_rest INTEGER, away_rest INTEGER,
 home_points INTEGER, away_points INTEGER, source_hash TEXT REFERENCES sources);
CREATE TABLE schedule_weather(game_id TEXT PRIMARY KEY REFERENCES games, temperature_f INTEGER,
 wind_mph INTEGER, observed_at TEXT, archived_pregame_forecast INTEGER DEFAULT 0);
CREATE TABLE athletes(gsis_id TEXT PRIMARY KEY);
CREATE TABLE player_game(game_id TEXT REFERENCES games, gsis_id TEXT REFERENCES athletes,
 team TEXT REFERENCES teams, opponent TEXT REFERENCES teams, player_label TEXT, position TEXT,
 completions INTEGER, attempts INTEGER, passing_yards INTEGER, passing_td INTEGER, passing_int INTEGER,
 carries INTEGER, rushing_yards INTEGER, rushing_td INTEGER, targets INTEGER, receptions INTEGER,
 receiving_yards INTEGER, receiving_td INTEGER, source_row INTEGER NOT NULL, source_hash TEXT REFERENCES sources,
 PRIMARY KEY(game_id,gsis_id,team,source_hash));
CREATE TABLE injury_report(source_row INTEGER, source_hash TEXT REFERENCES sources, season INTEGER,
 week INTEGER, event_id TEXT REFERENCES games, gsis_id TEXT, position TEXT, team TEXT, report_status TEXT,
 practice_status TEXT, primary_report TEXT, primary_practice TEXT, secondary_report TEXT,
 secondary_practice TEXT, source_updated_at TEXT, pregame_availability TEXT,
 PRIMARY KEY(source_hash,source_row));
CREATE TABLE unresolved(source_hash TEXT REFERENCES sources, source_row INTEGER, data_kind TEXT,
 reason TEXT, PRIMARY KEY(source_hash,source_row,data_kind));
CREATE TABLE website_event(espn TEXT, season INTEGER, week INTEGER, game_id TEXT REFERENCES games,
 kickoff_utc TEXT, identity TEXT, source_hash TEXT REFERENCES sources,
 PRIMARY KEY(espn,season,week,source_hash));
CREATE TABLE source_counts(source_hash TEXT REFERENCES sources, measure TEXT, records INTEGER,
 PRIMARY KEY(source_hash,measure));
CREATE INDEX idx_player_game ON player_game(gsis_id,game_id);
CREATE INDEX idx_injury_gsis ON injury_report(gsis_id,season,week);
"""

STAT_COLS = ("completions", "attempts", "passing_yards", "passing_tds", "passing_interceptions",
             "carries", "rushing_yards", "rushing_tds", "targets", "receptions", "receiving_yards",
             "receiving_tds")


def franchise(abbr):
    return {"OAK": "LV", "LA": "LAR", "WSH": "WAS"}.get(abbr, abbr)


def team_binding(schedule_row, own, opponent):
    """Keep game-time team abbreviations and require both separately linked franchises."""
    pair = {franchise(schedule_row[key]): schedule_row[key] for key in ("home_team", "away_team")}
    if franchise(own) == franchise(opponent) or {franchise(own), franchise(opponent)} != set(pair):
        return None
    return pair[franchise(own)], pair[franchise(opponent)]


def start_utc(row):
    # DATASETS.md defines Eastern time for all venues including international games.
    if not row["gametime"] or not row["gameday"]:
        return None
    local = datetime.fromisoformat(row["gameday"] + "T" + row["gametime"])
    return local.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc).isoformat()


def register(db, label, spec, path, scope):
    receipt_path = path.with_name(path.name + ".receipt.json")
    collected = None
    if receipt_path.is_file():
        receipt = json.loads(receipt_path.read_text())
        if receipt.get("sha256") != spec["sha256"]:
            raise ValueError("Collection receipt refers to another source")
        collected = receipt.get("collected_at")
    db.execute("INSERT INTO sources VALUES(?,?,?,?,?,?)", (spec["sha256"], label,
               spec.get("url") or spec["source_url"], spec.get("updated_at"), collected, scope))


def within(row):
    season, week = int(row["season"]), int(row["week"])
    return 2017 <= season <= 2026 and (season < 2026 or week <= 13)


def build(db, cache, website_cache, lock, fetch):
    db.executescript(SCHEMA)
    schedule_spec = lock["schedule_blobs"]["checkpoint"]
    path = cache / (schedule_spec["git_blob"] + ".csv")
    schedule_bytes = obtain(path, schedule_spec, fetch)
    register(db, "Checkpoint schedule", schedule_spec, path, "Later-retained")
    schedule = {r["game_id"]: r for r in rows(schedule_bytes) if r["game_type"] == "REG" and within(r)}
    by_team = defaultdict(list)
    by_espn = defaultdict(list)
    for game, r in schedule.items():
        for k in ("home_team", "away_team"):
            t = r[k]
            db.execute("INSERT OR IGNORE INTO teams VALUES(?,?)", (t, franchise(t)))
            by_team[int(r["season"]), int(r["week"]), franchise(t)].append(r)
        by_espn[r["espn"]].append(r)
        db.execute("INSERT OR IGNORE INTO stadiums VALUES(?,?)", (r["stadium_id"], r["stadium"]))
        db.execute("INSERT INTO games VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            game, r["espn"], int(r["season"]), int(r["week"]), start_utc(r), r["home_team"],
            r["away_team"], r["location"], r["stadium_id"], r["stadium"], r["roof"] or None,
            None, r["surface"] or None, num(r["home_rest"]), num(r["away_rest"]),
            num(r["home_score"]), num(r["away_score"]), schedule_spec["sha256"]))
        db.execute("INSERT INTO schedule_weather VALUES(?,?,?,?,0)", (
            game, num(r["temp"]), num(r["wind"]), None))
    for name, spec in lock["releases"].items():
        path = cache / name
        raw = obtain(path, spec, fetch)
        register(db, name, spec, path, "Later-retained release")
        digest = spec["sha256"]
        n = Counter()
        for i, r in enumerate(rows(raw, name.endswith(".gz")), 2):
            n["source_rows"] += 1
            if r.get("game_type", r.get("season_type")) != "REG" or not within(r):
                n["outside_cohort"] += 1
                continue
            if spec["tag"] == "stats_player":
                g = schedule.get(r["game_id"])
                pair = g and team_binding(g, r["team"], r["opponent_team"])
                reason = None
                if not r["player_id"]:
                    reason = "Missing player ID"
                elif not pair or (g["season"], g["week"]) != (r["season"], r["week"]):
                    reason = "Unresolved event or team"
                if reason:
                    db.execute("INSERT INTO unresolved VALUES(?,?,?,?)", (digest, i, "stats", reason))
                    n[reason] += 1
                    continue
                db.execute("INSERT OR IGNORE INTO athletes VALUES(?)", (r["player_id"],))
                vals = [r["game_id"], r["player_id"], *pair, r["player_display_name"],
                        r["position"] or None, *(num(r[k]) for k in STAT_COLS), i, digest]
                db.execute("INSERT INTO player_game VALUES(" + ",".join("?" for _ in vals) + ")", vals)
                n["accepted_player_games"] += 1
            else:
                candidates = by_team[int(r["season"]), int(r["week"]), franchise(r["team"])]
                gid = candidates[0]["game_id"] if len(candidates) == 1 else None
                vals = (i, digest, int(r["season"]), int(r["week"]), gid, r["gsis_id"] or None,
                        r["position"], r["team"], r["report_status"] or None, r["practice_status"] or None,
                        r["report_primary_injury"] or None, r["practice_primary_injury"] or None,
                        r["report_secondary_injury"] or None, r["practice_secondary_injury"] or None,
                        r.get("date_modified") or None, None)
                db.execute("INSERT INTO injury_report VALUES(" + ",".join("?" for _ in vals) + ")", vals)
                n["linked_injury_rows" if gid else "unlinked_injury_rows"] += 1
        db.executemany("INSERT INTO source_counts VALUES(?,?,?)", [(digest, k, v) for k, v in n.items()])
    for relative, spec in lock["website"].items():
        path = website_cache / relative
        d = json.loads(obtain(path, spec, fetch))
        register(db, relative, spec, path, "Website retained checkpoint")
        for g in d["games"]:
            matches = by_espn[str(g["id"])]
            linked = None
            if len(matches) == 1:
                r = matches[0]
                if ((d["season"], d["week"]) == (int(r["season"]), int(r["week"]))
                    and same_teams(g, r) and
                    datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00")) ==
                    datetime.fromisoformat(start_utc(r))):
                    linked = r["game_id"]
            db.execute("INSERT INTO website_event VALUES(?,?,?,?,?,?,?)", (str(g["id"]),
                       d["season"], d["week"], linked, g["kickoff"],
                       "Matched ID, teams, week and kickoff" if linked else "Unresolved", spec["sha256"]))
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Historical database failed integrity checks")
    db.commit()

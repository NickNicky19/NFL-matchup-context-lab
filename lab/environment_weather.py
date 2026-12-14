"""Collect or replay a separately timed NWS area forecast using Website's reviewed parser."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import gzip
import importlib.util
import json
import math
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlparse

from .environment_io import REGISTRY, encoded, get, obtain, rows, sealed, sha, timestamp

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
JACKSONVILLE_FAA_ID = "466E63F3-8C2F-48F5-9016-A6BA604E53A4"


def canonical_club(team):
    return {"WSH": "WAS", "LA": "LAR"}.get(team, team)


def norm(value):
    return re.sub("[^a-z0-9]", "", value.casefold())


def same_teams(game, sched):
    return (canonical_club(sched["home_team"]), canonical_club(sched["away_team"])) == (
        canonical_club(game["home"]), canonical_club(game["away"])
    )


def clock(value):
    ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if ts.tzinfo is None:
        raise ValueError("Time zone required")
    return ts.astimezone(timezone.utc)


class Venues:
    """Accept a coordinate only through an unambiguous schedule venue ID and name history."""
    def __init__(self, schedule, coordinates):
        self.by_stadium = defaultdict(set)
        self.by_name = defaultdict(set)
        self.coords = defaultdict(set)
        for row in schedule:
            if row["stadium_id"] and row["stadium"]:
                name = norm(row["stadium"])
                self.by_name[name].add(row["stadium_id"])
                self.by_stadium[row["stadium_id"]].add(name)
        for row in coordinates:
            self.coords[norm(row["StadiumName"])].add(
                (float(row["Latitude"]), float(row["Longitude"]))
            )

    def match(self, stadium_id, schedule_name, venue_name):
        observed = norm(venue_name)
        if norm(schedule_name) != observed or self.by_name[observed] != {stadium_id}:
            raise ValueError("Venue name and stable stadium ID conflict")
        evidence = {}
        for name in sorted(self.by_stadium[stadium_id]):
            if self.by_name[name] == {stadium_id} and name in self.coords:
                evidence[name] = self.coords[name]
        pairs = set().union(*evidence.values())
        if len(pairs) != 1:
            raise ValueError("No unique coordinate through the stadium ID")
        lat, lon = pairs.pop()
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError("Invalid coordinate")
        return lat, lon, "Exact venue name" if observed in evidence else "Historical alias on same stadium ID"


def km_between(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    half = math.sin((p2-p1)/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(math.radians(lon2-lon1)/2)**2
    return 6371.0088 * 2 * math.asin(math.sqrt(half))


class UnmappedVenue(ValueError):
    """No matching open FAA venue in the locked cycle."""


def faa_center(venue, faa, venues=None):
    if faa.get("spatialReference", {}).get("wkid") != 4326:
        raise ValueError("FAA coordinate reference mismatch")
    name = norm(venue["venue_name"])
    # The locked FAA cycle still uses the historical name. JAX00 by itself
    # is insufficient: a 2026 neutral game in London also carries that ID.
    alias = (venues is not None and venue.get("season") == 2026 and name == "everbankstadium"
             and venue.get("venue_id") == "3712" and venue.get("stadium_id") == "JAX00"
             and venue.get("home_team") == "JAX" and venue.get("neutral_site") is False
             and venue["venue_city"] == "Jacksonville" and venue["venue_state"] == "FL"
             and venues.by_name[name] == venues.by_name["everbankfield"] == {"JAX00"})
    names = {name, "everbankfield"} if alias else {name}
    matches = [f for f in faa["features"]
               if norm(f["attributes"]["NAME"]) in names
               and f["attributes"]["STATE"] == venue["venue_state"]
               and norm(f["attributes"]["CITY"]) == norm(venue["venue_city"])
               and f["attributes"]["STATUS_CODE"] == "Open"]
    if not matches:
        raise UnmappedVenue("No matching open FAA center by name, city and state")
    if len(matches) != 1:
        raise ValueError("No unique FAA center by name, city and state")
    row = matches[0]
    if alias and row["attributes"]["GLOBAL_ID"] != JACKSONVILLE_FAA_ID:
        raise ValueError("Jacksonville FAA feature ID conflict")
    return row["geometry"]["y"], row["geometry"]["x"], row["attributes"]["GLOBAL_ID"]


def bind(board, game, scheduled, match):
    event = match["competitions"][0]
    competitors = {c["homeAway"]: canonical_club(c["team"]["abbreviation"])
                   for c in event["competitors"]}
    ident = (str(match["id"]), str(event["id"]), match["season"]["year"],
             match["season"]["type"], match["week"]["number"])
    if ident != (str(game["id"]), str(game["id"]), board["season"], 2, board["week"]):
        raise ValueError("Scoreboard event identity conflict")
    if (competitors != {k: canonical_club(game[k]) for k in ("away", "home")}
            or not same_teams(game, scheduled)
            or (int(scheduled["season"]), int(scheduled["week"]), scheduled["espn"]) !=
               (board["season"], board["week"], str(game["id"]))
            or clock(event["date"]) != clock(game["kickoff"])):
        raise ValueError("Event teams, week or kickoff conflict")
    neutral = event.get("neutralSite")
    if type(neutral) is not bool or scheduled["location"] not in {"Home", "Neutral"}:
        raise ValueError("Neutral-site status missing")
    if neutral != (scheduled["location"] == "Neutral"):
        raise ValueError("Neutral-site disagreement")
    venue = event["venue"]
    if not venue.get("id") or norm(venue["fullName"]) != norm(game["venue"]):
        raise ValueError("Venue identity conflict")
    return dict(game_id=str(game["id"]), season=board["season"], week=board["week"],
                away_team=game["away"], home_team=game["home"], kickoff_utc=game["kickoff"],
                venue_name=venue["fullName"], venue_id=str(venue["id"]), neutral_site=neutral,
                stadium_id=scheduled["stadium_id"], venue_state=venue["address"]["state"],
                venue_city=venue["address"]["city"])


def reviewed_module(cache, lock, fetch):
    path = cache / "reviewed-weather.py"
    # Only this checked-in digest may be loaded as executable Python.
    expected = "2bbf40fbb11fed1a4771a218d5fc468da8d0f59d1fada7839f6473c09ceb5964"
    if lock["context"][path.name]["sha256"] != expected:
        raise ValueError("Unreviewed weather adapter")
    obtain(path, lock["context"][path.name], fetch)
    spec = importlib.util.spec_from_file_location("website_context_v2", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AcquisitionBudget:
    def __init__(self):
        self.started = time.monotonic()
        self.used = 0
        self.limited = False

    def read(self, url):
        if self.limited:
            raise OSError("Source requested rate limit")
        if time.monotonic() - self.started > 100:
            raise TimeoutError("Context acquisition time budget exhausted")
        try:
            raw = get(url)
        except HTTPError as exc:
            if exc.code == 429:
                self.limited = True
            raise
        self.used += len(raw)
        if self.used > 50 * 1024 * 1024:
            raise ValueError("Context acquisition byte budget exhausted")
        return raw


def capture_key(url, digest):
    return sha(encoded([url, digest]))


def nws(url, dest, sources, first_seen, budget):
    parsed = urlparse(url)
    if (parsed.scheme, parsed.netloc) != ("https", "api.weather.gov"):
        raise ValueError("External NWS redirect link")
    if url in sources:
        return sources[url]
    body = budget.read(url)
    capture = timestamp()
    sig = sha(body)
    known = first_seen.get(capture_key(url, sig), capture)
    if clock(known) > clock(capture):
        raise ValueError("Source first-seen timestamp is in the future")
    receipt = {"url": url, "sha256": sig, "bytes": len(body), "captured_at": capture,
               "available_not_after": known, "status": "ELIGIBLE"}
    sealed(dest / "nws" / (sig + ".json.gz"), gzip.compress(body, mtime=0))
    sources[url] = (receipt, body)
    return receipt, body


def collect(cache, board_path, schedule_path, board_hash, schedule_hash, dest, fetch, first_seen=None):
    lock = json.loads(REGISTRY.read_text())
    parser = reviewed_module(cache, lock, fetch)
    board_bytes = board_path.read_bytes()
    schedule_bytes = schedule_path.read_bytes()
    if (sha(board_bytes), sha(schedule_bytes)) != (board_hash, schedule_hash):
        raise ValueError("Board or schedule hash mismatch")
    board = json.loads(board_bytes)
    coord_spec = lock["context"]["stadium_coordinates.csv"]
    coord_bytes = obtain(cache / "stadium_coordinates.csv", coord_spec, fetch)
    faa_spec = lock["context"]["faa-all.json"]
    faa = json.loads(obtain(cache / "faa-all.json", faa_spec, fetch))
    schedule = list(rows(schedule_bytes))
    venues = Venues(schedule, rows(coord_bytes))
    by_id = defaultdict(list)
    for row in schedule:
        if row["game_type"] == "REG":
            by_id[row["espn"]].append(row)
    started = timestamp()
    if clock(board["generated_at"]) > clock(started):
        raise ValueError("Board issued after collection")
    url = SCOREBOARD + f"?seasontype=2&week={int(board['week'])}&dates={int(board['season'])}"
    budget = AcquisitionBudget()
    first_seen = first_seen or {}
    espn = budget.read(url)
    espn_capture = timestamp()
    live = defaultdict(list)
    for match in json.loads(espn)["events"]:
        live[str(match["id"])].append(match)
    games = {str(game["id"]): game for game in board["games"]}
    if len(games) != len(board["games"]) or not 1 <= len(games) <= 20 or not 1 <= len(live) <= 20:
        raise ValueError("Missing or duplicate schedule")
    records, sources = [], {}
    for gid in sorted(set(live) | set(games)):
        rec = {"event": gid, "status": "Unsupported"}
        records.append(rec)
        try:
            if len(live[gid]) != 1 or len(by_id[gid]) != 1 or gid not in games:
                raise ValueError("Board, schedule or scoreboard missing a unique event")
            game, sched = games[gid], by_id[gid][0]
            fields = bind(board, game, sched, live[gid][0])
            rec["fields"] = fields
            until_game = clock(fields["kickoff_utc"]) - clock(timestamp())
            if until_game <= timedelta():
                raise ValueError("Game started")
            if until_game > timedelta(days=7):
                raise ValueError("Outside NWS seven-day forecast horizon")
            if norm(sched["stadium"]) != norm(fields["venue_name"]):
                raise ValueError("Schedule venue name conflicts with scoreboard")
            if venues.by_name[norm(sched["stadium"])] != {sched["stadium_id"]}:
                raise ValueError("Stadium name maps to multiple facilities")
            lat, lon, landmark = faa_center(fields, faa, venues)
            rec["faa_feature"] = landmark
            try:
                sec_lat, sec_lon, method = venues.match(sched["stadium_id"], sched["stadium"], fields["venue_name"])
                rec["secondary_coordinate_basis"] = method
                rec["secondary_distance_km"] = round(km_between(lat, lon, sec_lat, sec_lon), 3)
            except ValueError as exc:
                rec["secondary_gap"] = str(exc)
            basis = "FAA center matched by venue, city and state"
            if landmark == JACKSONVILLE_FAA_ID and norm(fields["venue_name"]) == "everbankstadium":
                basis = "FAA EverBank Field via JAX00 name history, Jacksonville FL and ESPN venue 3712"
            fields.update(latitude=round(lat, 4), longitude=round(lon, 4))
            rec["coordinate_method"] = basis
            pts = nws(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", dest, sources, first_seen, budget)
            properties = json.loads(pts[1])["properties"]
            by_name = {"points": pts, "hourly": nws(properties["forecastHourly"], dest, sources, first_seen, budget)}
            spec = {"points_source_id": "points", "hourly_source_id": "hourly",
                    "max_forecast_age_seconds": 21600,
                    "valid_until_utc": (clock(fields["kickoff_utc"]) + timedelta(hours=4)).isoformat()}
            try:
                by_name["grid"] = nws(properties["forecastGridData"], dest, sources, first_seen, budget)
                spec["grid_source_id"] = "grid"
            except (OSError, ValueError, KeyError) as exc:
                rec["grid_gap"] = str(exc)
            cutoff = timestamp()
            weather = parser.weather(fields, spec, by_name, cutoff)
            rec.update(cutoff=cutoff, period_spec=spec,
                       source_hashes={k: r[0]["sha256"] for k, r in by_name.items()},
                       weather=weather, status=weather["status"])
        except (ValueError, OSError, KeyError, TypeError) as exc:
            rec["reason"] = str(exc)
            if isinstance(exc, UnmappedVenue):
                rec["unmapped_venue"] = True
            rec["fetch_failed"] = isinstance(exc, OSError) and getattr(exc, "code", None) != 404
    packet = dict(schema="nfl-context-lab-area-weather-v1", events=records,
                  scope="Separate collection origin; NWS area forecast only",
                  season=board["season"], week=board["week"], collected_from=started,
                  completed_at=timestamp(), board_sha256=board_hash, board_issued_at=board["generated_at"],
                  schedule_sha256=schedule_hash, coordinate_sha256=faa_spec["sha256"], secondary_coordinate_sha256=coord_spec["sha256"],
                  adapter_sha256=lock["context"]["reviewed-weather.py"]["sha256"],
                  scoreboard=dict(url=url, sha256=sha(espn), collected_at=espn_capture),
                  sources=[r for r, _ in sources.values()])
    raw = encoded(packet)
    path = dest / (sha(raw) + ".json")
    sealed(path, raw)
    return path


def replay(path, cache):
    raw = path.read_bytes()
    if sha(raw) != path.stem:
        raise ValueError("Weather packet hash mismatch")
    packet = json.loads(raw)
    parser = reviewed_module(cache, json.loads(REGISTRY.read_text()), False)
    if packet["adapter_sha256"] != sha((cache / "reviewed-weather.py").read_bytes()):
        raise ValueError("Adapter hash mismatch")
    sources = {}
    for receipt in packet["sources"]:
        sig = receipt["sha256"]
        if not re.fullmatch("[a-f0-9]{64}", sig):
            raise ValueError("Invalid NWS digest")
        raw = gzip.decompress((path.parent / "nws" / (sig + ".json.gz")).read_bytes())
        if sha(raw) != sig or len(raw) != receipt["bytes"]:
            raise ValueError("NWS source did not reproduce")
        sources[sig] = receipt, raw
    for row in packet["events"]:
        if "weather" in row:
            by_name = {k: sources[sig] for k, sig in row["source_hashes"].items()}
            calculated = parser.weather(row["fields"], row["period_spec"], by_name, row["cutoff"])
            if calculated != row["weather"]:
                raise ValueError("Weather result did not reproduce")
    return packet


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="action", required=True)
    ingest = sub.add_parser("collect")
    ingest.add_argument("--cache", type=Path, required=True)
    ingest.add_argument("--board", type=Path, required=True)
    ingest.add_argument("--schedule", type=Path, required=True)
    ingest.add_argument("--board-sha256", required=True)
    ingest.add_argument("--schedule-sha256", required=True)
    ingest.add_argument("--dest", type=Path, required=True)
    ingest.add_argument("--fetch", action="store_true")
    check = sub.add_parser("replay")
    check.add_argument("--cache", type=Path, required=True)
    check.add_argument("packet", type=Path)
    args = ap.parse_args()
    if args.action == "collect":
        print(collect(args.cache, args.board, args.schedule, args.board_sha256,
                      args.schedule_sha256, args.dest, args.fetch))
    else:
        print(len(replay(args.packet, args.cache)["events"]), "event records replayed")

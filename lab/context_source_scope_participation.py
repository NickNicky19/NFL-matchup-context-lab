"""Directly join 2025 participation to exact plays, passers, targets and defense."""

from collections import Counter
import csv
import gzip
import math
from .environment_db import franchise


def numeric(value):
    if value is None or str(value).strip() in ("", "NA", "NaN", "nan"):
        return None
    v = float(value)
    if not math.isfinite(v):
        raise ValueError("Unexpected non-finite source quantity")
    return v


def play_key(r):
    return (r["game_id"], int(r["play_id"]))


def personnel_vs_dropback(pbp, participation):
    panel = {}
    target = Counter()
    players = set()
    routes = Counter()
    coverage = Counter()
    pending = set()
    with gzip.open(pbp, "rt") as s:
        for r in csv.DictReader(s):
            if (
                r["season_type"] != "REG"
                or r["qb_dropback"] != "1"
                or r["two_point_attempt"] == "1"
                or r["play_type"] not in {"pass", "run"}
            ):
                continue
            k = play_key(r)
            team = franchise(r["posteam"])
            q = r["passer_player_id"]
            receiver = r["receiver_player_id"]
            if k in panel:
                raise ValueError("Duplicate qualifying PBP game/play")
            if not team or not q:
                target["dropbacks_missing_offense_or_passer"] += 1
            if receiver and team:
                target["named_receiver_targets"] += 1
                players.add((k[0], team, receiver))
            panel[k] = (team, q, receiver)
            pending.add(k)
    with participation.open() as s:
        for r in csv.DictReader(s):
            k = r["nflverse_game_id"], int(r["play_id"])
            if k not in panel:
                continue
            if k not in pending:
                raise ValueError("Duplicate charting identity on PBP dropback")
            pending.remove(k)
            team, q, receiver = panel[k]
            if franchise(r["possession_team"]) != team:
                target["team_disagreement"] += 1
                continue
            ids = {x for x in r["offense_players"].split(";") if x}
            label = r["route"].strip()
            zone = r["defense_man_zone_type"].strip()
            target["joined_dropbacks"] += 1
            if q and q in ids:
                target["named_qb_on_field"] += 1
            if numeric(r["time_to_throw"]) is not None and q and q in ids:
                target["named_qb_observed_play_time_to_throw"] += 1
            if r["was_pressure"] in {"TRUE", "FALSE"}:
                target["pressure_flag_known"] += 1
            if zone and zone.upper() not in {"NA", "UNKNOWN", "UNDEFINED"}:
                coverage[zone] += 1
            if r["defense_coverage_type"] and r["defense_coverage_type"].upper() not in {
                "NA",
                "UNKNOWN",
                "UNDEFINED",
            }:
                target["reported_coverage_type"] += 1
            if receiver and receiver in ids:
                target["named_target_on_field"] += 1
                if label and label.upper() not in {"NA", "UNKNOWN", "UNDEFINED"}:
                    target["named_target_with_single_play_route"] += 1
                    routes[label] += 1
    target["unmatched_dropbacks"] = len(pending)
    target["eligible_dropbacks"] = len(panel)
    target["games"] = len({r[0] for r in panel})
    target["target_player_team_games"] = len(players)
    return dict(
        metrics=dict(target),
        man_zone_values=dict(coverage),
        targeted_route_categories=len(routes),
        individual_all_route_denominators=0,
        verified_yards_per_route_run=0,
        defender_assignments=0,
        evidence="FTN Data via nflverse, CC BY-SA 4.0. A single charted target route on a play and the offensive lineup cannot assign every eligible receiver a route run.",
    )

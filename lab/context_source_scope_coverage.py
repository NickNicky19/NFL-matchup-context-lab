"""Exact 2026 player-game linkage, observed metrics, named pressure and line reports."""

import csv
import gzip
import json
from collections import Counter, defaultdict
from .environment_db import franchise
from .context_source_scope_participation import numeric
from .context_source_scope_exposure import LINE


def profile(population, data):
    u = set(population) | set(data)
    known = {k for k, v in data.items() if v is not None}
    zero = {k for k in known if data[k] == 0}
    return dict(
        comparison_population=len(population),
        source_keys=len(data),
        union=len(u),
        exact_known=len(known),
        union_missing=len(u - known),
        population_exact_known=len(set(population) & known),
        source_only=len(set(data) - set(population)),
        population_without_source=len(set(population) - set(data)),
        explicit_zero=len(zero),
        positive=sum(data[k] > 0 for k in known),
        negative=sum(data[k] < 0 for k in known),
        games_known=len({k[0] for k in known}),
        players_known=len({k[2] for k in known}),
        historical_cutoff_available=0,
    )


def source_facts(db, external, periods, games):
    factlist = list(db.execute("SELECT event,team,gsis,kind,metrics,revision,source_row FROM player_fact"))
    by_source = {(r["revision"], r["source_row"]): r for r in factlist}
    current = {k: v for k, v in games.items() if v["week"] <= 12}
    passing = {}
    rushing = {}
    defensive = {}
    snap = {}
    for r in periods:
        event, team, opp, player = r["event"], franchise(r["team"]), franchise(r["opponent"]), r["gsis_id"]
        game = current.get(event)
        if (
            not player
            or not game
            or {team, opp} != {game["away"], game["home"]}
            or r["week"] != game["week"]
        ):
            raise ValueError("Period player fixture does not match scheduled event")
        k = (event, team, player)
        totals = r["periods"]["FULL"]
        if totals["pass_att"] > 0:
            passing[k] = totals["pass_att"]
        if totals["rush_att"] > 0:
            rushing[k] = totals["rush_att"]
    ngs = {}
    ngs_den = {}
    for r in factlist:
        if r["kind"] == "ngs_passing":
            k = (r["event"], r["team"], r["gsis"])
            m = json.loads(r["metrics"])
            ngs[k] = m["avg_time_to_throw"]
            ngs_den[k] = m["attempts"]
    for r in db.execute("SELECT * FROM player_native WHERE kind='snap_counts'"):
        b = by_source.get((r["revision"], r["source_row"]))
        m = json.loads(r["metrics"])
        if b:
            k = (r["event"], r["team"], b["gsis"])
            snap[k] = dict(m, position=r["position"])
            if m["defense_snaps"] is not None and m["defense_snaps"] > 0:
                defensive[k] = m["defense_snaps"]
    out = {"average_time_to_throw_seconds": profile(passing, ngs)}
    out["average_time_to_throw_seconds"]["positive_attempt_denominator_matches"] = sum(
        ngs_den[k] == passing[k] for k in ngs_den.keys() & passing.keys()
    )
    out["average_time_to_throw_seconds"]["denominator_compare_keys"] = len(ngs_den.keys() & passing.keys())
    flags = defaultdict(dict)
    unbound = Counter()
    inputs = {
        "pfr_rush": (
            "advstats_week_rush_2026.csv.gz",
            [
                "carries",
                "rushing_yards_before_contact",
                "rushing_yards_after_contact",
                "rushing_yards_after_contact_avg",
                "rushing_broken_tackles",
            ],
        ),
        "pfr_def": (
            "advstats_week_def_2026.csv.gz",
            ["def_pressures", "def_times_hitqb", "def_times_hurried", "def_times_blitzed", "def_sacks"],
        ),
        "pfr_pass": (
            "advstats_week_pass_2026.csv.gz",
            ["times_pressured", "times_pressured_pct", "times_hurried", "times_hit", "times_sacked"],
        ),
    }
    for kind, (name, fields) in inputs.items():
        with gzip.open(external / name, "rt") as stream:
            for i, r in enumerate(csv.DictReader(stream), 2):
                if r["game_type"] != "REG" or r["game_id"] not in current:
                    continue
                b = by_source.get((name, i))
                team = franchise(r["team"])
                if not b:
                    unbound[kind] += 1
                    continue
                if (
                    b["event"] != r["game_id"]
                    or team != b["team"]
                    or b["kind"] != kind
                    or {franchise(r["opponent"]), team}
                    != {current[b["event"]]["home"], current[b["event"]]["away"]}
                ):
                    raise ValueError("PFR game and source-row identity disagree")
                k = (b["event"], team, b["gsis"])
                for f in fields:
                    if k in flags[f]:
                        raise ValueError("Duplicate exact field revision")
                    flags[f][k] = numeric(r[f])
        denom = passing if kind == "pfr_pass" else rushing if kind == "pfr_rush" else defensive
        for f in fields:
            out[f] = dict(profile(denom, flags[f]), unresolved_raw_ids=unbound[kind])
    matched = {
        k
        for k in set(rushing) & set(flags["carries"])
        if flags["carries"][k] == rushing[k] and rushing[k] > 0
    }
    out["rushing_yards_after_contact"]["exact_positive_carry_denominator"] = len(matched)
    out["rushing_yards_after_contact"]["contact_yards_known_with_exact_carries"] = sum(
        flags["rushing_yards_after_contact"][k] is not None for k in matched
    )
    # PBP hit credits are individual published keys. An uncredited player receives no invented zero.
    hits = defaultdict(set)
    pb = Counter()
    qbs = set()
    events = set()
    with gzip.open(external / "play_by_play_2026.csv.gz", "rt") as s:
        for r in csv.DictReader(s):
            ev = r["game_id"]
            t = franchise(r["defteam"])
            if (
                ev not in current
                or r["season_type"] != "REG"
                or r["play_type"] not in {"pass", "run"}
                or r["two_point_attempt"] == "1"
            ):
                continue
            if r["qb_dropback"] == "1":
                pb["matching_2026_dropback_definition"] += 1
                pb["matching_2026_named_receiver_targets"] += int(
                    bool(r["receiver_player_id"] and r["posteam"])
                )
            if r["qb_hit"] != "1":
                continue
            if t not in (current[ev]["home"], current[ev]["away"]):
                raise ValueError("Named hit crosses event")
            ids = set(filter(None, [r["qb_hit_1_player_id"], r["qb_hit_2_player_id"]]))
            pb["hit_plays"] += 1
            pb["with_named_defender"] += int(bool(ids))
            for player in ids:
                hits[ev, t, player].add(r["play_id"])
            if r["passer_player_id"] and ids:
                qbs.add((ev, franchise(r["posteam"]), r["passer_player_id"]))
                events.add(ev)
    matched_hits = set(hits) & {k for k, v in flags["def_pressures"].items() if v is not None}
    pressure = dict(
        pb,
        named_defender_game_keys=len(hits),
        passer_game_keys=len(qbs),
        games_with_named_passer_and_defender=len(events),
        hit_keys_with_known_pfr_pressures=len(matched_hits),
        hit_keys_outside_pfr_pressure=len(set(hits) - matched_hits),
        hit_keys_with_positive_pfr_pressure=sum(flags["def_pressures"][k] > 0 for k in matched_hits),
        same_hit_count_across_products=sum(
            flags["def_times_hitqb"].get(k) == len(hits[k]) for k in matched_hits
        ),
        direct_defender_to_blocker_assignments=0,
    )
    return out, pressure, snap


def offensive_line(db, hist, games, snaps, line_state):
    roster = defaultdict(set)
    depth = defaultdict(set)
    unidentified = Counter()
    states = defaultdict(set)
    roles = defaultdict(set)
    by_side = {(g["week"], team): e for e, g in games.items() for team in [g["home"], g["away"]]}
    for r in db.execute("SELECT * FROM roster"):
        event = by_side.get((r["week"], r["team"]))
        if not event or not r["gsis"]:
            continue
        k = event, r["team"], r["gsis"]
        roster[k].add(r["position"])
        roles[k].add(r["position"])
    for r in db.execute("SELECT * FROM depth_pick"):
        if r["rank"] != "1":
            continue
        if not r["gsis"]:
            unidentified["source_rank1_without_gsis"] += 1
            continue
        k = r["event"], r["team"], r["gsis"]
        depth[k].add(r["position"])
        roles[k].add(r["position"])
    injury = {}
    updates = Counter()
    for r in hist.execute("SELECT * FROM injury_report WHERE season IN(2024,2025,2026)"):
        year = r["season"]
        updates[year, "reports"] += 1
        updates[year, "source_updated"] += int(bool(r["source_updated_at"]))
        updates[year, "authenticated_asof"] += int(bool(r["pregame_availability"]))
        k = (r["event_id"], franchise(r["team"]), r["gsis_id"])
        if (
            year != 2026
            or k[0] not in games
            or not k[2]
            or (r["position"] not in LINE and k not in roster and k not in depth)
        ):
            continue
        roles[k].add(r["position"])
        states[k].add((r["report_status"], r["practice_status"]))
        injury[k] = True
    for k, m in snaps.items():
        if m["position"] in LINE:
            roles[k].add(m["position"])
    records = []
    for week in sorted({g["week"] for g in games.values()}):
        l = {k for k in roles if games[k[0]]["week"] == week}
        d = l & depth.keys()
        r = l & roster.keys()
        i = l & injury.keys()
        played = {k for k in l if k in snaps and (snaps[k]["offense_snaps"] or 0) > 0}
        records.append(
            dict(
                week=week,
                teams=len({k[1] for k in l}),
                union_ol_player_team_games=len(l),
                rostered=len(r),
                reported_first_depth_rank=len(d),
                first_rank_official_report=len(d & i),
                first_rank_positive_offensive_snaps=len(d & played),
                first_rank_no_snap_record=sum(k not in snaps for k in d),
                first_rank_explicit_zero_offensive_snaps=sum(
                    k in snaps and snaps[k]["offense_snaps"] == 0 for k in d
                ),
                any_injury_or_practice_report=len(i),
                first_rank_reported_out=sum(any(s == "Out" for s, p in states[k]) for k in d & i),
                independently_authenticated_ol_unavailable_at_wednesday=0,
                source_rank1_at_wednesday_later_vintage=len(d),
            )
        )
    prior = Counter()
    for e, g in games.items():
        if g["week"] > 12:
            continue
        for t in (g["away"], g["home"]):
            earlier = [
                other
                for other in games.values()
                if t in (other["home"], other["away"]) and other["kickoff"] < g["cutoff"]
            ]
            if not earlier:
                continue
            prev = max(earlier, key=lambda x: x["kickoff"])
            top, state = line_state.get((prev["game_id"], t), (None, None))
            if top is None:
                continue
            prior["eligible_team_games"] += 1
            for player in top:
                k = e, t, player
                prior["prior_top_five_player_team_games"] += 1
                offense = snaps.get(k, {}).get("offense_snaps")
                label = (
                    "missing_target_snap_row"
                    if offense is None
                    else "recorded_positive"
                    if offense > 0
                    else "recorded_zero"
                )
                prior[label] += 1
                if k in states:
                    prior[label + "_with_weekly_injury_or_practice_report"] += 1
                    if any(s == "Out" for s, p in states[k]):
                        prior[label + "_reported_out"] += 1
                if k not in roster:
                    prior[label + "_outside_same_team_ol_roster"] += 1
                if k in depth:
                    prior[label + "_also_listed_first_on_source_depth"] += 1
    return dict(
        weeks=records,
        previous_line_actual_followup=dict(prior),
        source_exclusions=dict(unidentified),
        injury_sources=[
            dict(
                season=y,
                reports=updates[y, "reports"],
                source_modified=updates[y, "source_updated"],
                original_availability=updates[y, "authenticated_asof"],
            )
            for y in (2024, 2025, 2026)
        ],
    )

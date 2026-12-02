"""Descriptive, outcome-aware analyses for the locked environmental study."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import random
from statistics import mean
from .environment_db import start_utc
from .environment_weather import clock, km_between


def contrast(seasons, name, unit, comparisons, n_groups, period, scope):
    """Resample complete season blocks; preserve both groups in each sampled block."""
    by_season = []
    for season in seasons:
        groups = comparisons.get(season, [[], []])
        by_season.append([sum(groups[0]), len(groups[0]), sum(groups[1]), len(groups[1])])

    def measure(blocks):
        a, na, b, nb = map(sum, zip(*blocks))
        if na and (n_groups == 1 or nb):
            return a / na - (b / nb if n_groups == 2 else 0)
        return None

    value = measure(by_season)
    rng = random.Random(20261202)
    draws = []
    for _ in range(10000):
        estimate = measure(rng.choices(by_season, k=len(by_season)))
        if estimate is not None:
            draws.append(estimate)
    draws.sort()
    q = lambda frac: round(draws[round(frac * (len(draws) - 1))], 3) if draws else None
    a, b = sum(row[1] for row in by_season), sum(row[3] for row in by_season)
    return {"comparison": name, "category": unit, "seasons": period, "sample_a": a,
            "sample_b": b if n_groups == 2 else None, "difference": round(value, 3) if value is not None else None,
            "lower_95": q(.025), "upper_95": q(.975), "season_blocks": len(seasons),
            "denominator": scope, "status": "Retrospective"}


def historical_contrasts(schedule):
    period = [row for row in schedule if row["game_type"] == "REG" and 2017 <= int(row["season"]) <= 2025
              and row["away_score"] != "" and row["home_score"] != ""]
    years = range(2017, 2026)
    output = []
    for method in ("wind", "roof"):
        for market in (False, True):
            groups = defaultdict(lambda: [[], []])
            for g in period:
                side = None
                if method == "wind" and g["roof"] in {"outdoors", "open"} and g["wind"]:
                    speed = float(g["wind"])
                    if speed >= 15:
                        side = 0
                    elif 0 <= speed <= 7:
                        side = 1
                if method == "roof":
                    if g["roof"] in {"closed", "dome"}:
                        side = 0
                    elif g["roof"] == "outdoors":
                        side = 1
                if side is None or market and not g["total_line"]:
                    continue
                total = int(g["home_score"]) + int(g["away_score"])
                y = total - (float(g["total_line"]) if market else 0)
                groups[int(g["season"])][side].append(y)
            output.append(contrast(years, "Wind of 15+ vs 0–7 mph" if method == "wind" else
                                   "Dome or closed vs outdoors code",
                                   "Score minus reported total line" if market else "Combined points",
                                   groups, 2, "2017–2025", "Completed regular-season games"))
    pairs, team_seasons = defaultdict(list), defaultdict(lambda: [[], []])
    for g in period:
        if g["location"] != "Home":
            continue
        s = int(g["season"])
        home, away = g["home_team"], g["away_team"]
        a, b = int(g["home_score"]), int(g["away_score"])
        pairs[s, tuple(sorted([home, away]))].append((home, a - b))
        team_seasons[s, home][0].append(a)
        team_seasons[s, away][1].append(b)
    groups = defaultdict(lambda: [[], []])
    for (season, _), fixtures in pairs.items():
        if len(fixtures) == 2 and fixtures[0][0] != fixtures[1][0]:
            groups[season][0].append(mean(row[1] for row in fixtures))
    output.append(contrast(years, "Home margin in reverse fixtures", "Home margin points", groups, 1,
                           "2017–2025", "Matched same-season home-and-away pairs"))
    groups = defaultdict(lambda: [[], []])
    for (season, _), (home, away) in team_seasons.items():
        if season >= 2023 and home and away:
            groups[season][0].append(mean(home) - mean(away))
    output.append(contrast(range(2023, 2026), "Within-team home minus away", "Team points per game",
                           groups, 1, "2023–2025", "Team-seasons, games at home or away"))
    return output


def context_splits(db):
    team_games = defaultdict(list)
    for row in db.execute("""SELECT g.*, w.temperature_f, w.wind_mph FROM games g
                             JOIN schedule_weather w USING(game_id)
                             WHERE home_points IS NOT NULL AND away_points IS NOT NULL"""):
        for side, other in (("home", "away"), ("away", "home")):
            con = [side.title() if row["location"] == "Home" else "Neutral site" if row["location"] == "Neutral"
                   else "Location unknown"]
            if row["schedule_roof"]:
                con.append("Roof code · " + row["schedule_roof"])
            rest = row[side + "_rest"]
            if rest is not None:
                con.append("Rest ≤6 days" if rest <= 6 else "Rest 7 days" if rest == 7 else "Rest ≥8 days")
            if row["schedule_roof"] in {"outdoors", "open"} and row["wind_mph"] is not None:
                speed = row["wind_mph"]
                con.append("Wind ≥15 mph" if speed >= 15 else "Wind 0–7 mph" if speed <= 7 else "Wind 8–14 mph")
            for field in con:
                team_games[row["season"], row[side], field].append((row[side + "_points"], row[other + "_points"]))
    return [{"season": season, "team": team, "context_type": con, "games": len(g),
             "points_scored": round(mean(x for x, _ in g), 3),
             "points_allowed": round(mean(y for _, y in g), 3),
             "margin": round(mean(x-y for x, y in g), 3), "status": "Retrospective"}
            for (season, team, con), g in sorted(team_games.items())]


def workload(db):
    output = []
    for category, numerator, denominator in (("Passing yards", "passing_yards", "attempts"),
            ("Rushing yards", "rushing_yards", "carries"), ("Receiving yards", "receiving_yards", "targets")):
        # Fields are constant strings from the three explicit contracts.
        q = f"""SELECT g.season,p.team,p.position, COUNT(*) AS records,
               SUM(CASE WHEN p.{denominator}=0 THEN 1 ELSE 0 END) AS zero_volume,
               SUM(CASE WHEN p.{denominator} IS NULL OR (p.{denominator}>0 AND p.{numerator} IS NULL)
                   THEN 1 ELSE 0 END) AS incomplete,
               SUM(CASE WHEN p.{denominator}>0 AND p.{numerator} IS NOT NULL THEN 1 ELSE 0 END) AS eligible,
               SUM(CASE WHEN p.{denominator}>0 AND p.{numerator} IS NOT NULL THEN p.{denominator} END) AS volume,
               SUM(CASE WHEN p.{denominator}>0 AND p.{numerator} IS NOT NULL THEN p.{numerator} END) AS production,
               COUNT(DISTINCT CASE WHEN p.{denominator}>0 AND p.{numerator} IS NOT NULL THEN p.game_id END) AS games
               FROM player_game p JOIN games g USING(game_id) WHERE position IN ('QB','RB','FB','TE','WR')
               GROUP BY g.season, p.team, p.position ORDER BY g.season,p.team,p.position"""
        for row in db.execute(q):
            vals = dict(row)
            output.append(dict(vals, category=category, denominator=denominator,
                        per_opportunity=round(vals["production"]/vals["volume"], 4) if vals["volume"] else None,
                        status="Retrospective" if vals["volume"] else "Unsupported"))
    return output


def personnel(db):
    q = """SELECT season, team, position, count(*) AS reports, COUNT(DISTINCT gsis_id) AS players,
           SUM(CASE WHEN report_status IS NOT NULL THEN 1 ELSE 0 END) AS with_designation,
           SUM(CASE WHEN LOWER(report_status)='out' THEN 1 ELSE 0 END) AS reported_out,
           SUM(CASE WHEN practice_status IS NOT NULL THEN 1 ELSE 0 END) AS with_practice,
           SUM(CASE WHEN event_id IS NOT NULL THEN 1 ELSE 0 END) AS linked,
           SUM(CASE WHEN source_updated_at IS NOT NULL THEN 1 ELSE 0 END) AS dated_reports
           FROM injury_report GROUP BY season,team,position ORDER BY season,team,position"""
    return [dict(r, status="Retrospective") for r in db.execute(q)]


def station_context(schedule, measurements, center):
    """Nearest pre-kickoff standard ASOS report within 60 minutes for MetLife games."""
    valid = []
    for r in measurements:
        if r["station"] == "TEB":
            valid.append((datetime.fromisoformat(r["valid"]).replace(tzinfo=timezone.utc), r))
    result = []
    for game in schedule:
        if not (game["stadium_id"] == "NYC01" and game["stadium"] == "MetLife Stadium" and
                game["season"] == "2026" and game["game_type"] == "REG" and int(game["week"]) <= 12):
            continue
        kickoff = clock(start_utc(game))
        prior = [(t, r) for t, r in valid if timedelta(0) <= kickoff - t <= timedelta(hours=1)]
        if not prior:
            result.append({"event": game["espn"], "week": int(game["week"]), "season": 2026, "status": "Missing"})
            continue
        t, row = max(prior, key=lambda x: x[0])
        def value(key):
            return float(row[key]) if row[key] not in {"M", "", "T"} else None
        dist = km_between(*center, float(row["lat"]), float(row["lon"]))
        result.append({"event": game["espn"], "season": 2026, "week": int(game["week"]),
                       "team": canonical_venue_team(game["home_team"]), "opponent": canonical_venue_team(game["away_team"]),
                       "venue": game["stadium"], "station": "KTEB", "distance_km": round(dist, 2),
                       "observed_at": t.isoformat(), "kickoff": kickoff.isoformat(), "temperature_f": value("tmpf"),
                       "apparent_f": value("feel"), "humidity_pct": value("relh"), "wind_knots": value("sknt"),
                       "gust_knots": value("gust"), "direction_deg": value("drct"),
                       "precip_in_previous_hour": value("p01i"), "precip_state": "Trace" if row["p01i"] == "T"
                       else "Unknown" if value("p01i") is None else "Measured",
                       "schedule_had_temp_wind": bool(game["temp"] and game["wind"]),
                       "status": "Retrospective"})
    return result


def canonical_venue_team(team):
    return "LAR" if team == "LA" else team

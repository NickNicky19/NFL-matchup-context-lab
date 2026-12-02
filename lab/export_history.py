"""Descriptive, native-evidence summaries. Only earlier completed weeks enter an as-of rank."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
import math

SKILL_POSITIONS = ("QB", "RB", "WR", "TE")
ROLE_CATEGORIES = {
    "QB": ("pass_att", "pass_cmp", "pass_yd", "pass_td", "pass_int", "rush_yd"),
    "RB": ("rush_att", "rush_yd", "rec", "rec_yd", "rush_rec_yd"),
    "WR": ("rec", "rec_yd", "rush_rec_yd"),
    "TE": ("rec", "rec_yd"),
}
DENOMINATORS = {
    "pass_att": "off_snp", "pass_cmp": "pass_att", "pass_yd": "pass_att",
    "pass_td": "pass_att", "pass_int": "pass_att", "rush_att": "off_snp",
    "rush_yd": "rush_att", "rec": "rec_tgt", "rec_yd": "rec_tgt",
    "rush_rec_yd": "rush_att+rec_tgt",
}
COUNT_CATEGORIES = {"pass_att", "pass_cmp", "pass_td", "pass_int", "rush_att", "rec"}


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def normalized(team):
    return {"LA": "LAR", "JAC": "JAX", "WSH": "WAS"}.get(team, team)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Required explicit source clock is missing")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError(f"Source clock has no offset: {value}")
    return result


def event_map(games):
    result = {}
    for game in games:
        event = str(game["id"])
        if (not event.isdecimal() or event in result or not game.get("away") or not game.get("home")
                or normalized(game["away"]) == normalized(game["home"])):
            raise ValueError(f"Invalid or duplicate event {event}")
        timestamp(game["kickoff"])
        result[event] = game
    return result


def identify(player, games, season, week):
    """Bind both sides and declared home/away; reject ambiguous/missing source IDs."""
    event = str(player["game_id"])
    team, opp = normalized(player.get("team")), normalized(player.get("opp"))
    game = games.get(event)
    if (not player.get("id") or not game or not team or team == opp
            or {team, opp} != {normalized(game["home"]), normalized(game["away"])}):
        raise ValueError(f"Unbound source player/event in {season} W{week}: {event}")
    designated_home = normalized(game["home"]) == team
    if isinstance(player.get("home"), bool) and player["home"] != designated_home:
        raise ValueError(f"Home designation conflict for {event}")
    return {
        "season": season, "week": week, "event": event, "player": player["name"],
        "player_id": str(player["id"]), "team": team, "opponent": opp, "position": player["pos"],
    }


def observed_stats(player):
    stats = player.get("st") or {}
    presence = stats.get("_presence")
    if presence is None:
        return stats
    native = (presence.get("original_row") or {}).get("stats")
    if isinstance(native, dict):
        return native
    # If present, a malformed snapshot must not license sparse-zero assumptions.
    return {}


def ratio(value, exposure):
    if not number(value) or not number(exposure) or exposure <= 0:
        return None
    return round(value / exposure, 5)


def category_pair(stats, category):
    if category == "rush_rec_yd":
        values = [stats.get(k) for k in ("rush_yd", "rec_yd")]
        denominators = [stats.get(k) for k in ("rush_att", "rec_tgt")]
        actual = sum(values) if all(number(item) for item in values) else None
        opps = sum(denominators) if all(number(v) and v >= 0 for v in denominators) else None
    else:
        actual, opps = stats.get(category), stats.get(DENOMINATORS[category])
    if not number(actual) or category in COUNT_CATEGORIES and actual < 0:
        actual = None
    if not number(opps) or opps <= 0 or category in COUNT_CATEGORIES and actual is not None and actual > opps:
        opps = None
    return actual, opps


def participation(stats):
    if any(number(stats.get(key)) and stats[key] > 0 for key in ("gp", "off_snp")):
        return "Positive appearance evidence"
    return "Appearance unresolved"


def rank(records, group_by, key, dest, *, descending):
    """Standard competition ranks, preserving exact ties at public display precision."""
    groups = defaultdict(list)
    for row in records:
        row[dest] = None
        if number(row[key]):
            groups[tuple(row[g] for g in group_by)].append(row)
    for group in groups.values():
        group.sort(key=lambda row: row[key], reverse=descending(group[0]))
        previous = None
        current = 0
        for index, row in enumerate(group, 1):
            if row[key] != previous:
                current, previous = index, row[key]
            row[dest] = current


@dataclass
class Allowed:
    appearances: int = 0
    known: int = 0
    raw_total: float = 0
    paired: int = 0
    paired_total: float = 0
    opportunities: float = 0

    def add(self, value, exposure):
        self.appearances += 1
        if value is not None:
            self.known += 1
            self.raw_total += value
            if exposure is not None:
                self.paired += 1
                self.paired_total += value
                self.opportunities += exposure


def current_rankings(teams, allowed, scoring_history, schedule_residual, season, week):
    defense, offense = [], []
    for team in sorted(teams):
        for position, categories in ROLE_CATEGORIES.items():
            for category in categories:
                a = allowed[team, position, category]
                defense.append({
                    "season": season, "week": week, "team": team, "position": position,
                    "category": category, "allowed_mean": ratio(a.raw_total, a.known),
                    "per_opportunity": ratio(a.paired_total, a.opportunities),
                    "denominator": DENOMINATORS[category], "known_outcomes": a.known,
                    "appearances": a.appearances, "paired": a.paired, "opportunities": a.opportunities,
                    "status": "Retrospective" if a.paired else "Insufficient evidence",
                })
        prior = scoring_history[team]
        residuals = schedule_residual[team]
        offense.append({
            "season": season, "week": week, "team": team, "games": len(prior),
            "points_for": ratio(sum(pf for pf, _ in prior), len(prior)),
            "points_allowed": ratio(sum(pa for _, pa in prior), len(prior)),
            "allowed_residual": ratio(sum(residuals), len(residuals)),
            "opponent_baselines": len(residuals),
            "status": "Retrospective" if prior else "Insufficient evidence",
        })
    low_or_interceptions = lambda row: row["category"] == "pass_int"
    rank(defense, ("position", "category"), "allowed_mean", "rank", descending=low_or_interceptions)
    rank(defense, ("position", "category"), "per_opportunity", "rate_rank", descending=low_or_interceptions)
    rank(offense, (), "points_for", "offense_rank", descending=lambda _: True)
    rank(offense, (), "points_allowed", "defense_rank", descending=lambda _: False)
    return defense, offense


def game_rows(games, season, week):
    result = []
    for event, g in games.items():
        final = g.get("state") == "post" and number(g.get("home_score")) and number(g.get("away_score"))
        result.append({
            "season": season, "week": week, "event": event, "team": normalized(g["home"]),
            "opponent": normalized(g["away"]), "venue": g.get("venue"), "kickoff": g["kickoff"],
            "home_points": g["home_score"] if final else None, "away_points": g["away_score"] if final else None,
            "status": "Final" if final else {"pre": "Scheduled", "in": "In progress"}.get(g.get("state"), "Unresolved"),
        })
    return result


def summarize_history(teams, weeklies, season, current_week, emit):
    allowed = defaultdict(Allowed)
    scoring_history, schedule_residual = defaultdict(list), defaultdict(list)
    retained_rows = 0
    for week in range(1, current_week + 1):
        defense, offense = current_rankings(teams, allowed, scoring_history, schedule_residual, season, week)
        emit("defense", week, defense)
        emit("offense", week, offense)
        if week == current_week:
            break
        body = weeklies[week]
        games = event_map(body["games"])
        finals = [g for g in game_rows(games, season, week) if g["status"] == "Final"]
        if len(finals) != len(games):
            raise ValueError(f"Incomplete retained game outcomes in W{week}; hold previous release")
        emit("games", week, finals)
        pending_scores = []
        for g in finals:
            for team, opp, pf, pa in [(g["team"], g["opponent"], g["home_points"], g["away_points"]),
                                      (g["opponent"], g["team"], g["away_points"], g["home_points"])]:
                if team not in teams:
                    raise ValueError(f"Unmapped franchise {team}")
                opponent_prior = scoring_history[opp]
                if len(opponent_prior) >= 3:
                    offensive_mean = sum(p for p, _ in opponent_prior) / len(opponent_prior)
                    schedule_residual[team].append(pa - offensive_mean)
                pending_scores.append((team, pf, pa))
        for team, pf, pa in pending_scores:
            scoring_history[team].append((pf, pa))
        rows, seen = [], set()
        for p in body["players"]:
            if p["pos"] not in SKILL_POSITIONS:
                continue
            ident = identify(p, games, season, week)
            key = (ident["event"], ident["player_id"])
            if key in seen:
                raise ValueError(f"Duplicate native player-game {key}")
            seen.add(key)
            stats = observed_stats(p)
            status = participation(stats)
            snap, team_snap = stats.get("off_snp"), stats.get("tm_off_snp")
            share = ratio(snap, team_snap)
            if share is not None and not 0 <= share <= 1:
                share = None
            opportunities = [stats.get(k) for k in ("pass_att", "rush_att", "rec_tgt")]
            history = {**ident, "snap_share": share, "participation": status,
                       "pass_opportunities": opportunities[0], "rush_opportunities": opportunities[1],
                       "receiving_opportunities": opportunities[2], "status": "Retrospective"}
            for category in ("pass_yd", "rush_yd", "rec_yd"):
                value, exposure = category_pair(stats, category)
                history[f"{category}_rate"] = ratio(value, exposure)
            rows.append(history)
            if status == "Positive appearance evidence":
                for category in ROLE_CATEGORIES[p["pos"]]:
                    value, exposure = category_pair(stats, category)
                    allowed[ident["opponent"], p["pos"], category].add(value, exposure)
        retained_rows += len(rows)
        emit("history", week, rows)
    return retained_rows

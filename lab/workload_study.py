"""Fixed player/workload and defense estimators. A week is scored before learning its rows."""
from collections import defaultdict
from dataclasses import dataclass, field
from math import fsum
from statistics import fmean

from .evaluate import instant
from .reproduce_rates import numeric


VOLUME = {"QB": "attempts", "RB": "carries", "WR": "targets", "TE": "targets"}
YARDS = {"QB": "passing_yards", "RB": "rushing_yards", "WR": "receiving_yards", "TE": "receiving_yards"}
RATE = {"pass_accuracy_rate": ("completions", "attempts"), "rush_efficiency": ("rushing_yards", "carries"),
        "catch_rate": ("receptions", "targets"), "receiving_efficiency": ("receiving_yards", "targets")}
CATEGORIES = {"QB": ("attempts", "passing_yards", "pass_accuracy_rate"),
              "RB": ("carries", "rushing_yards", "rush_efficiency"),
              "WR": ("targets","receiving_yards","receptions","catch_rate","receiving_efficiency"),
              "TE": ("targets","receiving_yards","receptions","catch_rate","receiving_efficiency")}
MEAN = "player-mean-v1"
RECENT = "recent-three-v1"
SPLIT = "volume-times-rate-v1"
RAW = "defense-raw-v1"
PER_OPP = "defense-per-opportunity-v1"
RESID = "defense-residual-v1"
PEER = "defense-recent-peer-v1"
ROLE_P = "threshold-role-empirical-v1"
PLAYER_P = "threshold-player-empirical-v1"
PREREG_COMMIT = "89f593087592f93b7d79c4a935042b68b5b71900"


def value(stats, key):
    if key in RATE:
        a, b = RATE[key]
        v, n = value(stats, a), value(stats, b)
        if v is None or n is None or n <= 0 or (a in ("completions", "receptions") and v > n):
            return None
        return v / n
    x = stats.get(key)
    if numeric(x) and (key.endswith("yards") or x >= 0):
        return x
    return None


def offensive_use(row):
    return any((value(row, k) or 0) > 0 for k in ("attempts", "carries", "targets", "receptions"))


def series(rows, key):
    return [v for row in rows if (v := value(row, key)) is not None]


def base_estimators(rows, role, cat):
    y = series(rows, cat)
    if len(y) < 3:
        return {}
    result = {MEAN: fmean(y), RECENT: fmean(y[-3:])}
    vol = VOLUME[role]
    if cat == vol:
        return result
    numerator, denominator = RATE.get(cat, (cat, vol))
    usable = [(x, n) for r in rows
              if (x := value(r,numerator)) is not None and (n := value(r,denominator)) is not None and n > 0
              and (numerator not in ("receptions","completions") or x <= n)]
    workload = series(rows, vol)
    if len(usable) >= 3 and len(workload) >= 3:
        rate = fsum(v for v, _ in usable) / fsum(n for _, n in usable)
        result[SPLIT] = rate if cat in RATE else fmean(workload[-3:]) * rate
    return result


@dataclass
class DefenseTotals:
    n: int = 0
    actual: float = 0
    opportunities: float = 0
    expected: float = 0
    games: set = field(default_factory=set)

    def add(self, event, y, opportunity=0, expected=0):
        self.n += 1
        self.actual += y
        self.opportunities += opportunity
        self.expected += expected
        self.games.add(event)


def shrink(ratio, games):
    if games < 3:
        return None
    return max(.75, min(1.25, 1 + (ratio - 1) * games / (games + 8)))


def team_factor(defense, league, by):
    if defense is None or league is None or len(defense.games) < 3:
        return None
    d, l = getattr(defense,by), getattr(league,by)
    if d <= 0 or l <= 0 or league.actual <= 0:
        return None
    return shrink(defense.actual / d / (league.actual / l), len(defense.games))


class SeasonState:
    def __init__(self, season, thresholds):
        self.season = season
        self.last_week = 0
        self.last_kickoff = None
        self.thresholds = thresholds
        self.players = defaultdict(list)
        self.latest = {}
        self.raw = defaultdict(DefenseTotals)
        self.per_opp = defaultdict(DefenseTotals)
        self.residual = defaultdict(DefenseTotals)
        self.peers = defaultdict(list)
        self.prevalence = defaultdict(lambda: [0,0])

    def forecast_week(self, week, schedules):
        if week != self.last_week + 1:
            raise ValueError("weekly forecasts require completed previous blocks")
        if any(g["season"] != self.season or g["week"] != week for g in schedules):
            raise ValueError("schedule outside target week/season")
        routes = {}
        for g in schedules:
            for team, opponent in ((g["home"],g["away"]),(g["away"],g["home"])):
                if team in routes or team == opponent:
                    raise ValueError("ambiguous team schedule")
                routes[team] = (g["game_id"],opponent)
        if self.last_kickoff and schedules and self.last_kickoff >= min(instant(g["kickoff"]) for g in schedules):
            raise ValueError("prior block overlaps the new week's kickoff")
        predictions = []
        for pid, (team, role, last_week) in sorted(self.latest.items()):
            if week-last_week > 4 or team not in routes:
                continue
            event, opp = routes[team]
            history = self.players[pid,team,role]
            volumes = series(history, VOLUME[role])
            recent_reduced = None if len(volumes)<4 else volumes[-1] < .5*fmean(volumes[-4:-1])
            for cat in CATEGORIES[role]:
                pts = base_estimators(history,role,cat)
                if MEAN in pts and cat not in RATE:
                    k, lg = (opp,role,cat), ("*",role,cat)
                    factors = {RAW: team_factor(self.raw.get(k), self.raw.get(lg), "n")}
                    if cat != VOLUME[role]:
                        factors[PER_OPP] = team_factor(self.per_opp.get(k), self.per_opp.get(lg), "opportunities")
                    res = self.residual.get(k)
                    if res and res.expected > 0:
                        factors[RESID] = shrink(res.actual/res.expected,len(res.games))
                    if volumes and (target_vol := fmean(volumes)) > 0:
                        selected = [x for x in self.peers.get(k,()) if x[0] >= week-4 and .5*target_vol <= x[2] <= 2*target_vol]
                        if selected:
                            factors[PEER] = shrink(fsum(x[3] for x in selected)/fsum(x[4] for x in selected),
                                                   len({x[1] for x in selected}))
                    for m, factor in factors.items():
                        if factor is not None:
                            pts[m] = pts[MEAN]*factor
                threshold = self.thresholds.get((role,cat))
                prob = {}
                if threshold is not None and MEAN in pts:
                    hist = series(history,cat)
                    over, total = self.prevalence[role,cat]
                    p = (over+1)/(total+2)
                    prob = {ROLE_P:p, PLAYER_P:(sum(v>threshold for v in hist)+8*p)/(len(hist)+8)}
                predictions.append(dict(season=self.season,week=week,event=event,player=pid,team=team,opponent=opp,
                                        role=role,category=cat,prior_games=len(history),prior_reduced=recent_reduced,
                                        points=pts,threshold=threshold,probabilities=prob))
        return predictions

    def learn(self, week, schedules, rows):
        if week != self.last_week + 1:
            raise ValueError("out of sequence")
        if any(g["season"] != self.season or g["week"] != week for g in schedules):
            raise ValueError("learning schedule outside the source week")
        events = {g["game_id"]: {g["home"],g["away"]} for g in schedules}
        pending = []
        active = set()
        ordered = sorted(rows, key=lambda r: (r["game_id"], r["team"], r["gsis_id"]))
        eligible = []
        for row in ordered:
            role, pid, team, opp, event = (row[k] for k in ("position", "gsis_id", "team", "opponent", "game_id"))
            if events.get(event) != {team, opp} or team == opp or not pid:
                raise ValueError("player/game identity mismatch")
            if role not in CATEGORIES or not offensive_use(row):
                continue
            if pid in active:
                raise ValueError("ambiguous GSIS identity within weekly block")
            active.add(pid)
            eligible.append(row)
        for row in eligible:
            role, pid, team, opp, event = (row[k] for k in ("position", "gsis_id", "team", "opponent", "game_id"))
            previous = self.players.get((pid,team,role),[])
            vols = series(previous,VOLUME[role])
            opportunity = value(row,VOLUME[role])
            for cat in CATEGORIES[role]:
                y = value(row,cat)
                if y is None:
                    continue
                thresh = self.thresholds.get((role,cat))
                if thresh is not None:
                    freq = self.prevalence[role,cat]
                    freq[0] += int(y>thresh)
                    freq[1] += 1
                if cat in RATE:
                    continue
                for k in ((opp,role,cat), ("*",role,cat)):
                    self.raw[k].add(event,y)
                    if opportunity is not None and opportunity>0 and (cat!="receptions" or y<=opportunity):
                        self.per_opp[k].add(event,y,opportunity)
                history = series(previous,cat)
                if len(history) >= 3 and (mu := fmean(history)) > 0:
                    key = (opp,role,cat)
                    self.residual[key].add(event,y,expected=mu)
                    if vols:
                        self.peers[key].append((week,event,fmean(vols),y,mu))
            pending.append((pid,team,role,row))
        for pid,team,role,row in pending:
            self.players[pid,team,role].append(row)
            self.latest[pid]=(team,role,week)
        for key, peers in self.peers.items():
            self.peers[key]=[x for x in peers if x[0]>=week-3]
        self.last_week=week
        if schedules:
            self.last_kickoff=max(instant(g["kickoff"]) for g in schedules)


def grade_label(pred, source_rows):
    r=source_rows.get((pred["event"],pred["player"],pred["team"]))
    if not r:
        return None,"missing player-game"
    if r["position"] != pred["role"]:
        return None,"role mismatch"
    if not offensive_use(r):
        return None,"offensive participation unresolved"
    y=value(r,pred["category"])
    return (y,"known") if y is not None else (None,"required component or denominator unavailable")


def comparisons(role,category):
    if category in RATE:
        return (RECENT,SPLIT)
    if category==VOLUME[role]:
        return (RECENT,RAW,RESID,PEER)
    return (RECENT,SPLIT,RAW,PER_OPP,RESID,PEER)

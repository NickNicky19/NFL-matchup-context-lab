"""Freeze fixed cross-season histories before joining the Section 78 outcomes."""

import argparse
import json
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .s78_prior_sources import GAMES, HISTORY, LABELS, OFFERS, ROOT, digest, dump, read_rows, registration, write_rows


FRAME_LINE = "original_external"
FRAME_STAT = "statistical_threshold"
FORECASTS = "forecasts.ndjson.gz"
GRADES = "grades.ndjson.gz"
METHODS = ["current", "last_only", *(f"{kind}_{k}" for k in (1, 2, 3)
                                        for kind in ("pooled", "decay", "shrink4")),
           "long_all", "league", "neutral", "provider"]


@dataclass(frozen=True)
class Sample:
    count: int = 0
    total: int = 0
    over: int = 0


def weighted(groups):
    active = [(sample, w) for sample, w in groups if sample.count and w]
    mass = sum(s.count * w for s, w in active)
    if not mass:
        return None
    return [sum(s.total * w for s, w in active) / mass,
            sum(s.over * w for s, w in active) / mass,
            mass**2 / sum(s.count * w*w for s, w in active)]


def seasonal_laws(current, older):
    """older starts with last season. Empty seasons stay represented."""
    out = {}
    if current.count >= 4:
        out["current"] = weighted([(current, 1)])
    if older and older[0].count >= 4:
        out["last_only"] = weighted([(older[0], 1)])
    if current.count < 4:
        return out
    for k in (1, 2, 3):
        seasons = older[:k]
        if len(seasons) != k or any(s.count == 0 for s in seasons):
            continue
        prior_n = sum(s.count for s in seasons)
        if prior_n < 4:
            continue
        out[f"pooled_{k}"] = weighted([(current, 1), *((s, 1) for s in seasons)])
        out[f"decay_{k}"] = weighted([(current, 2**k), *((s, 2**(k-i-1)) for i,s in enumerate(seasons))])
        # Integer weights preserve threshold-direction ties exactly.
        out[f"shrink4_{k}"] = weighted([(current, prior_n), *((s, 4) for s in seasons)])
    prior_n = sum(s.count for s in older)
    if prior_n >= 4:
        out["long_all"] = weighted([(current, prior_n), *((s, 4) for s in older)])
    return out


class History:
    def __init__(self, donors):
        self.player = defaultdict(list)
        self.league = defaultdict(list)
        self.seen = defaultdict(list)
        self.actual = {}
        self.years = set()
        for r in sorted(donors, key=lambda r: (r["season"], r["week"], r["game"], r["player"])):
            season, player, role, team = (r[x] for x in ("season","player","role","team"))
            self.years.add(season)
            key = r["game"], player
            if key in self.actual:
                raise ValueError("Nonunique player/game identity")
            self.actual[key] = r
            self.player[season,player,role].append(r)
            self.league[season,role].append(r)
            self.seen[season,player].append((r["week"],r["game"],team,role))

    @lru_cache(maxsize=100000)
    def sorted_known(self, season, week, player, role, team, cat):
        rows = self.player[season, player, role] if player is not None else self.league[season, role]
        values = sorted(r["values"][cat] for r in rows if r["week"] < week and
                        (team is None or r["team"] == team) and r["values"].get(cat) is not None)
        return values, sum(values)

    def sample(self, season, week, player, role, team, cat, line):
        values, total = self.sorted_known(season, week, player, role, team, cat)
        return Sample(len(values), total, len(values)-bisect_right(values, line))

    def estimates(self, o):
        y, w, p, role, team, c, l = (o[x] for x in ("season","week","player","role","team","category","line"))
        current = self.sample(y,w,p,role,team,c,l) if p else Sample()
        older = [self.sample(i,99,p,role,None,c,l) if p else Sample() for i in range(y-1,min(self.years)-1,-1)]
        predictions = seasonal_laws(current, older)
        league = self.sample(y,w,None,role,None,c,l)
        if league.count:
            predictions["league"] = weighted([(league,1)])
        predictions["neutral"] = [None,0.5,None]
        if o.get("provider") is not None:
            predictions["provider"] = [o["provider"],None,None]
        teams = self.seen.get((y-1,p), [])
        stratum = ("no_previous_offensive_record" if not teams else
                   "same_prior_franchise" if teams[-1][2] == team else "different_prior_franchise")
        return predictions, [current.count, *(s.count for s in older)], stratum

    def statistical_targets(self, schedule, cuts):
        by_week = defaultdict(list)
        for g in schedule:
            if 2023 <= g["season"] <= 2025 and g["week"] >= 5:
                by_week[g["season"],g["week"]].append(g)
        for (y,w), games in sorted(by_week.items()):
            teams = {}
            for game in games:
                for team in (game["away"], game["home"]):
                    if team in teams:
                        raise ValueError("Ambiguous weekly team schedule")
                    teams[team] = game["game"]
            for (year, p), records in sorted(self.seen.items()):
                if y != year:
                    continue
                previous = [r for r in records if r[0] < w]
                if not previous:
                    continue
                week, _, team, role = previous[-1]
                if week < w-4 or team not in teams:
                    continue
                for cat, line in cuts.get(role, {}).items():
                    known,_ = self.sorted_known(y,w,p,role,team,cat)
                    if len(known) < 4:
                        continue
                    game = teams[team]
                    yield dict(id=f"stat/{game}/{team}/{p}/{cat}", season=y,week=w,game=game,
                               player=p,team=team,role=role,category=cat,line=line,provider=None)


def price_free_roles(reg):
    cuts = reg["fixed_statistical_targets"]
    return {"QB":cuts["QB"], "RB":{**cuts["RB"], **cuts["WR_TE_RB"]},
            "WR":cuts["WR_TE_RB"], "TE":cuts["WR_TE_RB"]}


def run(out):
    reg = registration()
    source = json.loads((out/"sources.json").read_text())
    if source != json.loads((ROOT/"reports/section78/carryover-sources.json").read_text()) or source["raw_inputs"] != reg["inputs"]:
        raise ValueError("Source receipt differs from the bound public edition")
    for f in (GAMES,HISTORY,OFFERS,LABELS):
        if digest(out/f) != source["normalized_inputs"][f]:
            raise ValueError(f"Normalized source has changed: {f}")
    hist = History(read_rows(out/HISTORY))
    cuts = price_free_roles(reg)
    offers = list(read_rows(out/OFFERS))
    synthetic = list(hist.statistical_targets(read_rows(out/GAMES), cuts))
    ids = set()
    def freeze():
        for cohort, cases in ((FRAME_LINE,offers),(FRAME_STAT,synthetic)):
            for o in cases:
                if o["id"] in ids:
                    raise ValueError("Duplicated research identity")
                ids.add(o["id"])
                if o["line"] % 1 != 0.5:
                    raise ValueError("Unregistered push-capable line")
                predictions, counts, subgroup = hist.estimates(o)
                yield {**o, "frame":cohort, "counts":counts, "stratum":subgroup,
                       "predictions":predictions}
    write_rows(out/FORECASTS, freeze())
    frozen = digest(out/FORECASTS)
    def after_freeze():
        for l in read_rows(out/LABELS):
            yield l
        for o in synthetic:
            r = hist.actual.get((o["game"],o["player"]))
            if not r:
                yield dict(id=o["id"],actual=None,state="no qualified offensive observation")
            elif (r["team"],r["role"]) != (o["team"],o["role"]):
                yield dict(id=o["id"],actual=None,state="team or role disagreement")
            else:
                actual = r["values"].get(o["category"])
                yield dict(id=o["id"],actual=actual,state="qualified offensive appearance" if actual is not None else "unknown credit")
    write_rows(out/GRADES, after_freeze())
    dump(out/"freeze.json", dict(schema="s78-player-prior-freeze/1", hypotheses=reg["id"],
                                 forecast_sha256=frozen, grade_sha256=digest(out/GRADES), cases=len(ids),
                                 original_external=len(offers), statistical=len(synthetic),
                                 inputs=source["normalized_inputs"], forecast_fields=["point","p_over","effective_n"],
                                 counts="current, last season, preceding season, and successive earlier seasons",
                                 conditioning="Positive offensive participation; unverified absent target rows remain unknown"))
    return frozen


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    print(run(parser.parse_args().out))

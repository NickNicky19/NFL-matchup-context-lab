"""Consolidate credited period ranks, independent ESPN comparisons and the rank-size control."""

from collections import Counter, defaultdict
from math import ceil, sqrt
from pathlib import Path
from statistics import mean
import argparse
import json

from . import tactical_inputs as src
from .period_stats import GROUPS
from .tactical_credits import TEAMS
from .tactical_credits import num, team, divide
from .tactical_probability import block_interval


def read(p):
    return json.loads(p.read_bytes())


def rank_views(rows):
    byweek = defaultdict(list)
    for r in rows:
        byweek[r["week"]].append(r)
    histories = defaultdict(list)
    result = defaultdict(list)
    for w in sorted(byweek):
        for r in byweek[w]:
            for side, club, opponent in [
                ("defense", r["opponent"], r["team"]),
                ("offense", r["team"], r["opponent"]),
            ]:
                prior = histories[
                    "offense" if side == "defense" else "defense",
                    opponent,
                    r["position"],
                    r["category"],
                    r["period"],
                ]
                ys = [p["actual"] for p in prior if p["actual"] is not None]
                ext = [p for p in prior if p["actual"] is not None and p["exposure"] and p["exposure"] > 0]
                y = r["actual"]
                n = r["exposure"]
                residual = y - mean(ys) if y is not None and len(ys) >= 3 else None
                rate_resid = (
                    (y - n * sum(p["actual"] for p in ext) / sum(p["exposure"] for p in ext))
                    if n and y is not None and len(ext) >= 3
                    else None
                )
                result[side, club, r["position"], r["category"], r["period"]].append(
                    (r, residual, rate_resid)
                )
        for r in byweek[w]:
            for side, club in [("offense", r["team"]), ("defense", r["opponent"])]:
                histories[side, club, r["position"], r["category"], r["period"]].append(r)
    out = []
    for key, pooled in sorted(result.items()):
        side, t, pos, cat, per = key
        members = [r for r, v, rv in pooled]
        known = [r for r in members if r["actual"] is not None]
        measured = [r for r in known if r["exposure"] and r["exposure"] > 0]
        residual = [v for r, v, rv in pooled if v is not None]
        rr = [(rv, r["exposure"]) for r, v, rv in pooled if rv is not None]
        out.append(
            dict(
                side=side,
                team=t,
                position=pos,
                category=cat,
                period=per,
                season=2026,
                week=13,
                games=len(members),
                known_games=len(known),
                verified_zeros=sum(r["actual"] == 0 for r in known),
                unknown=len(members) - len(known),
                game_appearances=sum(r["appearance_games"] for r in known),
                credited_period_participants=sum(r["observed_period_participants"] for r in known),
                opportunities=sum(r["exposure"] for r in measured),
                production=divide(sum(r["actual"] for r in known), len(known)),
                efficiency=divide(sum(r["actual"] for r in measured), sum(r["exposure"] for r in measured)),
                adjusted=divide(sum(residual), len(residual)),
                adjusted_games=len(residual),
                adjusted_efficiency=divide(sum(rv for rv, n in rr), sum(n for rv, n in rr)),
                status="Low coverage"
                if len(known) < 3 or len(known) < 0.8 * len(members)
                else "Reconciled historical periods",
            )
        )
    present = {(r["side"], r["team"], r["position"], r["category"], r["period"]) for r in out}
    for side in ("offense", "defense"):
        for t in TEAMS:
            for pos, cats in GROUPS.items():
                for cat in cats:
                    if (side, t, pos, cat, "OT") not in present:
                        out.append(
                            dict(
                                side=side,
                                team=t,
                                position=pos,
                                category=cat,
                                period="OT",
                                season=2026,
                                week=13,
                                games=0,
                                known_games=0,
                                production=None,
                                efficiency=None,
                                adjusted=None,
                                adjusted_efficiency=None,
                                verified_zeros=0,
                                status="No observed overtime period",
                            )
                        )
    cohorts = defaultdict(list)
    for r in out:
        cohorts[r["side"], r["position"], r["category"], r["period"]].append(r)
    for (side, pos, cat, per), pool in cohorts.items():
        descending = (side == "offense") != (cat == "pass_int")
        for field in ("production", "efficiency", "adjusted", "adjusted_efficiency"):
            values = sorted((r[field] for r in pool if r[field] is not None), reverse=descending)
            for r in pool:
                r[field + "_rank"] = values.index(r[field]) + 1 if r[field] is not None else None
    return out


def rank_trial(rows):
    final = []
    for pos, cat in [("QB", "pass_yd"), ("RB", "rush_yd")]:
        pool = [r for r in rows if (r["position"], r["category"], r["period"]) == (pos, cat, "FULL")]
        for w in range(6, 13):
            prior = [r for r in pool if r["week"] < w and r["actual"] is not None]
            o = defaultdict(list)
            d = defaultdict(list)
            for r in prior:
                o[r["team"]].append(r["actual"])
                d[r["opponent"]].append(r["actual"])
            if any(len(x) < 3 for x in list(o.values()) + list(d.values())) or len(o) != 32 or len(d) != 32:
                continue
            means = [{k: mean(x) for k, x in m.items()} for m in (o, d)]
            dist = sorted(r["actual"] for r in prior)
            for r in pool:
                if r["week"] != w or r["actual"] is None:
                    continue
                ov, dv = means[0][r["team"]], means[1][r["opponent"]]
                ps = [
                    (sum(x < v for x in m.values()) + 0.5 * sum(x == v for x in m.values())) / len(m)
                    for m, v in zip(means, (ov, dv))
                ]
                rp = dist[max(0, ceil(mean(ps) * len(dist)) - 1)]
                final.append(
                    dict(
                        category=cat,
                        position=pos,
                        event=r["event"],
                        week=w,
                        team=r["team"],
                        opponent=r["opponent"],
                        actual=r["actual"],
                        offense=ov,
                        numerical=(ov + dv) / 2,
                        rank=rp,
                        extreme=min(ps) >= 0.75,
                    )
                )
    out = []
    for cat in ("pass_yd", "rush_yd"):
        for name in ("all", "two top quartiles"):
            cohort = [r for r in final if r["category"] == cat and (name == "all" or r["extreme"])]
            for arm in ("offense", "numerical", "rank"):
                err = [r[arm] - r["actual"] for r in cohort]
                dif = [abs(e) - abs(r["numerical"] - r["actual"]) for e, r in zip(err, cohort)]
                lo, hi = block_interval(cohort, dif, "event") if dif else (None, None)
                out.append(
                    dict(
                        category=cat,
                        cohort=name,
                        model=arm,
                        season=2026,
                        known=len(err),
                        games=len({r["event"] for r in cohort}),
                        weeks=len({r["week"] for r in cohort}),
                        mae=mean(map(abs, err)) if err else None,
                        bias=mean(err) if err else None,
                        rmse=sqrt(mean(x * x for x in err)) if err else None,
                        delta_magnitude=mean(dif) if dif else None,
                        low=lo,
                        high=hi,
                        status="Exposed comparison",
                    )
                )
    return out, final


def box_projection(raw):
    """Retain the final event contract and individual statistical lines. Exclude media, text and offers."""
    h = raw["header"]
    c = h["competitions"][0]
    competition = {
        "status": {"type": {"state": c["status"]["type"]["state"]}},
        "competitors": [{"team": {"abbreviation": a["team"]["abbreviation"]}} for a in c["competitors"]],
    }
    groups = []
    for t in raw["boxscore"]["players"]:
        stats = []
        for category in t["statistics"]:
            if category["name"] not in ("passing", "rushing", "receiving"):
                continue
            stats.append(
                dict(
                    name=category["name"],
                    keys=category["keys"],
                    athletes=[
                        {"athlete": {"id": a["athlete"]["id"]}, "stats": a["stats"]}
                        for a in category["athletes"]
                    ],
                )
            )
        groups.append({"team": {"abbreviation": t["team"]["abbreviation"]}, "statistics": stats})
    return {
        "header": {
            "id": h["id"],
            "season": {"year": h["season"]["year"], "type": h["season"]["type"]},
            "competitions": [competition],
        },
        "boxscore": {"players": groups},
    }


def espn_reference(players, external, cache):
    by_espn = defaultdict(set)
    for r in src.table(external, "players.csv.gz"):
        if r["espn_id"] and r["gsis_id"]:
            by_espn[r["espn_id"]].add(r["gsis_id"])
    dates = {
        r["espn"]: r
        for r in src.table(external, src.SCHEDULE)
        if r["season"] == "2026" and r["game_type"] == "REG" and int(r["week"]) < 13
    }
    by = {(r["event"], r["team"], r["gsis_id"]): r for r in players}
    out = []
    rules = {
        "QBRating": "passer_rating",
        "longReception": "longest_reception",
        "longRushing": "longest_rush",
        "passingYards": "pass_yd",
        "passingTouchdowns": "pass_td",
        "rushingYards": "rush_yd",
        "receivingYards": "rec_yd",
        "receptions": "rec",
        "interceptions": "pass_int",
        "passingAttempts": "pass_att",
        "completions": "pass_cmp",
        "rushingAttempts": "rush_att",
        "receivingTargets": "rec_tgt",
        "sacks": "sacks_taken",
        "sackYardsLost": "sack_yards",
    }
    refs = {}
    for name in ("repair-inputs.json", "repair-ticket-inputs.json"):
        refs.update(read(src.ROOT / "registry" / name)["inputs"])
    for name, ref in sorted(refs.items()):
        if not name.startswith("espn-box-"):
            continue
        if (cache / name).exists():
            raw = json.loads(src.check((cache / name).read_bytes(), ref))
        else:
            binding = read(src.ROOT / "registry/period-box-projections-v1.json")[name]
            if binding["original_sha256"] != ref["sha256"]:
                raise ValueError("Independent box projection lost its source binding")
            raw = json.loads(src.check((cache / (name + ".projection")).read_bytes(), binding))
        event = str(raw["header"]["id"])
        g = dates[event]["game_id"]
        contest = raw["header"]["competitions"][0]
        if (
            contest["status"]["type"]["state"] != "post"
            or raw["header"]["season"].get("year") != 2026
            or raw["header"]["season"].get("type") != 2
        ):
            raise ValueError("Unqualified ESPN final")
        if {team(t["team"]["abbreviation"]) for t in contest["competitors"]} != {
            team(dates[event][k]) for k in ("home_team", "away_team")
        }:
            raise ValueError("ESPN team mismatch")
        for club in raw["boxscore"]["players"]:
            t = team(club["team"]["abbreviation"])
            for group in club["statistics"]:
                if group["name"] not in ("passing", "rushing", "receiving"):
                    continue
                for a in group["athletes"]:
                    ids = by_espn[str(a["athlete"]["id"])]
                    p = next(iter(ids)) if len(ids) == 1 else None
                    r = by.get((g, t, p), {})
                    for k, x in zip(group["keys"], a["stats"], strict=True):
                        parts = (
                            list(zip(("completions", "passingAttempts"), x.split("/")))
                            if k == "completions/passingAttempts"
                            else list(zip(("sacks", "sackYardsLost"), x.split("-")))
                            if k == "sacks-sackYardsLost"
                            else [(k, x)]
                        )
                        for kk, v in parts:
                            if kk not in rules or num(v) is None:
                                continue
                            key = rules[kk]
                            val = num(v)
                            ours = r.get(key, r.get("periods", {}).get("FULL", {}).get(key))
                            if key == "sack_yards":
                                val = -val
                            state = (
                                "Unbound or undefined"
                                if ours is None
                                else "Agreement"
                                if abs(ours - val) < 0.000001
                                else "Disagreement"
                            )
                            out.append(
                                dict(
                                    event=g,
                                    team=t,
                                    player=p,
                                    category=key,
                                    computed=ours,
                                    espn=val,
                                    state=state,
                                    source=ref["sha256"],
                                )
                            )
    return out


def run(inputs, external, espn, out):
    src.private(out)
    p = read(inputs / "period_position_games.json")
    players = read(inputs / "period_player_games.json")
    scores, cases = rank_trial(p)
    evidence = espn_reference(players, external, espn)
    for n, v in [
        ("period_ranks", rank_views(p)),
        ("rank_magnitude_scores", scores),
        ("rank_magnitude_cases", cases),
        ("period_independent_assertions", evidence),
    ]:
        src.put(out / (n + ".json"), v)
    return dict(
        espn=dict(Counter(r["state"] for r in evidence)),
        games=len({r["event"] for r in evidence}),
        ranks_tested=len(cases),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("inputs", "external", "espn", "out"):
        p.add_argument("--" + k, type=Path, required=True)
    print(json.dumps(run(**vars(p.parse_args())), sort_keys=True))

"""Registered prior-line continuity diagnostic on exact provider point cohorts."""

from collections import Counter, defaultdict
import math
import random
from statistics import mean

from .environment_db import franchise
from .evaluate import instant

LINE = {"C", "G", "T", "OL", "LG", "RG", "LT", "RT", "OG", "OT"}


def top_five(appearances):
    known = {}
    for identity, position, count in appearances:
        if position not in LINE:
            continue
        if count is None:
            return None, "Unknown line snap count"
        if not math.isfinite(count) or count < 0:
            return None, "Invalid line snap count"
        if count == 0:
            continue
        if not identity:
            return None, "Unbound positive line snaps"
        if identity in known and known[identity] != (position, count):
            return None, "Conflicting line role/count"
        known[identity] = position, count
    ordered = sorted(known, key=lambda p: (-known[p][1], p))
    if len(ordered) < 5:
        return None, "Fewer than five linked linemen"
    if len(ordered) > 5 and known[ordered[4]][1] == known[ordered[5]][1]:
        return None, "Tie at fifth line position"
    return set(ordered[:5]), "Qualified"


def line_snapshots(db, games):
    items = defaultdict(list)
    q = """SELECT n.event,n.team,n.position,f.gsis,json_extract(n.metrics,'$.offense_snaps') snaps FROM player_native n
         LEFT JOIN player_fact f ON n.revision=f.revision AND n.source_row=f.source_row
         WHERE n.kind='snap_counts' AND n.event LIKE '2026_%' """
    for event, team, pos, gsis, snaps in db.execute(q):
        if event in games:
            items[event, team].append((gsis, pos, snaps))
    return {side: top_five(appearances) for side, appearances in items.items()}


def prior_turnover(history, snapshot, cutoff):
    deadline = instant(cutoff)
    earlier = sorted(
        (instant(kickoff), event, team) for kickoff, event, team in history if instant(kickoff) < deadline
    )
    if len(earlier) < 2:
        return None, "Fewer than two prior team games", []
    selected = earlier[-2:]
    refs = [r[1] for r in selected]
    line = [snapshot.get((event, team), (None, "Missing line source")) for _, event, team in selected]
    for players, state in line:
        if players is None:
            return None, state, refs
    return 5 - len(line[0][0] & line[1][0]), "Qualified", refs


def performance(cases):
    result = {}
    for arm in ("none", "half", "full"):
        errors = [r[arm] - r["actual"] for r in cases]
        result[arm] = (
            {
                "mae": round(mean(map(abs, errors)), 4),
                "rmse": round(math.sqrt(mean(e * e for e in errors)), 4),
                "bias": round(mean(errors), 4),
            }
            if errors
            else None
        )
    for arm in ("half", "full"):
        changes = [abs(r[arm] - r["actual"]) - abs(r["none"] - r["actual"]) for r in cases]
        result[arm + "_minus_raw_mae"] = round(mean(changes), 4) if changes else None
    result.update(
        cases=len(cases),
        players=len({r["gsis"] for r in cases}),
        games=len({r["event"] for r in cases}),
        weeks=len({r["week"] for r in cases}),
    )
    return result


def compare(cases):
    lo = [r for r in cases if r["turnover"] < 2]
    hi = [r for r in cases if r["turnover"] >= 2]
    blocks = defaultdict(lambda: [0, 0, 0, 0])
    rng = random.Random(20261203)
    for r in cases:
        i = 2 * int(r["turnover"] >= 2)
        blocks[r["week"]][i] += abs(r["none"] - r["actual"])
        blocks[r["week"]][i + 1] += 1
    weeks = sorted(blocks)
    samples = []
    for _ in range(10000):
        sides = [0, 0, 0, 0]
        for w in rng.choices(weeks, k=len(weeks)):
            for i, v in enumerate(blocks[w]):
                sides[i] += v
        if sides[1] and sides[3]:
            samples.append(sides[2] / sides[3] - sides[0] / sides[1])
    a, b = performance(lo), performance(hi)
    samples.sort()
    threshold = min(a["games"], b["games"], len(weeks)) >= 4
    result = dict(
        low=a,
        high=b,
        informative_draws=len(samples),
        weeks=weeks,
        minimum_support_gate=threshold,
        high_minus_low_raw_mae=round(b["none"]["mae"] - a["none"]["mae"], 4) if hi and lo else None,
        interval=None
        if not samples or not threshold
        else [round(samples[int((len(samples) - 1) * q)], 4) for q in (0.025, 0.975)],
    )
    return result


def study(provider, games, snaps):
    lookup = {r["espn"]: r for r in games.values()}
    teams = defaultdict(list)
    for event, g in games.items():
        for team in (g["home"], g["away"]):
            teams[team].append((g["kickoff"], event, team))
    rejected = Counter()
    groups = defaultdict(list)
    exposed = []
    n = 0
    duplicate = 0
    for r in provider:
        if not (6 <= r["week"] <= 12 and r["category"] == "pass_yd"):
            continue
        n += 1
        if r.get("position") != "QB":
            rejected["Missing or non-QB position on provider case"] += 1
            continue
        g = lookup.get(r["event"])
        team = franchise(r.get("team"))
        opp = franchise(r.get("opponent"))
        if (
            not g
            or not r.get("gsis")
            or (team, opp) not in ((g["home"], g["away"]), (g["away"], g["home"]))
            or g["week"] != r["week"]
        ):
            rejected["Invalid event/player/team identity"] += 1
            continue
        groups[(g["game_id"], team, r["gsis"])].append(r)
    for (event, team, gsis), matches in sorted(groups.items()):
        values = {tuple(r[k] for k in ("actual", "none", "half", "full")) for r in matches}
        if len(values) != 1:
            rejected["Conflicting linked point cases"] += 1
            continue
        if any(x is None or not math.isfinite(x) for x in next(iter(values))):
            rejected["Missing point or outcome"] += 1
            continue
        duplicate += len(matches) - 1
        # The event's own snap chart is never inspected by the exposure calculation.
        size, state, refs = prior_turnover(teams[team], snaps, games[event]["cutoff"])
        if size is None:
            rejected[state] += 1
            continue
        r = matches[0]
        exposed.append(
            dict(
                event=event,
                team=team,
                gsis=gsis,
                week=r["week"],
                turnover=size,
                prior_events=refs,
                **{k: r[k] for k in ("actual", "none", "half", "full")},
            )
        )
    return exposed, dict(
        input_rows=n,
        unique_identified=len(groups),
        collapsed_identical=duplicate,
        exclusions=dict(rejected),
        **compare(exposed),
    )

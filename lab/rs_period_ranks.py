"""Publish credited quarter and half yardage, strict historical roles and all-position team rankings."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import json
from pathlib import Path
from hashlib import sha256

from .period_stats import periods, PERIODS
from .reproduce_rates import TEAMS
from .rs_period_ranks_roles import correct_roles, contributions, packed
from .rs_ranks_sources import validate_sides, unique

ROOT = Path(__file__).resolve().parents[1]
SERIES = {
    "period_qb_pass_yards": ("QB", "pass_yd", "pass_att", "Quarterback passing yards"),
    "period_rb_rush_yards": ("RB", "rush_yd", "rush_att", "Running back rushing yards"),
    "period_team_pass_yards": (
        "ALL",
        "pass_yd",
        "pass_att",
        "Team passing yards, all positions",
    ),
    "period_team_rush_yards": (
        "ALL",
        "rush_yd",
        "rush_att",
        "Team rushing yards, all positions",
    ),
}
VERSION = "official-period-team-ranks-v1"
METRICS = ("total_yards", "production", "efficiency", "adjusted", "adjusted_efficiency")
COLUMNS = {
    "side": "Side",
    "team": "Team",
    "season": "Season",
    "week": "Week (0 = season)",
    "through_week": "Through week",
    "window": "Time window",
    "period": "Official period",
    "position": "Crediting position",
    "category": "Category",
    "total_yards": "Complete yardage total",
    "total_yards_rank": "Total yardage rank",
    "yards": "Yards in known games",
    "production": "Yards per known game",
    "production_rank": "Production rank",
    "efficiency": "Yards per official opportunity",
    "efficiency_rank": "Efficiency rank",
    "adjusted": "Yards versus earlier opponent baseline per matched game",
    "adjusted_rank": "Opponent-adjusted production rank",
    "adjusted_efficiency": "Yards per opportunity versus earlier opponent baseline",
    "adjusted_efficiency_rank": "Opponent-adjusted efficiency rank",
    "games": "Observed eligible team-games",
    "known_games": "Known game-periods",
    "unknown_games": "Unknown game-periods",
    "verified_zeros": "Verified zero-yard game-periods",
    "rate_games": "Rate-matched game-periods",
    "rate_yards": "Yards in rate sample",
    "opportunities": "Official attempts in rate sample",
    "zero_opportunity_games": "Known zero-attempt game-periods",
    "role_appearances": "Positive player-game appearances in role",
    "credited_player_periods": "Players with named yard or attempt credits in these periods",
    "unassigned_player_yards": "Yards lacking a player ID, all roles",
    "unassigned_player_attempts": "Opportunities lacking a player ID, all roles",
    "adjusted_games": "Earlier-opponent production matches",
    "adjusted_rate_opportunities": "Opportunities in adjusted rate",
    "coverage": "Known / eligible games",
    "qualification": "Qualification",
    "source_revision": "Source edition",
}


def ratio(n, d):
    return Fraction(n, d) if d else None


def cells(inputs, season):
    sides = validate_sides(inputs["period_team_games"], season)
    groups = unique(
        inputs["period_position_games"],
        ("event", "team", "position", "category", "period"),
        "position-period",
    )
    profiles = unique(
        inputs["period_player_games"],
        ("event", "team", "gsis_id"),
        "positive player-game",
    )
    people = {}
    for game, club, player, role, state in inputs.get("sequence_personnel", []):
        key = game, club, player
        if (game, club) not in sides or key in people or not player:
            raise ValueError("Duplicate or unbound event-level personnel identity")
        people[key] = role
    for key, person in profiles.items():
        if (
            key[:2] not in sides
            or not key[2]
            or (key in people and people[key] != person["position"])
        ):
            raise ValueError("Conflicting or unbound event-level player role")
        people[key] = person["position"]
    appearances = Counter(
        (g, t, r["position"])
        for (g, t, _), r in profiles.items()
        if r.get("appearance") == "Positive offensive participation"
    )
    credits = contributions(inputs["period_credit_plays"])
    out = []
    if not set(credits) <= set(sides):
        raise ValueError("Official credited club not in completed schedule")
    for (event, t), box in sorted(sides.items()):
        ps = box["periods"]
        known = set(ps)
        required = {"Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "FULL"}
        if not required <= known or set(ps) - set(PERIODS):
            raise ValueError("Incomplete or unknown official period in completed game")
        summed = defaultdict(Counter)
        owners = defaultdict(set)
        unassigned = defaultdict(Counter)
        ns = defaultdict(Counter)
        for _, _, q, who, st in credits.get((event, t), []):
            for per in periods(q):
                if per not in ps:
                    raise ValueError("Credit outside independently observed period")
                summed[per].update(st)
                if not who:
                    unassigned[per].update(st)
                role = people.get((event, t, who))
                for category, den in [("pass_yd", "pass_att"), ("rush_yd", "rush_att")]:
                    if who and (st.get(category, 0) or st.get(den, 0)):
                        owners["ALL", category, per].add(who)
                        owners[role, category, per].add(who)
                if role:
                    ns[role, per].update(st)
        for dataset, (pos, cat, den, title) in SERIES.items():
            for per in PERIODS:
                if per not in ps:
                    continue
                yard_ok = box["qualified"].get(cat) is True
                att_ok = box["qualified"].get(den) is True
                for field, valid in ((cat, yard_ok), (den, att_ok)):
                    if valid and (
                        ps[per].get(field, 0) is None
                        or ps[per].get(field, 0) != summed[per][field]
                    ):
                        raise ValueError(
                            "Official credited play sum disagrees with team period box"
                        )
                y = ps[per].get(cat, 0) if yard_ok else None
                n = ps[per].get(den, 0) if att_ok else None
                if pos != "ALL":
                    role = groups.get((event, t, pos, cat, per))
                    attempt = groups.get((event, t, pos, den, per))
                    if role is None or (role["opponent"], role["week"]) != (
                        box["opponent"],
                        box["week"],
                    ):
                        raise ValueError(
                            "Missing or conflicting eligible role population"
                        )
                    y = role["actual"] if yard_ok else None
                    n = role["exposure"] if att_ok else None
                    if attempt is None or (attempt["opponent"], attempt["week"]) != (
                        box["opponent"],
                        box["week"],
                    ):
                        raise ValueError(
                            "Missing or conflicting independent opportunity qualification"
                        )
                    if attempt["actual"] is None:
                        n = None
                    elif n is not None and n != attempt["actual"]:
                        raise ValueError(
                            "Group exposure differs from separately credited official attempts"
                        )
                    if (y is not None and y != ns[pos, per][cat]) or (
                        n is not None and n != ns[pos, per][den]
                    ):
                        raise ValueError(
                            "Historical role totals disagree with independently assigned credited player plays"
                        )
                if any(
                    v is not None and (type(v) not in (int, float) or int(v) != v)
                    for v in (y, n)
                ) or (n is not None and n < 0):
                    raise ValueError("Invalid period value or opportunity count")
                out.append(
                    dict(
                        event=event,
                        team=t,
                        opponent=box["opponent"],
                        week=box["week"],
                        dataset=dataset,
                        period=per,
                        y=None if y is None else int(y),
                        n=None if n is None else int(n),
                        appearances=appearances[event, t, pos]
                        if pos != "ALL"
                        else None,
                        credited=len(owners[pos, cat, per]),
                        unassigned_y=unassigned[per][cat],
                        unassigned_n=unassigned[per][den],
                    )
                )
    return out


def augment(records):
    """Game residuals use only previously completed weeks of the opposing unit, in this season."""
    buckets = defaultdict(list)
    for r in records:
        buckets[r["week"]].append(r)
    hist = defaultdict(Counter)
    out = []
    for w, group in sorted(buckets.items()):
        advances = []
        for r in group:
            for side, opp_side, t, o in [
                ("offense", "defense", r["team"], r["opponent"]),
                ("defense", "offense", r["opponent"], r["team"]),
            ]:
                k = (side, t, r["dataset"], r["period"])
                opp = hist[opp_side, o, r["dataset"], r["period"]]
                y, n = r["y"], r["n"]
                known = y is not None
                paired = known and n is not None
                dy = (
                    (y - Fraction(opp["y"], opp["k"]))
                    if known and opp["k"] >= 3
                    else None
                )
                rate_res = (
                    (y - n * Fraction(opp["rate_y"], opp["n"]))
                    if paired and opp["rate_k"] >= 3 and opp["n"] > 0
                    else None
                )
                out.append(
                    dict(
                        r, side=side, club=t, opposing=o, adj_y=dy, adj_rate_y=rate_res
                    )
                )
                advances.append((k, known, paired, y, n))
        for k, known, paired, y, n in advances:
            if known:
                hist[k]["k"] += 1
                hist[k]["y"] += y
            if paired:
                hist[k]["rate_k"] += 1
                hist[k]["rate_y"] += y
                hist[k]["n"] += n
    return out


def summarize(group, pos):
    known = [r["y"] for r in group if r["y"] is not None]
    rates = [r for r in group if r["y"] is not None and r["n"] is not None]
    ad = [r["adj_y"] for r in group if r["adj_y"] is not None]
    ar = [r for r in group if r["adj_rate_y"] is not None]
    nd = sum(r["n"] for r in rates)
    ny = sum(r["y"] for r in rates)
    na = sum(r["n"] for r in ar)
    return dict(
        games=len(group),
        known_games=len(known),
        unknown_games=len(group) - len(known),
        verified_zeros=known.count(0),
        yards=sum(known) if known else None,
        total_yards=sum(known) if known and len(known) == len(group) else None,
        production=ratio(sum(known), len(known)),
        efficiency=ratio(ny, nd),
        opportunities=nd if rates else None,
        rate_yards=ny if rates else None,
        rate_games=len(rates),
        zero_opportunity_games=sum(r["n"] == 0 for r in rates),
        role_appearances=sum(r["appearances"] for r in group) if pos != "ALL" else None,
        credited_player_periods=sum(r["credited"] for r in group),
        unassigned_player_yards=sum(r["unassigned_y"] for r in group),
        unassigned_player_attempts=sum(r["unassigned_n"] for r in group),
        adjusted=ratio(sum(ad), len(ad)),
        adjusted_games=len(ad),
        adjusted_efficiency=ratio(sum(r["adj_rate_y"] for r in ar), na),
        adjusted_rate_opportunities=na if ar else None,
        coverage=ratio(len(known), len(group)),
        qualification=(
            "No observed game in this period"
            if not group
            else "Missing role or credited outcome"
            if not known
            else "Incomplete game coverage"
            if len(known) < len(group)
            else "Complete observed games"
        ),
    )


def ranked(records, season, revision):
    result = defaultdict(list)
    weekly = defaultdict(list)
    seasonal = defaultdict(list)
    games = sorted({r["week"] for r in records})
    through = max(games)
    for r in records:
        key = (r["dataset"], r["side"], r["period"], r["club"])
        weekly[(r["week"], *key)].append(r)
        seasonal[key].append(r)
    for ds, (pos, cat, den, _) in SERIES.items():
        for w in [0, *games]:
            for per in PERIODS:
                for side in ("offense", "defense"):
                    rows = []
                    for t in TEAMS:
                        k = (ds, side, per, t)
                        stats = summarize(weekly[w, *k] if w else seasonal[k], pos)
                        rows.append(
                            dict(
                                season=season,
                                week=w,
                                through_week=w or through,
                                window="Week only" if w else "Season to date",
                                side=side,
                                team=t,
                                position=pos,
                                category=cat,
                                period=per,
                                source_revision=revision,
                                **stats,
                            )
                        )
                    for col in METRICS:
                        vals = sorted(
                            (r[col] for r in rows if r[col] is not None),
                            reverse=side == "offense",
                        )
                        ranks = {}
                        for ix, val in enumerate(vals, 1):
                            ranks.setdefault(val, ix)
                        for r in rows:
                            r[col + "_rank"] = ranks.get(r[col])
                    for r in rows:
                        for k, v in r.items():
                            if isinstance(v, Fraction):
                                r[k] = round(float(v), 8)
                    result[ds].extend(rows)
    return result


def publish(data, destination, season, source):
    from .rs_period_ranks_store import publish_season

    return publish_season(data, destination, season, source)


def build(inputs, destination, *, season, evidence=None):
    """Build one season in a fresh directory. Merge independent seasons before replacing a public index."""
    data = correct_roles(inputs, season=season)
    records = cells(data, season)
    proof = dict(evidence or {})
    logical = sha256(packed(records)).hexdigest()
    source = dict(
        revision=proof.get("revision") or logical,
        as_of=proof.get("as_of"),
        source_url=proof.get("source_url")
        or "https://github.com/nflverse/nflverse-data",
        case_sha256=logical,
        season=season,
        first_week=min(r["week"] for r in records),
        latest_completed_week=max(r["week"] for r in records),
        games=len({r["event"] for r in records}),
        role_qualification=data.get("period_rank_role_counts", {}),
    )
    from .rs_period_ranks_players import calculate

    teams = ranked(augment(records), season, source["revision"])
    players, source["player_case_sha256"] = calculate(data, season, source["revision"])
    return publish({**teams, **players}, destination, season, source)


def load_inputs(folder):
    if folder.is_file():
        with (
            gzip.open(folder, "rt")
            if folder.suffix == ".gz"
            else folder.open() as stream
        ):
            return json.load(stream)
    names = (
        "period_team_games",
        "period_player_games",
        "period_position_games",
        "period_credit_plays",
        "sequence_personnel",
        "position_games",
        "unbound_snaps",
    )
    return {
        k: json.loads((folder / (k + ".json")).read_bytes())
        for k in names
        if (folder / (k + ".json")).is_file()
    }


def merge(packs, destination):
    from .rs_period_ranks_store import merge_seasons

    return merge_seasons(packs, destination)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, required=True)
    cli.add_argument("--destination", type=Path, required=True)
    cli.add_argument("--season", type=int, required=True)
    cli.add_argument("--evidence", type=Path)
    o = cli.parse_args()
    res = build(
        load_inputs(o.input),
        o.destination,
        season=o.season,
        evidence=json.loads(o.evidence.read_bytes()) if o.evidence else None,
    )
    print(json.dumps({d["id"]: d["rows"] for d in res["datasets"]}))

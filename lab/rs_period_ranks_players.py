"""Official player credited period yardage and attempts, ranked within historical position and period."""

from collections import defaultdict, Counter
from fractions import Fraction
from hashlib import sha256
from .period_stats import periods
from .rs_period_ranks_roles import contributions, packed

TARGETS = {
    "period_qb_player_yards": (
        "QB",
        "pass_yd",
        "pass_att",
        "Individual quarterback passing yards",
    ),
    "period_rb_player_yards": (
        "RB",
        "rush_yd",
        "rush_att",
        "Individual running back rushing yards",
    ),
}
COLUMNS = {
    "player": "Player",
    "gsis_id": "GSIS player identity",
    "team": "Team at most recent eligible appearance",
    "teams": "Represented teams",
    "opponent": "Opponent when unique",
    "position": "Historical position",
    "season": "Season",
    "week": "Week (0 = season)",
    "through_week": "Through week",
    "period": "Official period",
    "category": "Category",
    "total_yards": "Complete yards",
    "total_yards_rank": "Complete total rank",
    "production": "Yards per known positive appearance",
    "production_rank": "Yards per appearance rank",
    "efficiency": "Yards per matched official attempt",
    "efficiency_rank": "Efficiency rank",
    "yards": "Yards in known observations",
    "games": "Positive appearances with recorded team period",
    "known_games": "Known player-game periods",
    "unknown_games": "Missing player-game periods",
    "verified_zeros": "Known zero-yard periods",
    "rate_games": "Paired yardage and attempt observations",
    "opportunities": "Attempts in paired observations",
    "rate_yards": "Yards in paired observations",
    "zero_opportunity_games": "Known zero-attempt periods",
    "coverage": "Known / eligible",
    "qualification": "Support",
    "source_revision": "Source edition",
}
DESCRIPTION = (
    "Players enter by positive offensive game participation or official credits and a qualified historical role. Each period uses actual official player credits. "
    "A zero with no attempts remains an observed outcome for an eligible player-game; quarter-specific snap participation is unknown. "
    "Season rows follow the player's GSIS identity across teams and report each club. Rank 1 has the highest value among eligible players at the same position, week and period. "
    "Ties share rank. Week 0 covers the season through the most recent final. Positive weeks describe only that week. OT requires an actual overtime period."
)
DENOM = "Complete credited yardage, yardage per positive appearance with known period yards, and pooled yards per matched official pass attempt or carry. A zero denominator leaves efficiency unknown."


def case_rows(data):
    credited = defaultdict(Counter)
    for (g, t), owners in contributions(data["period_credit_plays"]).items():
        for _, _, q, p, st in owners:
            if not p:
                continue
            for per in periods(q):
                credited[g, t, p, per].update(st)
    teams = {(t["event"], t["team"]): t for t in data["period_team_games"]}
    lookup = {v[0]: (k, *v[1:3]) for k, v in TARGETS.items()}
    seen = set()
    result = []
    for p in data["period_player_games"]:
        pos = p["position"]
        if pos not in lookup or p["appearance"] != "Positive offensive participation":
            continue
        ds, ycol, ncol = lookup[pos]
        g, t, pid = p["event"], p["team"], p["gsis_id"]
        box = teams[g, t]
        if not pid or (g, pid) in seen:
            raise ValueError(
                "Player has a duplicate or missing identity within the same event"
            )
        seen.add((g, pid))
        if (
            p.get("opponent", box["opponent"]) != box["opponent"]
            or p.get("week", box["week"]) != box["week"]
        ):
            raise ValueError("Player does not match completed event")
        if set(p["periods"]) != set(box["periods"]):
            raise ValueError(
                "Individual profile omits recorded period or includes unplayed overtime"
            )
        for per, st in p["periods"].items():
            y, n = st.get(ycol), st.get(ncol)
            for field, value in ((ycol, y), (ncol, n)):
                if value is not None and (
                    not box["qualified"][field]
                    or type(value) not in (int, float)
                    or int(value) != value
                    or value != credited[g, t, pid, per][field]
                ):
                    raise ValueError(
                        "Player period differs from exact credited play or independent box qualification"
                    )
            if n is not None and n < 0:
                raise ValueError("Negative official attempt count")
            result.append(
                (
                    g,
                    t,
                    box["opponent"],
                    int(box["week"]),
                    pid,
                    p.get("player") or pid,
                    ds,
                    per,
                    int(y) if y is not None else None,
                    int(n) if n is not None else None,
                )
            )
    return sorted(result)


def calculate(data, year, revision):
    records = case_rows(data)
    by = defaultdict(list)
    out = defaultdict(list)
    through = max(int(r["week"]) for r in data["period_team_games"])
    for item in records:
        for week in (0, item[3]):
            by[item[6], week, item[7], item[4]].append(item)
    comparison = defaultdict(list)
    for (ds, week, per, pid), rows in sorted(by.items()):
        latest = max(rows, key=lambda v: (v[3], v[0]))
        teams = sorted({r[1] for r in rows})
        opps = sorted({r[2] for r in rows})
        y = [r[8] for r in rows if r[8] is not None]
        paired = [r for r in rows if None not in r[8:10]]
        ny = sum(r[8] for r in paired)
        na = sum(r[9] for r in paired)
        pos, cat, _, _ = TARGETS[ds]
        labels = [
            r[5]
            for r in sorted(rows, key=lambda v: (v[3], v[0]), reverse=True)
            if r[5] != pid
        ]
        row = dict(
            season=year,
            week=week,
            through_week=week or through,
            window="Week only" if week else "Season to date",
            team=latest[1],
            teams=", ".join(teams),
            opponent=opps[0] if len(opps) == 1 else "Multiple",
            player=labels[0] if labels else pid,
            gsis_id=pid,
            side="offense",
            position=pos,
            category=cat,
            period=per,
            games=len(rows),
            known_games=len(y),
            unknown_games=len(rows) - len(y),
            verified_zeros=y.count(0),
            yards=sum(y) if y else None,
            total_yards=sum(y) if len(y) == len(rows) else None,
            production=Fraction(sum(y), len(y)) if y else None,
            efficiency=Fraction(ny, na) if na else None,
            opportunities=na if paired else None,
            rate_yards=ny if paired else None,
            rate_games=len(paired),
            zero_opportunity_games=sum(r[9] == 0 for r in paired),
            coverage=Fraction(len(y), len(rows)),
            qualification="Complete observed appearances"
            if len(y) == len(rows)
            else "Incomplete period outcome coverage",
            source_revision=revision,
        )
        comparison[ds, week, per].append(row)
    for (ds, week, per), group in sorted(comparison.items()):
        for key in ("total_yards", "production", "efficiency"):
            counts = Counter(r[key] for r in group if r[key] is not None)
            next_rank = 1
            ranks = {}
            for val, ct in sorted(counts.items(), reverse=True):
                ranks[val] = next_rank
                next_rank += ct
            for r in group:
                r[key + "_rank"] = ranks.get(r[key])
        for row in group:
            out[ds].append(
                {
                    key: round(float(v), 8) if isinstance(v, Fraction) else v
                    for key, v in row.items()
                }
            )
    return out, sha256(packed(records)).hexdigest()

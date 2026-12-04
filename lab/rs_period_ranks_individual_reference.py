"""Independent person-by-person period credit, coverage, competition rank and trade verification."""

from bisect import bisect_right
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json

SPECS = {
    "QB": ("period_qb_player_yards", "pass_yd", "pass_att"),
    "RB": ("period_rb_player_yards", "rush_yd", "rush_att"),
}


def independent_personal_cases(data, appearances, awards):
    by = defaultdict(list)
    for (g, t, p), role in appearances.items():
        if role in SPECS:
            by[g, t].append((p, role))
    profiles = {
        (r["event"], r["team"], r["gsis_id"]): r for r in data["period_player_games"]
    }
    cases = []
    for box in data["period_team_games"]:
        g, t = box["event"], box["team"]
        byquarter = defaultdict(Counter)
        for q, p, st in awards[g, t]:
            for fld in ("pass_att", "pass_yd", "rush_att", "rush_yd"):
                byquarter[p, q][fld] += st.get(fld, 0)
        for p, role in by[g, t]:
            ds, yc, nc = SPECS[role]
            profile = profiles.get((g, t, p))
            for per in box["periods"]:
                quarters = list(range(1, 5))
                if per.startswith("Q"):
                    quarters = [int(per[1:])]
                elif per == "H1":
                    quarters = [1, 2]
                elif per == "H2":
                    quarters = [3, 4]
                elif per == "FULL":
                    quarters = sorted({q for q, _, _ in awards[g, t]})
                elif per == "OT":
                    quarters = sorted({q for q, _, _ in awards[g, t] if q > 4})
                fields = []
                for col in (yc, nc):
                    val = sum(byquarter[p, q][col] for q in quarters)
                    if not box["qualified"][col] or (
                        profile is not None and profile["periods"][per].get(col) is None
                    ):
                        val = None
                    if profile is not None and val != profile["periods"][per].get(col):
                        raise AssertionError(
                            "Independent raw player credits disagree with profile"
                        )
                    fields.append(val)
                cases.append([g, box["week"], t, box["opponent"], p, ds, per, *fields])
    return cases


def verify_player_rankings(folder, year, index, cases):
    groups = defaultdict(list)
    docs = index["seasons"][str(year)]
    found = 0
    checked = 0
    for g, w, t, o, p, ds, per, y, n in cases:
        for window in (w, 0):
            groups[ds, window, per, p].append([g, w, t, o, y, n])
    expected = defaultdict(dict)
    for (ds, w, per, p), group in groups.items():
        obs = [r[-2] for r in group if r[-2] is not None]
        with_n = [r for r in group if None not in r[-2:]]
        den = sum(r[-1] for r in with_n)
        py = sum(r[-2] for r in with_n)
        tot = sum(obs)
        mod = sorted(group, key=lambda row: (row[1], row[0]))[-1]
        clubs = sorted({r[2] for r in group})
        expected[ds, w, per][p] = dict(
            team=mod[2],
            teams=", ".join(clubs),
            total_yards=tot if len(obs) == len(group) else None,
            production=Fraction(tot, len(obs)) if obs else None,
            efficiency=Fraction(py, den) if den else None,
            yards=tot if obs else None,
            rate_yards=py if with_n else None,
            opportunities=den if with_n else None,
            games=len(group),
            known_games=len(obs),
            unknown_games=len(group) - len(obs),
            verified_zeros=obs.count(0),
            rate_games=len(with_n),
            zero_opportunity_games=sum(r[-1] == 0 for r in with_n),
            coverage=Fraction(len(obs), len(group)),
        )
    for entry in index["datasets"]:
        ds = entry["id"]
        if ds not in {v[0] for v in SPECS.values()}:
            continue
        for part in entry["partitions"]:
            if part["season"] != year:
                continue
            w = part["week"]
            body = (folder / part["path"]).read_bytes()
            if sha256(body).hexdigest() != part["sha256"]:
                raise AssertionError("Individual partition hash")
            rows = json.loads(body)
            visible = {(r["period"], r["gsis_id"]): r for r in rows}
            if len(visible) != len(rows) or part["rows"] != len(rows):
                raise AssertionError("Duplicate individual GSIS or count")
            period_groups = {
                key[2]: value for key, value in expected.items() if key[:2] == (ds, w)
            }
            if {(per, p) for per, vals in period_groups.items() for p in vals} != set(
                visible
            ):
                raise AssertionError("Individual positive-appearance roster differs")
            for per, vals in period_groups.items():
                fields = ("production", "efficiency", "total_yards")
                order = {
                    c: sorted(v[c] for v in vals.values() if v[c] is not None)
                    for c in fields
                }
                for p, numbers in vals.items():
                    row = visible[per, p]
                    found += 1
                    if row["source_revision"] != docs["revision"] or (
                        row["season"],
                        row["week"],
                    ) != (year, w):
                        raise AssertionError("Individual calendar or source revision")
                    for c in fields:
                        v = numbers[c]
                        rank = (
                            1 + len(order[c]) - bisect_right(order[c], v)
                            if v is not None
                            else None
                        )
                        if row[c + "_rank"] != rank:
                            raise AssertionError((ds, w, per, p, c, "rank", rank))
                        checked += 1
                    for c, v in numbers.items():
                        if isinstance(v, Fraction):
                            v = round(float(v), 8)
                        if row[c] != v:
                            raise AssertionError((ds, w, per, p, c, row[c], v))
                        checked += 1
    if found != len(groups):
        raise AssertionError(
            ("Missing individual season partitions", found, len(groups))
        )
    return dict(
        rows=found,
        comparisons=checked,
        positive_player_games=len({(r[0], r[4]) for r in cases}),
        eligible_player_game_periods=len(cases),
        distinct_gsis=len({r[4] for r in cases}),
        by_position={
            role: len({r[4] for r in cases if r[5] == spec[0]})
            for role, spec in SPECS.items()
        },
    )

"""Rebuild and verify role/club period ranks from official credited plays, independently of the publishing calculations."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
TARGETS = {
    "period_qb_pass_yards": ("QB", "pass_yd", "pass_att"),
    "period_rb_rush_yards": ("RB", "rush_yd", "rush_att"),
    "period_team_pass_yards": ("ALL", "pass_yd", "pass_att"),
    "period_team_rush_yards": ("ALL", "rush_yd", "rush_att"),
}
PERIODS = ["Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "OT", "FULL"]


def pack(o):
    return (
        json.dumps(o, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n"
    ).encode()


def coverage(mask):
    return int(mask is not None)


def reconstruct(data, year, individual=None):
    """Independent reference uses full-game strict role masks and an additive quarter credit ledger."""
    groups = {
        (r["event"], r["team"], r["position"], r["category"]): r["group_total"]
        for r in data["position_games"]
    }
    personnel = {(g, t, p): role for g, t, p, role, state in data["sequence_personnel"]}
    appearances = {
        (r["event"], r["team"], r["gsis_id"]): r["position"]
        for r in data["period_player_games"]
        if r["appearance"] == "Positive offensive participation"
    }
    personnel.update(appearances)
    amendments = json.loads(
        (
            BASE / "reports/ranking-supplement/period-rank-role-bindings.json"
        ).read_bytes()
    )
    signatures = defaultdict(list)
    awards = defaultdict(list)
    ids = set()
    sorts = set()
    for g, play, order, quarter, owners in data["period_credit_plays"]:
        if (g, play) in ids or (g, order) in sorts:
            raise ValueError("Duplicate reference play")
        ids.add((g, play))
        sorts.add((g, order))
        for t, p, st in owners:
            kept = {
                key: int(st[key])
                for key in [
                    "pass_att",
                    "pass_yd",
                    "rush_att",
                    "rush_yd",
                    "rec",
                    "rec_yd",
                ]
                if st.get(key)
            }
            if kept:
                signatures[g, t].append([play, order, quarter, p, kept])
            awards[g, t].append((quarter, p, st))
    for amendment in amendments["sides"] if year == 2026 else []:
        g, t = amendment["event"], amendment["team"]
        sig = sorted(signatures[g, t], key=lambda v: (v[0], v[1], v[3] or ""))
        if sha256(pack(sig)).hexdigest() != amendment["credits_sha256"]:
            continue
        for p, pos in amendment["roles"].items():
            personnel[g, t, p] = pos
            if pos is None:
                appearances.pop((g, t, p), None)
            else:
                appearances[g, t, p] = pos
        for p, c, n in amendment["new_group_totals"]:
            groups[g, t, p, c] = n
    if individual is not None:
        from .rs_period_ranks_individual_reference import independent_personal_cases

        individual.extend(independent_personal_cases(data, appearances, awards))
    pop = Counter((g, t, pos) for (g, t, p), pos in appearances.items())
    out = []
    incomplete = []
    rates_missing = []
    max_week = 0
    for game in data["period_team_games"]:
        g, t, opp, w = game["event"], game["team"], game["opponent"], game["week"]
        max_week = max(w, max_week)
        for target, (position, yard, attempt) in TARGETS.items():
            own = position != "ALL"
            y_ok = game["qualified"][yard] and (
                not own or groups[g, t, position, yard] is not None
            )
            n_ok = game["qualified"][attempt] and (
                not own or groups[g, t, position, attempt] is not None
            )
            if not y_ok:
                incomplete.append([g, t, position, yard])
            if y_ok and not n_ok:
                rates_missing.append([g, t, position, attempt])
            measured = defaultdict(Counter)
            who = defaultdict(set)
            unassigned = defaultdict(Counter)
            for q, p, s in awards[g, t]:
                if not p:
                    unassigned[q]["y"] += s.get(yard, 0)
                    unassigned[q]["n"] += s.get(attempt, 0)
                if own and personnel.get((g, t, p)) != position:
                    continue
                measured[q]["y"] += s.get(yard, 0)
                measured[q]["n"] += s.get(attempt, 0)
                if p and (s.get(attempt, 0) or s.get(yard, 0)):
                    who[q].add(p)
            work = {f"Q{q}": [q] for q in range(1, 5)}
            work.update(
                H1=[1, 2],
                H2=[3, 4],
                REG=[1, 2, 3, 4],
                FULL=list(measured.keys() | unassigned.keys()),
            )
            if "OT" in game["periods"]:
                work["OT"] = [q for q in measured.keys() | unassigned.keys() if q > 4]
            for per, quarters in work.items():
                y = sum(measured[q]["y"] for q in quarters) if y_ok else None
                # Per-opportunity metrics require independently qualified numerator and denominator.
                n = sum(measured[q]["n"] for q in quarters) if n_ok and y_ok else None
                if per == "FULL":
                    independent_full = (
                        groups[g, t, position, yard]
                        if own
                        else game["periods"]["FULL"].get(yard, 0)
                    )
                    if y_ok and y != independent_full:
                        raise AssertionError(
                            (
                                "reference full credit mismatch",
                                g,
                                t,
                                target,
                                y,
                                independent_full,
                            )
                        )
                for side, club, rival in [("offense", t, opp), ("defense", opp, t)]:
                    out.append(
                        {
                            "game": g,
                            "week": w,
                            "target": target,
                            "period": per,
                            "club": club,
                            "opp": rival,
                            "side": side,
                            "y": y,
                            "n": n,
                            "app": pop[g, t, position] if own else None,
                            "credited": len(set().union(*(who[q] for q in quarters))),
                            "unassigned_y": sum(unassigned[q]["y"] for q in quarters),
                            "unassigned_n": sum(unassigned[q]["n"] for q in quarters),
                        }
                    )
    return out, incomplete, rates_missing, max_week


def quot(total, n):
    return Fraction(total, n) if n else None


def expected_values(case_rows):
    rivals = defaultdict(list)
    slices = defaultdict(list)
    teams = set()
    weeks = set()
    for r in case_rows:
        rivals[r["target"], r["period"], r["side"], r["club"]].append(r)
    for r in case_rows:
        target, per, side, t, w, y, n = [
            r[k] for k in ("target", "period", "side", "club", "week", "y", "n")
        ]
        teams.add(t)
        weeks.add(w)
        other = "offense" if side == "defense" else "defense"
        past = [
            p
            for p in rivals[target, per, other, r["opp"]]
            if p["week"] < w and p["y"] is not None
        ]
        matched = [p for p in past if p["n"] is not None]
        volume = sum(p["n"] for p in matched)
        r["res"] = (
            y - quot(sum(p["y"] for p in past), len(past))
            if y is not None and len(past) >= 3
            else None
        )
        r["rate_res"] = (
            y - n * quot(sum(p["y"] for p in matched), volume)
            if n is not None and y is not None and len(matched) >= 3 and volume
            else None
        )
        for key in [0, w]:
            slices[target, per, side, key, t].append(r)
    return slices, sorted(teams), sorted(weeks)


def summary(group, role):
    known = [r for r in group if r["y"] is not None]
    paired = [r for r in known if r["n"] is not None]
    err = [r["res"] for r in group if r["res"] is not None]
    re = [r for r in group if r["rate_res"] is not None]
    y = sum(r["y"] for r in known)
    py = sum(r["y"] for r in paired)
    pn = sum(r["n"] for r in paired)
    rn = sum(r["n"] for r in re)
    return {
        "total_yards": y if known and len(known) == len(group) else None,
        "production": quot(y, len(known)),
        "efficiency": quot(py, pn),
        "adjusted": quot(sum(err), len(err)),
        "adjusted_efficiency": quot(sum(r["rate_res"] for r in re), rn),
        "yards": y if known else None,
        "games": len(group),
        "known_games": len(known),
        "unknown_games": len(group) - len(known),
        "verified_zeros": sum(r["y"] == 0 for r in known),
        "rate_games": len(paired),
        "opportunities": pn if paired else None,
        "rate_yards": py if paired else None,
        "zero_opportunity_games": sum(r["n"] == 0 for r in paired),
        "role_appearances": sum(r["app"] for r in group) if role != "ALL" else None,
        "credited_player_periods": sum(r["credited"] for r in group),
        "unassigned_player_yards": sum(r["unassigned_y"] for r in group),
        "unassigned_player_attempts": sum(r["unassigned_n"] for r in group),
        "adjusted_games": len(err),
        "adjusted_rate_opportunities": rn if re else None,
        "coverage": quot(len(known), len(group)),
    }


def qualify(value, others, side):
    if value is None:
        return None
    return 1 + sum(
        (other < value if side == "defense" else other > value)
        for other in others
        if other is not None
    )


def check(data, folder, season, *, individual_path=None):
    individual = []
    rows, missing, rates_missing, last = reconstruct(data, season, individual)
    slices, clubs, weeks = expected_values(rows)
    index = json.loads((folder / "index.json").read_bytes())
    observed = 0
    checks = Counter()
    leader = []
    coverage_table = []
    case_stream = []
    for r in rows:
        if r["side"] == "offense":
            case_stream.append(
                [
                    r[k]
                    for k in (
                        "game",
                        "club",
                        "opp",
                        "target",
                        "period",
                        "y",
                        "n",
                        "app",
                        "credited",
                    )
                ]
            )
    edition = index["seasons"][str(season)]
    for dataset in index["datasets"]:
        ds = dataset["id"]
        if ds in {"period_qb_player_yards", "period_rb_player_yards"}:
            continue
        if ds not in TARGETS:
            raise ValueError("Reference encountered unknown dataset")
        read_weeks = set()
        for part in dataset["partitions"]:
            if part["season"] != season:
                continue
            w = part["week"]
            if w in read_weeks:
                raise ValueError("Duplicate rank partition week")
            read_weeks.add(w)
            body = (folder / part["path"]).read_bytes()
            if sha256(body).hexdigest() != part["sha256"]:
                raise AssertionError("Published rank hash mismatch")
            public = json.loads(body)
            pub = {(r["period"], r["side"], r["team"]): r for r in public}
            if (
                len(pub) != len(public)
                or len(pub) != 32 * 18
                or len(pub) != part["rows"]
            ):
                raise AssertionError("Incomplete or duplicate team-period population")
            for per in PERIODS:
                for side in ["offense", "defense"]:
                    totals = {
                        t: summary(slices[ds, per, side, w, t], TARGETS[ds][0])
                        for t in clubs
                    }
                    fields = [
                        "total_yards",
                        "production",
                        "efficiency",
                        "adjusted",
                        "adjusted_efficiency",
                    ]
                    candidate = {k: [s[k] for s in totals.values()] for k in fields}
                    for t, s in totals.items():
                        r = pub[per, side, t]
                        if (
                            r["source_revision"],
                            r["through_week"],
                            r["position"],
                            r["category"],
                            r["season"],
                            r["week"],
                        ) != (
                            edition["revision"],
                            w or last,
                            *TARGETS[ds][:2],
                            season,
                            w,
                        ):
                            raise AssertionError(
                                "Published source, rank calendar or role mismatch"
                            )
                        for field, v in s.items():
                            checks[field] += 1
                            if isinstance(v, Fraction):
                                v = round(float(v), 8)
                            if r[field] != v:
                                raise AssertionError(
                                    (ds, w, per, side, t, field, r[field], v)
                                )
                        for field in fields:
                            rank = qualify(s[field], candidate[field], side)
                            checks[field + "_rank"] += 1
                            if rank != r[field + "_rank"]:
                                raise AssertionError(
                                    (
                                        ds,
                                        w,
                                        per,
                                        side,
                                        t,
                                        field + "_rank",
                                        r[field + "_rank"],
                                        rank,
                                    )
                                )
                        observed += 1
                    if (
                        w == 0
                        and side == "defense"
                        and per in PERIODS[:6]
                        and ds in list(TARGETS)[:2]
                    ):
                        ranked = [
                            (t, s)
                            for t, s in totals.items()
                            if s["production"] is not None
                        ]
                        for direction, bound in [("least", min), ("most", max)]:
                            edge = bound(s["production"] for t, s in ranked)
                            leader.append(
                                dict(
                                    target=ds,
                                    period=per,
                                    side=side,
                                    bound=direction,
                                    teams=[
                                        t for t, s in ranked if s["production"] == edge
                                    ],
                                    yards_per_known_game=round(float(edge), 4),
                                    represented=[
                                        dict(
                                            team=t,
                                            yards=s["yards"],
                                            eligible_games=s["games"],
                                            known_games=s["known_games"],
                                            zero_yard_game_periods=s["verified_zeros"],
                                            paired_attempts=s["opportunities"],
                                        )
                                        for t, s in ranked
                                        if s["production"] == edge
                                    ],
                                )
                            )
                    if w == 0 and side == "offense" and per in ["FULL", "OT"]:
                        coverage_table.append(
                            dict(
                                target=ds,
                                period=per,
                                eligible_games=sum(s["games"] for s in totals.values()),
                                known_games=sum(
                                    s["known_games"] for s in totals.values()
                                ),
                                rate_games=sum(
                                    s["rate_games"] for s in totals.values()
                                ),
                                verified_zeros=sum(
                                    s["verified_zeros"] for s in totals.values()
                                ),
                            )
                        )
        if read_weeks != {0, *weeks}:
            raise ValueError("Incomplete season partition calendar")
    cases = sorted(case_stream, key=lambda x: (*x[:5],))
    summary_out = dict(
        season=season,
        source=edition["revision"],
        source_uri=edition["source_url"],
        games=edition["games"],
        last_week=last,
        rows=observed,
        checked_fields=dict(checks),
        case_level_reference_sha256=sha256(pack(cases)).hexdigest(),
        original_qualified_games=coverage_table,
        missing_role_team_games=len(missing),
        known_yardage_unqualified_attempts=rates_missing,
        seasonal_defense_leaders=leader,
    )
    from .rs_period_ranks_individual_reference import verify_player_rankings

    summary_out["player_ranking_reference"] = verify_player_rankings(
        folder, season, index, individual
    )
    player_cases = pack(sorted(individual))
    summary_out["player_case_level_reference_sha256"] = sha256(player_cases).hexdigest()
    if individual_path is not None:
        individual_path.write_bytes(gzip.compress(player_cases, mtime=0))
    return summary_out, cases


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--season", type=int, required=True)
    p.add_argument("--pack", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    o = p.parse_args()
    with gzip.open(o.input, "rt") as f:
        data = json.load(f)
    o.output.mkdir(parents=True, exist_ok=True)
    result, cases = check(
        data,
        o.pack,
        o.season,
        individual_path=o.output / f"{o.season}-reference-player-cases.json.gz",
    )
    (o.output / f"{o.season}-reference.json").write_bytes(pack(result))
    (o.output / f"{o.season}-reference-cases.json.gz").write_bytes(
        gzip.compress(pack(cases), mtime=0)
    )
    print(
        o.season,
        result["rows"],
        sum(result["checked_fields"].values()),
        result["case_level_reference_sha256"],
    )


if __name__ == "__main__":
    main()

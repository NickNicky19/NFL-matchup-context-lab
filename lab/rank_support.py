"""Week 13 source-qualified defensive ranks and sensitivity to games, weeks and missing roles."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_EVEN
import json
import sqlite3
from pathlib import Path

from . import tactical_inputs as source
from .release import validate_pack
from .tactical_credits import DEN, Ledger, divide, measure


EDITION = "defense-support-v2"
ORIGINAL_COMMIT = "0994032d88b28239fbb3a0685f994d7548a7e31d"
ORIGINAL_SHA = "7fe8e177f76feb1b46bae2cc6a772439bd96b9835274a5d724cfc03883c87789"
SOURCE_URL = f"https://github.com/NickNicky19/NFL-matchup-context-lab/blob/{ORIGINAL_COMMIT}/site/data/research/defense/2026-w13.json"
RECOGNIZED_ROLE_LABELS = {"QB", "RB", "HB", "FB", "TE", "WR", "CB"}
CONFIRMED = {"Offensive snaps", "Offensive credit without linked offensive snaps", "Nonoffensive snaps only"}
COUNT_CATEGORIES = {"pass_att", "pass_cmp", "pass_td", "pass_int", "rec", "rush_att"}
METRICS = (
    "native",
    "zero_only",
    "native_rate",
    "overlay",
    "overlay_rate",
    "reconciled",
    "reconciled_rate",
    "offense",
    "group_v1",
    "group_v2",
    "group_efficiency",
    "opponent_efficiency",
)
EXAMPLES = (
    ("CLE", "RB", "rec"),
    ("JAX", "QB", "pass_td"),
    ("JAX", "RB", "rush_att"),
    ("JAX", "TE", "rec_yd"),
    ("KC", "QB", "pass_td"),
    ("LAR", "RB", "rush_yd"),
    ("LAR", "RB", "rush_rec_yd"),
    ("MIA", "QB", "rush_yd"),
    ("MIN", "QB", "pass_att"),
    ("MIN", "QB", "pass_cmp"),
    ("MIN", "QB", "pass_yd"),
)


def read(path):
    return json.loads(path.read_bytes())


def qualifier(r, independent_den):
    """Preserve literals. Require bound independent participation for newly credited values."""
    old = r["corrected"]
    evidence = r["independent_value"]
    if r["source_conflict"] or (old is not None and evidence is not None and old != evidence):
        return None, None, "Conflicting outcome"
    if r["gsis"] and r["participation_state"] in CONFIRMED and evidence is not None:
        den = independent_den
        if den is None or den <= 0 or (r["category"] in COUNT_CATEGORIES and not 0 <= evidence <= den):
            den = None
        return evidence, den, "Independent credit and participation"
    if old is not None:
        return (
            old,
            r["corrected_den"] if not r["exposure_conflict"] else None,
            "Retained labelled source value",
        )
    return None, None, r["participation_state"]


def confirmed_role(box, snap, roster):
    """The narrower HB label is acceptable only with exact weekly box and roster RB agreement."""
    return "RB" if box == "RB" and snap == "HB" and roster == {"RB"} else None


def role_bounds(pos, base, claims):
    """Conservative range conditional on the named source-role set; preserve signed credits."""
    strict = base
    low = high = base
    strict_known = True
    for resolved, candidates, value in claims:
        if resolved:
            if pos == resolved:
                low += value
                high += value
                strict += value
        elif value:
            strict_known = False
            if not candidates or pos in candidates:
                low += min(0, value)
                high += max(0, value)
    return strict if strict_known else None, low, high


def uncertain_roles(ledger):
    by_side = defaultdict(list)
    detail = []
    for (g, team, pid), credits in sorted(ledger.credit_by_game.items()):
        if not pid or ledger.position(g, team, pid) != "Unknown":
            continue
        week = int(ledger.games[g]["week"])
        box = ledger.box.get((g, team, pid), {}).get("position")
        snap = ledger.snaps.get((g, team, pid), {}).get("position")
        roster = ledger.roster.get((week, team, pid), set())
        assigned = confirmed_role(box, snap, roster)
        # Use only three bound source descriptions for the conditional role envelope.
        # A missing or unrecognised description leaves every group possible.
        described = {box, snap} | roster
        candidates = None
        if box and snap and roster and described <= RECOGNIZED_ROLE_LABELS:
            candidates = {"RB" if item == "HB" else item for item in described}
        row = dict(
            event=g,
            week=week,
            team=team,
            player=pid,
            box=box,
            snap=snap,
            roster=sorted(roster),
            confirmed=assigned,
            candidate_roles=sorted(candidates) if candidates else None,
            official_credits=dict(credits),
        )
        detail.append(row)
        by_side[g, team].append(row)
    return by_side, detail


def game_revision(record, by_side):
    fields = ("rush_yd", "rec_yd") if record["category"] == "rush_rec_yd" else (record["category"],)
    if set(record["withheld"]) - {"unallocated player role"}:
        return None, None, None
    unknown = []
    for r in by_side.get((record["event"], record["team"]), []):
        v = sum(r["official_credits"].get(field, 0) for field in fields)
        unknown.append((r["confirmed"], r["candidate_roles"], v))
    total, low, high = role_bounds(record["position"], record["provisional_sum"], unknown)
    if record["group_total"] is not None and total != record["group_total"]:
        raise ValueError("An earlier certified group total changed")
    return total, low, high


def rank(values, descending=False):
    ordered = sorted((v for v in values.values() if v is not None), reverse=descending)
    lookup = {}
    for i, value in enumerate(ordered, 1):
        lookup.setdefault(value, i)
    return {key: lookup.get(value) for key, value in values.items()}


def rank_bounds(intervals, descending=False):
    result = {}
    for team, (low, high) in intervals.items():
        if low is None or high is None:
            result[team] = (1, len(intervals))
            continue
        others = [v for k, v in intervals.items() if k != team]
        if descending:
            best = sum(a is not None and a > high for a, _ in others)
            worst = sum(b is None or b > low for _, b in others)
        else:
            best = sum(b is not None and b < low for _, b in others)
            worst = sum(a is None or a < high for a, _ in others)
        result[team] = best + 1, worst + 1
    return result


def add(totals, group, team, event, week, metric, value, exposure=1):
    if value is None or exposure is None or exposure <= 0:
        return
    for key in (("all", ""), ("game", event), ("week", week)):
        pair = totals[group, metric, team, *key]
        pair[0] += value
        pair[1] += exposure


def ratio_minus(total, removed):
    return divide(total[0] - removed[0], total[1] - removed[1])


def all_ranks(teams, group, metric, totals, blocks):
    descending = group[1] == "pass_int"
    full = {t: totals[group, metric, t, "all", ""] for t in teams}
    point = {t: divide(*pair) for t, pair in full.items()}
    full_rank = rank(point, descending)
    spans = {t: {k: [] for k in ("game", "week")} for t in teams}
    for kind, identifiers in blocks.items():
        for block in identifiers:
            values = {
                t: ratio_minus(full[t], totals.get((group, metric, t, kind, block), (0, 0))) for t in teams
            }
            for t, n in rank(values, descending).items():
                if n is not None:
                    spans[t][kind].append(n)
    result = {}
    for t in teams:
        result[t] = {metric: point[t], metric + "_rank": full_rank[t]}
        for kind, vals in spans[t].items():
            result[t][f"{metric}_{kind}_min_rank"] = min(vals) if vals else None
            result[t][f"{metric}_{kind}_max_rank"] = max(vals) if vals else None
            if vals and len(vals) != len(blocks[kind]):
                result[t][f"{metric}_{kind}_unranked"] = len(blocks[kind]) - len(vals)
    return result


def aggregate(native, games, independent, ledger):
    totals = defaultdict(lambda: [0, 0])
    groups = defaultdict(Counter)
    cases = []
    game_cases = []
    seen = set()
    official = {}
    for r in native:
        key = (r["nflverse_game"], r["team"], r["player_id"], r["category"])
        if key in seen or not 1 <= r["week"] < source.WEEK:
            raise ValueError("Duplicate or out-of-scope case")
        seen.add(key)
        g = (r["position"], r["category"])
        team, ev, w = r["opponent"], r["nflverse_game"], r["week"]
        if (
            ledger.espn.get(r["event"]) != ev
            or int(ledger.games[ev]["week"]) != w
            or not ledger.side(ev, r["team"], team)
        ):
            raise ValueError("Native team, opponent or event lost its original binding")
        mapped = ledger.sleeper.get((w, r["team"], r["player_id"]))
        if r["gsis"] and mapped and r["gsis"] != mapped:
            raise ValueError("Native player no longer matches its weekly identity")
        counts = groups[g, team]
        if not r["appearance"]:
            counts["outside_positive_appearance"] += 1
            continue
        person = ev, r["team"], r["gsis"]
        if r["gsis"] and person not in official:
            official[person] = ledger.person_stats(*person)[0]
        stats = official.get(person, {})
        if measure(stats, r["category"]) != r["independent_value"]:
            raise ValueError("Independent case value changed")
        val, den, state = qualifier(r, measure(stats, DEN[r["category"]]))
        row = dict(r, qualified=val, qualified_den=den, evidence=state)
        cases.append(row)
        counts["appearances"] += 1
        counts["nonoffensive"] += r["participation_state"] == "Nonoffensive snaps only"
        counts["unknown_after"] += val is None
        counts["exposure_conflict"] += r["exposure_conflict"]
        counts["native_missing_confirmed_zero"] += r["native"] is None and val == 0
        counts["native_missing_confirmed_nonzero"] += r["native"] is None and val not in (None, 0)
        counts["missing_overlay_recovered_zero"] += r["corrected"] is None and val == 0
        counts["missing_overlay_recovered_nonzero"] += r["corrected"] is None and val not in (None, 0)
        counts["literal_fallback"] += state == "Retained labelled source value"
        counts["unbound_unresolved"] += val is None and not r["gsis"]
        counts["participation_unresolved"] += (
            val is None and bool(r["gsis"]) and r["participation_state"] not in CONFIRMED
        )
        counts["zero_assertion_held"] += val is None and r["independent_value"] == 0
        for metric, v, exposure in (
            ("native", r["native"], r["native_den"]),
            ("overlay", r["corrected"], r["corrected_den"]),
            ("reconciled", val, den),
        ):
            counts[metric + "_known"] += v is not None
            counts[metric + "_zeros"] += v == 0
            matches = v is not None and exposure is not None and exposure > 0
            counts[metric + "_pairs"] += matches
            counts[metric + "_opportunities"] += exposure if matches else 0
            add(totals, g, team, ev, w, metric, v)
            add(totals, g, team, ev, w, metric + "_rate", v, exposure)
        # Isolate the change from recovering verified zeros. Later nonzero additions stay outside this sensitivity.
        zero_only = r["native"] if r["native"] is not None else (0 if val == 0 else None)
        add(totals, g, team, ev, w, "zero_only", zero_only)
        if r["participation_state"] in {"Offensive snaps", "Offensive credit without linked offensive snaps"}:
            counts["offense_appearances"] += 1
            add(totals, g, team, ev, w, "offense", val)
    by_side, detail = uncertain_roles(ledger)
    seen_games = set()
    event_weeks = {}
    for r in games:
        g = (r["position"], r["category"])
        t, e, w = r["opponent"], r["event"], r["week"]
        key = g, t, e
        if key in seen_games or not 1 <= w < source.WEEK or (e in event_weeks and event_weeks[e] != w):
            raise ValueError("Duplicate group game or inconsistent week")
        seen_games.add(key)
        event_weeks[e] = w
        new, low, high = game_revision(r, by_side)
        game_cases.append(
            dict(
                event=e,
                week=w,
                team=r["team"],
                opponent=t,
                position=g[0],
                category=g[1],
                original=r["group_total"],
                strict=new,
                role_low=low,
                role_high=high,
            )
        )
        counts = groups[g, t]
        counts["scheduled_games"] += 1
        counts["original_complete_games"] += r["group_total"] is not None
        counts["strict_complete_games"] += new is not None
        if low is not None and high is not None:
            counts["role_bounds_games"] += 1
            counts["role_determinate_games"] += low == high
            counts["role_bounds_low_sum"] += low
            counts["role_bounds_high_sum"] += high
        add(totals, g, t, e, w, "group_v1", r["group_total"])
        add(totals, g, t, e, w, "group_v2", new)
        add(totals, g, t, e, w, "group_efficiency", r["paired_sum"], r["opportunities"])
        add(totals, g, t, e, w, "opponent_efficiency", r["rate_residual"], r["opportunities"])
        counts["independent_opportunities"] += r["opportunities"]
        counts["opponent_baseline_games"] += r["rate_residual"] is not None
    blocks = {"game": sorted(event_weeks), "week": sorted(set(event_weeks.values()))}
    ref = {(r["position"], r["category"], r["team"]): r for r in independent}
    records = []
    for g in sorted({g for g, _ in groups}):
        teams = sorted(t for group, t in groups if group == g)
        if len(teams) != 32:
            raise ValueError("Partial ranking frame")
        rows = {}
        bounds = {}
        for t in teams:
            c = dict(groups[g, t])
            ng = c["scheduled_games"]
            valid = ng and c["role_bounds_games"] == ng
            low = divide(c.pop("role_bounds_low_sum"), ng) if valid else None
            high = divide(c.pop("role_bounds_high_sum"), ng) if valid else None
            bounds[t] = low, high
            c.update(
                team=t,
                position=g[0],
                category=g[1],
                season=source.SEASON,
                week=source.WEEK,
                model=EDITION,
                role_group_low=low,
                role_group_high=high,
                denominator=DEN[g[1]],
                source_revision=source.BOARD,
            )
            for m in ("native", "overlay", "reconciled"):
                c[m + "_coverage"] = divide(c[m + "_known"], c["appearances"])
                c[m + "_games"] = sum(totals.get((g, m, t, "game", e), (0, 0))[1] > 0 for e in event_weeks)
            c["status"] = (
                "Native coverage below 60%"
                if 5 * c["native_known"] < 3 * c["appearances"]
                else "Native coverage below 80%"
                if 5 * c["native_known"] < 4 * c["appearances"]
                else "Native coverage at least 80% · inspect sensitivity"
            )
            rows[t] = c
        for m in METRICS:
            for t, entry in all_ranks(teams, g, m, totals, blocks).items():
                rows[t].update(entry)
        for t, (lo, hi) in rank_bounds(bounds, g[1] == "pass_int").items():
            rows[t]["role_best_rank"], rows[t]["role_worst_rank"] = lo, hi
        for t, r in rows.items():
            original = ref.pop((*g, t))
            checks = {
                "native": "allowed_mean",
                "native_rank": "rank",
                "native_rate": "per_opportunity",
                "native_rate_rank": "rate_rank",
                "native_known": "known_outcomes",
                "appearances": "appearances",
                "native_pairs": "paired",
                "native_opportunities": "opportunities",
                "denominator": "denominator",
            }
            if any(r[k] != original[v] for k, v in checks.items()):
                raise ValueError(f"Published ranking parity failed for {g}, {t}")
            records.append(r)
    if ref:
        raise ValueError("Additional native records outside the verified frame")
    return records, cases, game_cases, detail


def reference_ranks(rows, cases, games):
    """Re-qualify each appearance in SQL, then rank grouped sums with a SQL window."""
    db = sqlite3.connect(":memory:")
    # SQLite ROUND uses a different tie rule. Independently implement the declared
    # Python binary64-to-five-decimal nearest-even rule, including exact halfway inputs.
    unit = Decimal("0.00001")
    db.create_function(
        "round5_even",
        1,
        lambda v: float(Decimal.from_float(v).quantize(unit, rounding=ROUND_HALF_EVEN)),
        deterministic=True,
    )
    try:
        db.execute(
            "CREATE TABLE cases(team,pos,cat,raw,raw_den,overlay,overlay_den,official,credit_den,identity,participation,conflict)"
        )
        db.executemany(
            "INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                (
                    r["opponent"],
                    r["position"],
                    r["category"],
                    r["native"],
                    r["native_den"],
                    r["corrected"],
                    r["corrected_den"],
                    r["independent_value"],
                    r["qualified_den"],
                    r["gsis"],
                    r["participation_state"],
                    r["source_conflict"],
                )
                for r in cases
            ),
        )
        db.execute("""CREATE VIEW persons AS SELECT *, CASE
                       WHEN conflict=1 OR overlay != official THEN NULL
                       WHEN identity IS NOT NULL AND official IS NOT NULL AND participation IN
                        ('Offensive snaps','Offensive credit without linked offensive snaps','Nonoffensive snaps only')
                        THEN official ELSE overlay END AS value
                      FROM cases""")
        db.execute("CREATE TABLE games(team,pos,cat,old,strict)")
        db.executemany(
            "INSERT INTO games VALUES(?,?,?,?,?)",
            ((r["opponent"], r["position"], r["category"], r["original"], r["strict"]) for r in games),
        )
        measurements = {
            "native": ("persons", "raw", "1"),
            "native_rate": ("persons", "raw", "raw_den"),
            "overlay": ("persons", "overlay", "1"),
            "overlay_rate": ("persons", "overlay", "overlay_den"),
            "zero_only": ("persons", "COALESCE(raw, CASE WHEN value=0 THEN 0 END)", "1"),
            "reconciled": ("persons", "value", "1"),
            "reconciled_rate": ("persons", "value", "credit_den"),
            "group_v1": ("games", "old", "1"),
            "group_v2": ("games", "strict", "1"),
        }
        checks = 0
        for method, (table, field, den) in measurements.items():
            # Identifiers and expressions all come from the closed collection above.
            sql = f"""WITH a AS (SELECT team,pos,cat,round5_even(1.0*sum({field})/sum({den})) AS average
                          FROM {table} WHERE ({field}) IS NOT NULL AND ({den})>0 GROUP BY team,pos,cat)
                       SELECT team,pos,cat,average,rank() OVER (PARTITION BY pos,cat
                           ORDER BY CASE WHEN cat='pass_int' THEN -average ELSE average END) FROM a"""
            given = {(a, b, c): (v, i) for a, b, c, v, i in db.execute(sql)}
            for r in rows:
                actual = given.pop((r["team"], r["position"], r["category"]), (None, None))
                if actual != (r[method], r[method + "_rank"]):
                    raise ValueError(
                        f"SQL rank reference differs for {method}: {r['team']}/{r['category']} {actual}"
                    )
                checks += 1
            if given:
                raise ValueError("Unexpected groups in SQL rank reference")
        return checks
    finally:
        db.close()


def summarize(rows, cases, game_cases, detail):
    def roll(chunk):
        fields = (
            "appearances",
            "native_known",
            "overlay_known",
            "reconciled_known",
            "native_zeros",
            "native_missing_confirmed_zero",
            "native_missing_confirmed_nonzero",
            "nonoffensive",
            "unbound_unresolved",
            "participation_unresolved",
            "reconciled_zeros",
            "literal_fallback",
            "unknown_after",
            "missing_overlay_recovered_zero",
            "missing_overlay_recovered_nonzero",
            "zero_assertion_held",
            "original_complete_games",
            "strict_complete_games",
            "scheduled_games",
            "role_determinate_games",
        )
        out = {k: sum(r.get(k, 0) for r in chunk) for k in fields}
        for m in ("native", "overlay", "reconciled"):
            out[m + "_below_60"] = sum(5 * r[m + "_known"] < 3 * r["appearances"] for r in chunk)
            out[m + "_below_80"] = sum(5 * r[m + "_known"] < 4 * r["appearances"] for r in chunk)
        return out

    names = (
        "native_rank",
        "native_rate_rank",
        "zero_only_rank",
        "overlay_rank",
        "overlay_rate_rank",
        "reconciled_rank",
        "reconciled_rate_rank",
        "group_v1_rank",
        "group_v2_rank",
        "group_efficiency_rank",
        "opponent_efficiency_rank",
        "appearances",
        "native_known",
        "overlay_known",
        "reconciled_known",
        "native_missing_confirmed_zero",
        "native_missing_confirmed_nonzero",
        "nonoffensive",
        "original_complete_games",
        "strict_complete_games",
        "scheduled_games",
        "role_best_rank",
        "role_worst_rank",
        "reconciled_game_min_rank",
        "reconciled_game_max_rank",
    )
    indexed = {(r["team"], r["position"], r["category"]): r for r in rows}
    first = [r for r in rows if r["native_rank"] == 1]
    high = [r for r in rows if 5 * r["native_known"] >= 4 * r["appearances"]]
    categories = sorted({(r["position"], r["category"]) for r in rows})
    total = roll(rows)
    total.update(
        rows=len(rows),
        first_places=len(first),
        first_below_80=sum(5 * r["native_known"] < 4 * r["appearances"] for r in first),
        first_below_60=sum(5 * r["native_known"] < 3 * r["appearances"] for r in first),
        native_first_still_first=sum(r["reconciled_rank"] == 1 for r in first),
        changed_native_to_zero_only=sum(r["native_rank"] != r["zero_only_rank"] for r in rows),
        changed_zero_only_to_reconciled=sum(r["zero_only_rank"] != r["reconciled_rank"] for r in rows),
        changed_native_to_reconciled=sum(r["native_rank"] != r["reconciled_rank"] for r in rows),
        changed_native_to_reconciled_rate=sum(
            r["native_rate_rank"] != r["reconciled_rate_rank"] for r in rows
        ),
        reconciled_rank_moves_after_one_game=sum(
            r["reconciled_game_min_rank"] != r["reconciled_game_max_rank"] for r in rows
        ),
        high_coverage_native_rank_moves_after_one_game=sum(
            r["native_game_min_rank"] != r["native_game_max_rank"] for r in high
        ),
        unique_native_players=len({r["player_id"] for r in cases}),
        unique_native_player_games=len({(r["nflverse_game"], r["team"], r["player_id"]) for r in cases}),
        native_missing_eligible=sum(r["native"] is None for r in cases),
        explicitly_bound_original_values=sum(
            r["native"] is not None and r["evidence"] == "Independent credit and participation" for r in cases
        ),
        nfl_games=len({r["event"] for r in game_cases}),
        zero_restored_offensive_snaps=sum(
            r["native"] is None and r["qualified"] == 0 and r["participation_state"] == "Offensive snaps"
            for r in cases
        ),
        zero_restored_nonoffensive=sum(
            r["native"] is None
            and r["qualified"] == 0
            and r["participation_state"] == "Nonoffensive snaps only"
            for r in cases
        ),
        zero_restored_offensive_credit=sum(
            r["native"] is None
            and r["qualified"] == 0
            and r["participation_state"] == "Offensive credit without linked offensive snaps"
            for r in cases
        ),
        smallest_game_sample=min(r["native_games"] for r in rows),
        largest_game_sample=max(r["native_games"] for r in rows),
    )
    largest = sorted(
        rows,
        key=lambda r: (
            -abs(r["native_rank"] - r["reconciled_rank"]),
            r["position"],
            r["category"],
            r["team"],
        ),
    )[:12]
    patterns = Counter((r["box"], r["snap"], tuple(r["roster"]), r["confirmed"]) for r in detail)
    return dict(
        model=EDITION,
        season=source.SEASON,
        as_of_week=source.WEEK,
        totals=total,
        role_claims=[
            dict(box=a, snap=b, roster=c, accepted=d, player_games=n)
            for (a, b, c, d), n in sorted(patterns.items())
        ],
        categories=[
            dict(
                position=p, category=c, **roll([r for r in rows if (r["position"], r["category"]) == (p, c)])
            )
            for p, c in categories
        ],
        examples=[
            dict(team=k[0], position=k[1], category=k[2], **{n: indexed[k][n] for n in names})
            for k in EXAMPLES
        ],
        largest_raw_changes=[{k: r[k] for k in ("team", "position", "category", *names)} for r in largest],
    )


def publish(rows, dest):
    id_ = "defensive_rank_support"
    first = (
        "team position category native_rank reconciled_rank reconciled_rate_rank group_v2_rank "
        "group_efficiency_rank status native_known appearances native_coverage overlay_known reconciled_known "
        "reconciled_coverage native_missing_confirmed_zero native_missing_confirmed_nonzero unknown_after "
        "reconciled_game_min_rank reconciled_game_max_rank strict_complete_games scheduled_games "
        "role_best_rank role_worst_rank season week model"
    )
    labels = {
        "native_rank": "Original production rank per known player-game",
        "reconciled_rank": "Reconciled production rank per player-game",
        "group_v2_rank": "Position-group rank per complete NFL game (role revision)",
        "reconciled_rate_rank": "Reconciled efficiency rank per opportunity",
        "group_efficiency_rank": "Efficiency rank, independent offensive cohort",
        "native_known": "Original known outcomes",
        "reconciled_known": "Reconciled known outcomes",
        "appearances": "Native recorded appearances",
        "native_missing_confirmed_zero": "Recovered zeros from original missing",
        "native_missing_confirmed_nonzero": "Recovered nonzeros from original missing",
        "unknown_after": "Still unknown in the appearance cohort",
        "reconciled_game_min_rank": "Best rank with one game removed",
        "reconciled_game_max_rank": "Worst rank with one game removed",
        "role_best_rank": "Best full-schedule rank under source-role bounds",
        "role_worst_rank": "Worst full-schedule rank under source-role bounds",
        "strict_complete_games": "Complete position-group games after role review",
        "scheduled_games": "Completed NFL games on schedule",
        "status": "Original coverage diagnostic",
        "evidence": "Evidence status",
        "reconciled_coverage": "Reconciled known fraction",
        "overlay_known": "Prior corrected-overlay outcomes",
        "native_coverage": "Original known fraction",
        "native_rate_rank": "Original efficiency rank per opportunity",
        "opponent_efficiency_rank": "Rank vs earlier offensive efficiency",
    }
    columns = list(dict.fromkeys(first.split() + sorted({k for r in rows for k in r})))
    parts = []
    for start in range(0, len(rows), 256):
        target = f"{id_}/2026-w13-{start // 256 + 1:02}.json"
        source.put(dest / target, rows[start : start + 256])
        parts.append(
            dict(
                path=target,
                rows=len(rows[start : start + 256]),
                week=13,
                season=2026,
                sha256=source.digest((dest / target).read_bytes()),
            )
        )
    as_of = max(r["observed_at"] for r in source.REVISIONS.values())
    d = dict(
        id=id_,
        title="Defensive rank support and missing zeros",
        section="defense",
        description="Compare ranks within one position and category. Rank 1 means least production allowed, or most interceptions forced. The original coverage flags use known outcomes among recorded appearances. Even ranks above 80% can change when one game is removed.",
        denominator="Reconciled production uses known values per native appearance. Rate uses matched positive exposure. Independent group totals count complete NFL games. Leave-one-game and leave-one-week ranks remove that entire NFL block league-wide. Source-role bounds span feasible per-game position credits. Both ranges describe sensitivity and have no confidence level.",
        columns=[dict(key=k, label=labels.get(k, k.replace("_", " ").capitalize())) for k in columns],
        rows=len(rows),
        partitions=parts,
        source_url=SOURCE_URL,
        as_of=as_of,
        status="Retrospective statistical evidence",
    )
    source.put(
        dest / "manifest.json",
        dict(
            schema_version=1,
            edition=EDITION,
            season=2026,
            week=13,
            as_of=as_of,
            revision=source.BOARD,
            datasets=[d],
        ),
    )
    validate_pack(dest / "manifest.json")


def run(results, external, reference, report, pack, private=None):
    ref = reference / "defense/2026-w13.json"
    if source.digest(ref.read_bytes()) != ORIGINAL_SHA:
        raise ValueError("Original Week 13 partition is outside the specified revision")
    ledger = Ledger(external, external / "play_stats_2026.rds")
    rows, cases, game_cases, detail = aggregate(
        read(results / "native_cases.json"), read(results / "position_games.json"), read(ref), ledger
    )
    result = summarize(rows, cases, game_cases, detail)
    result["sqlite_value_and_rank_checks"] = reference_ranks(rows, cases, game_cases)
    result["inputs"] = {
        str(p.name): source.digest(p.read_bytes())
        for p in (results / "native_cases.json", results / "position_games.json", ref)
    }
    result["source_revision"] = source.BOARD
    result["original_partition_url"] = SOURCE_URL
    result["external_sources"] = {
        k: {**source.LOCK, **source.REVISIONS}[k]["sha256"]
        for k in (
            source.SCHEDULE,
            source.ROLE,
            source.SNAP,
            source.TEAM,
            source.PLAYER,
            "play_stats_2026.rds",
            "players.csv.gz",
        )
    }
    source.put(report, result)
    publish(rows, pack)
    if private:
        source.put(private / "rank-support-cases.json", cases)
        source.put(private / "rank-support-group-games.json", game_cases)
        source.put(private / "rank-support-role-claims.json", detail)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("results", "external", "reference", "report", "pack"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--private", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(**vars(args))["totals"], sort_keys=True))

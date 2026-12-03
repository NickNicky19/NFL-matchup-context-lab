"""Independent native replay, same-cohort repairs and credit-complete position/team-games."""

from collections import defaultdict, Counter
from statistics import mean
import json
from . import tactical_inputs as src
from .reproduce_rates import POSITION_CATEGORIES, TEAMS
from .tactical_credits import DEN, FIELDS, divide, measure, num, team


def competition(rows, field, target, grouping):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in grouping)].append(r)
    for group in groups.values():
        descending = group[0].get("category") == "pass_int"
        vals = sorted([r[field] for r in group if r.get(field) is not None], reverse=descending)
        ranks = {}
        for i, v in enumerate(vals, 1):
            ranks.setdefault(v, i)
        for r in group:
            r[target] = ranks.get(r.get(field))


def native_rows(cache, overlay):
    overlays = {(r["week"], r["event"], str(r["player"])): r for r in overlay}
    rows = []
    games = {}
    seen = set()
    for wk in range(1, src.WEEK):
        name = f"output/data/weeks/2026_w{wk:02}.json"
        spec = next(r for r in src.NATIVE["files"] if r["path"] == name)
        data = json.loads(src.check((cache / name).read_bytes(), spec))
        for g in data["games"]:
            if g["state"] != "post" or None in (num(g["home_score"]), num(g["away_score"])):
                raise ValueError("Nonfinal native historical game")
            if str(g["id"]) in games:
                raise ValueError("Duplicate native event")
            games[str(g["id"])] = (wk, team(g["away"]), team(g["home"]), g["away_score"], g["home_score"])
        for p in data["players"]:
            pos = p["pos"]
            if pos not in POSITION_CATEGORIES:
                continue
            e, pid = str(p["game_id"]), str(p["id"])
            t, o = team(p["team"]), team(p["opp"])
            if (wk, e, pid) in seen or games[e][0] != wk or {t, o} != set(games[e][1:3]):
                raise ValueError("Invalid native event/player/team")
            seen.add((wk, e, pid))
            raw = p.get("st") or {}
            if raw.get("_presence") is not None:
                raw = (raw["_presence"].get("original_row") or {}).get("stats") or {}
            repair = overlays.get((wk, e, pid), {})
            if repair and (team(repair["team"]), team(repair["opponent"])) != (t, o):
                raise ValueError("Repair identity mismatch")
            corrected = dict(raw)
            for k, v in repair.get("added", {}).items():
                if corrected.get(k) is None:
                    corrected[k] = v
            # Only an independently corroborated alternative may replace a literal in this separate view.
            for k, v in repair.get("alternative_values", {}).items():
                if raw.get(k) == repair.get("original", {}).get(k):
                    corrected[k] = v
            positive = any((num(raw.get(k)) or 0) > 0 for k in ("gp", "off_snp"))
            for cat in POSITION_CATEGORIES[pos]:
                pair = []
                for stats in (raw, corrected):
                    value = measure(stats, cat)
                    exposure = measure(stats, DEN[cat])
                    if (
                        cat in ("pass_att", "pass_cmp", "pass_td", "pass_int", "rush_att", "rec")
                        and value is not None
                        and value < 0
                    ):
                        value = None
                    invalid = (
                        exposure is None
                        or exposure <= 0
                        or (
                            cat in ("pass_att", "pass_cmp", "pass_td", "pass_int", "rush_att", "rec")
                            and value is not None
                            and value > exposure
                        )
                    )
                    pair.extend((value, None if invalid else exposure))
                a, n, b, m = pair
                reason = (
                    "No positive recorded appearance"
                    if not positive
                    else "Missing actual and positive denominator"
                    if a is None and n is None
                    else "Missing actual component"
                    if a is None
                    else "No matched positive denominator"
                    if n is None
                    else "Matched"
                )
                disputed = set(repair.get("differing_source_counts", {})) | set(
                    repair.get("disputed_source_assertions", {})
                )
                outcome_fields = {"rush_yd", "rec_yd"} if cat == "rush_rec_yd" else {cat}
                exposure_fields = set(DEN[cat].split("+"))
                rows.append(
                    dict(
                        week=wk,
                        event=e,
                        player_id=pid,
                        team=t,
                        opponent=o,
                        position=pos,
                        category=cat,
                        appearance=positive,
                        native=a,
                        native_den=n,
                        corrected=b,
                        corrected_den=m,
                        reason=reason,
                        offensive_snaps=num(raw.get("off_snp")),
                        source_conflict=bool(outcome_fields & disputed),
                        exposure_conflict=bool(exposure_fields & disputed),
                        conflict_components=sorted((outcome_fields | exposure_fields) & disputed),
                    )
                )
    return rows, games


def reference_offense(games, wk):
    earlier = defaultdict(list)
    residual = defaultdict(list)
    for w in range(1, wk):
        pending = []
        for _, (gw, a, h, ap, hp) in sorted(games.items()):
            if w != gw:
                continue
            for t, o, p, q in [(a, h, ap, hp), (h, a, hp, ap)]:
                if len(earlier[o]) >= 3:
                    residual[t].append(q - mean(x[0] for x in earlier[o]))
                pending.append((t, (p, q)))
        for t, s in pending:
            earlier[t].append(s)
    rows = [
        dict(
            team=t,
            points_for=divide(sum(a for a, _ in earlier[t]), len(earlier[t])),
            points_allowed=divide(sum(b for _, b in earlier[t]), len(earlier[t])),
            games=len(earlier[t]),
            allowed_residual=divide(sum(residual[t]), len(residual[t])),
            opponent_baselines=len(residual[t]),
        )
        for t in TEAMS
    ]
    for f, k, desc in [("points_for", "offense_rank", True), ("points_allowed", "defense_rank", False)]:
        nums = sorted([r[f] for r in rows if r[f] is not None], reverse=desc)
        for r in rows:
            r[k] = nums.index(r[f]) + 1 if r[f] is not None else None
    return rows


def position_games(ledger):
    results = []
    excluded = Counter()
    for (g, t), box in sorted(ledger.team_box.items()):
        w = int(box["week"])
        opp = ledger.opponent(g, t)
        people = ledger.people_by_side[g, t]
        details = {p: (ledger.position(g, t, p), *ledger.person_stats(g, t, p)) for p in people}
        for pos, cats in POSITION_CATEGORIES.items():
            for cat in cats:
                fields = ("rush_yd", "rec_yd") if cat == "rush_rec_yd" else (cat,)
                reasons = set()
                for f in fields:
                    if not ledger.valid.get((g, t, f)):
                        reasons.add("team total disagreement")
                    if f in ledger.credit_by_game.get((g, t, None), {}):
                        reasons.add("unassigned team credit")
                    for p, (player_role, stats, *_) in details.items():
                        credit = ledger.credit_by_game.get((g, t, p), {})
                        b = num(ledger.box.get((g, t, p), {}).get(FIELDS[f]))
                        if player_role == "Unknown" and (f in credit or b not in (None, 0)):
                            reasons.add("unallocated player role")
                        if b is not None and b != credit.get(f, 0):
                            reasons.add("player box/credit disagreement")
                total = sum(
                    sum(ledger.credit_by_game.get((g, t, p), {}).get(f, 0) for f in fields)
                    for p, d in details.items()
                    if d[0] == pos
                )
                app = []
                off = []
                heavy = []
                matched = []
                positive = 0
                off_count = 0
                high_count = 0
                for _, (r, st, sn, share, present) in details.items():
                    if r != pos:
                        continue
                    v = measure(st, cat)
                    n = measure(st, DEN[cat])
                    if present:
                        positive += 1
                        if v is not None:
                            app.append(v)
                    if sn and sn > 0:
                        off_count += 1
                        if v is not None:
                            off.append(v)
                            if n is not None and n > 0:
                                matched.append((v, n))
                        if share is not None and share >= 0.5:
                            high_count += 1
                            if v is not None:
                                heavy.append(v)
                unresolved = [
                    r for r in ledger.unbound_snaps if r["event"] == g and r["team"] == t and r["role"] == pos
                ]
                positive += sum(any((r[k] or 0) > 0 for k in ("off", "st", "defense")) for r in unresolved)
                off_count += sum((r["off"] or 0) > 0 for r in unresolved)
                high_count += sum(
                    (r["off"] or 0) > 0 and r["share"] is not None and r["share"] >= 0.5 for r in unresolved
                )
                for reason in reasons:
                    excluded[reason] += 1
                results.append(
                    dict(
                        event=g,
                        week=w,
                        team=t,
                        opponent=opp,
                        position=pos,
                        category=cat,
                        group_total=None if reasons else total,
                        provisional_sum=total,
                        withheld=sorted(reasons),
                        appearances=positive,
                        off_count=off_count,
                        high_count=high_count,
                        app_n=len(app),
                        app_sum=sum(app),
                        off_n=len(off),
                        off_sum=sum(off),
                        high_n=len(heavy),
                        high_sum=sum(heavy),
                        paired_n=len(matched),
                        paired_sum=sum(v for v, _ in matched),
                        opportunities=sum(n for _, n in matched),
                        unmapped_snap_rows=len(unresolved),
                    )
                )
    # A game's opponent-strength expectation is fixed before every game of its week.
    baseline = defaultdict(list)
    for w in range(1, src.WEEK):
        current = [r for r in results if r["week"] == w]
        for r in current:
            prior = baseline[r["team"], r["position"], r["category"]]
            totals = [p["group_total"] for p in prior if p["group_total"] is not None]
            rates = [p for p in prior if p["opportunities"] > 0]
            r["volume_residual"] = (
                r["group_total"] - mean(totals) if r["group_total"] is not None and len(totals) >= 3 else None
            )
            r["rate_residual"] = None
            if len(rates) >= 3 and r["opportunities"]:
                exp = sum(p["paired_sum"] for p in rates) / sum(p["opportunities"] for p in rates)
                r["rate_residual"] = r["paired_sum"] - r["opportunities"] * exp
        for r in current:
            baseline[r["team"], r["position"], r["category"]].append(r)
    return results, excluded


def reconcile(native, games, independent, reference_dir):
    nat = defaultdict(list)
    gp = defaultdict(list)
    for r in native:
        if r["appearance"]:
            nat[r["opponent"], r["position"], r["category"]].append(r)
    for r in independent:
        gp[r["opponent"], r["position"], r["category"]].append(r)
    rows = []
    for wk in range(1, src.WEEK + 1):
        batch = []
        for t in TEAMS:
            for pos, cats in POSITION_CATEGORIES.items():
                for cat in cats:
                    key = t, pos, cat
                    ns = [r for r in nat[key] if r["week"] < wk]
                    gs = [r for r in gp[key] if r["week"] < wk]
                    row = dict(
                        week=wk,
                        season=src.SEASON,
                        team=t,
                        position=pos,
                        category=cat,
                        denominator=DEN[cat],
                        model="defensive-measurements-v1",
                        source_revision=src.BOARD,
                        appearances=len(ns),
                        native_games=len({r["event"] for r in ns}),
                        scheduled_games=len(gs),
                    )
                    for field, prefix in [("native", "native"), ("corrected", "overlay")]:
                        vs = [r[field] for r in ns if r[field] is not None]
                        pairs = [
                            (r[field], r[field + "_den"])
                            for r in ns
                            if None not in (r[field], r[field + "_den"])
                        ]
                        den = sum(n for _, n in pairs)
                        row.update(
                            {
                                prefix + "_known": len(vs),
                                prefix + "_mean": divide(sum(vs), len(vs)),
                                prefix + "_rate": divide(sum(v for v, _ in pairs), den),
                                prefix + "_paired": len(pairs),
                                prefix + "_opps": den,
                                prefix + "_coverage": divide(len(vs), len(ns)),
                            }
                        )
                    native_values = defaultdict(list)
                    for r in ns:
                        if r["native"] is not None:
                            native_values[r["event"]].append(r["native"])
                    n_known = row["native_known"]
                    total_native = sum(sum(v) for v in native_values.values())
                    observed_drops = [
                        (total_native - sum(v)) / (n_known - len(v))
                        for v in native_values.values()
                        if n_known > len(v)
                    ]
                    row["native_omit_low"] = round(min(observed_drops), 5) if observed_drops else None
                    row["native_omit_high"] = round(max(observed_drops), 5) if observed_drops else None
                    all_tot = [r["group_total"] for r in gs if r["group_total"] is not None]
                    row["complete_games"] = len(all_tot)
                    row["group_mean"] = divide(sum(all_tot), len(all_tot))
                    row["group_coverage"] = divide(len(all_tot), len(gs))
                    drops = (
                        [(sum(all_tot) - v) / (len(all_tot) - 1) for v in all_tot]
                        if len(all_tot) >= 2
                        else []
                    )
                    row["omit_game_low"] = round(min(drops), 5) if drops else None
                    row["omit_game_high"] = round(max(drops), 5) if drops else None
                    for name, count in [("app", "appearances"), ("off", "off_count"), ("high", "high_count")]:
                        n = sum(r[name + "_n"] for r in gs)
                        row[name + "_mean"] = divide(sum(r[name + "_sum"] for r in gs), n)
                        row[name + "_known"] = n
                        row[name + "_eligible"] = sum(r[count] for r in gs)
                    row["opportunities"] = sum(r["opportunities"] for r in gs)
                    row["paired"] = sum(r["paired_n"] for r in gs)
                    row["efficiency"] = divide(sum(r["paired_sum"] for r in gs), row["opportunities"])
                    residuals = [r["volume_residual"] for r in gs if r["volume_residual"] is not None]
                    rate = [r for r in gs if r["rate_residual"] is not None]
                    row.update(
                        opponent_game_residual=divide(sum(residuals), len(residuals)),
                        opponent_game_support=len(residuals),
                        opponent_rate_residual=divide(
                            sum(r["rate_residual"] for r in rate), sum(r["opportunities"] for r in rate)
                        ),
                        opponent_rate_support=len(rate),
                    )
                    row["status"] = (
                        "Low native coverage"
                        if (row["native_coverage"] or 0) < 0.8 or row["native_games"] < 3
                        else "Descriptive"
                    )
                    row["group_status"] = (
                        "Insufficient complete games"
                        if len(all_tot) < 3 or (row["group_coverage"] or 0) < 0.8
                        else "Credit-reconciled"
                    )
                    batch.append(row)
        for f in (
            "native_mean",
            "native_rate",
            "overlay_mean",
            "overlay_rate",
            "group_mean",
            "app_mean",
            "off_mean",
            "high_mean",
            "efficiency",
            "opponent_game_residual",
            "opponent_rate_residual",
        ):
            competition(batch, f, f + "_rank", ["position", "category"])
        ds = reference_dir
        verify = {
            (r["team"], r["position"], r["category"]): r
            for r in json.loads((ds / f"defense/2026-w{wk:02}.json").read_bytes())
        }
        for r in batch:
            original = verify.pop((r["team"], r["position"], r["category"]))
            for a, b in [
                ("rank", "native_mean_rank"),
                ("rate_rank", "native_rate_rank"),
                ("known_outcomes", "native_known"),
                ("appearances", "appearances"),
                ("allowed_mean", "native_mean"),
                ("per_opportunity", "native_rate"),
                ("opportunities", "native_opps"),
                ("paired", "native_paired"),
            ]:
                if original[a] != r[b]:
                    raise ValueError(
                        f"Native reference parity W{wk} {r['team']}/{r['position']}/{r['category']} {a}: {original[a]} != {r[b]}"
                    )
        if verify:
            raise ValueError("Unexpected additional native defense keys")
        orig = {r["team"]: r for r in json.loads((ds / f"offense/2026-w{wk:02}.json").read_bytes())}
        for r in reference_offense(games, wk):
            if any(v != orig[r["team"]][k] for k, v in r.items()):
                raise ValueError(f"Native team scoring mismatch W{wk} {r}")
        rows.extend(batch)
    return rows

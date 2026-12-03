"""Propagate admitted revisions into outcome-time derivative views, preserving earlier issues."""

from collections import Counter, defaultdict
import json

from .period_stats import PER_DEN, periods


def read(path):
    return json.loads(path.read_bytes())


def full_total(period, available):
    """Regulation equals a source full-game total only when the game had no overtime."""
    return period == "FULL" or (period == "REG" and "OT" not in available)


def period_effects(adj, previous, roles, targets, groups):
    root = previous / "result"
    games = {(r["event"], r["team"]): r for r in read(root / "period_team_games.json")}
    positions = read(root / "period_position_games.json")
    player_games = read(root / "period_player_games.json")
    assigned = {(r["event"], r["team"], r["player"]): r["strict_v3"] for r in roles if r["strict_v3"]}
    position = {}

    def classify(g, t, p):
        key = (g, t, p)
        if key not in position:
            position[key] = assigned.get(key) or adj.ledger.position(g, t, p)
        return position[key]

    stats = defaultdict(Counter)
    disputed_fields = defaultdict(set)
    role_credits = Counter()
    for g, play, _, quarter, credits in read(root / "period_credit_plays.json"):
        for t, p, st in credits:
            role = classify(g, t, p)
            if role == "Unknown":
                disputed_fields[g, t].update(k for k, v in st.items() if v)
            if (g, t, p) in assigned and st:
                role_credits[g, t, p, play] += 1
            for per in periods(quarter):
                stats[g, t, role, per].update(st)
    strict = {(r["event"], r["team"], r["position"], r["category"]): r["strict"] for r in groups}
    revised_players = []
    touched_sides = defaultdict(set)
    target_positions = defaultdict(set)
    for key, r in targets.items():
        if r["accepted"] is None:
            continue
        g, t, p = key
        touched_sides[g, t].add(p)
        target_positions[g, t].add(classify(g, t, p))
    for r in player_games:
        key = r["event"], r["team"], r["gsis_id"]
        if key not in targets or targets[key]["accepted"] is None:
            continue
        official = targets[key]["accepted"]
        if r["periods"]["FULL"]["rec_tgt"] != targets[key]["old"]:
            raise ValueError("Original player full target does not match source release")
        for per, fields in r["periods"].items():
            actual = official if full_total(per, r["periods"]) else None
            revised_players.append(
                dict(
                    event=key[0],
                    team=key[1],
                    gsis=key[2],
                    period=per,
                    previous=fields["rec_tgt"],
                    corrected=actual,
                    receiving_yards=fields["rec_yd"],
                    yards_per_target=fields["rec_yd"] / actual
                    if fields["rec_yd"] is not None and actual
                    else None,
                    basis="Official game total"
                    if actual is not None
                    else "Corrected target lacks play attribution",
                )
            )
    # The player table intentionally excludes some players who did not register an
    # offensive snap/credit under its exact inclusion contract. Disclose any gaps.
    unrepresented = sorted(set(targets) - {(r["event"], r["team"], r["gsis"]) for r in revised_players})
    new_positions = []
    flows = Counter()
    by_period = defaultdict(Counter)
    for r in positions:
        g, t, role, cat, per = (r[k] for k in ("event", "team", "position", "category", "period"))
        ge = games[g, t]
        if per not in ge["periods"]:
            raise ValueError("Unobserved period")
        z = stats[g, t, role, per]
        den = PER_DEN[cat]
        eligible = ge["qualified"].get(cat) is True and cat not in disputed_fields[g, t]
        if (g, t, role, cat) in strict:
            eligible = strict[g, t, role, cat] is not None
            if eligible and per == "FULL" and z[cat] != strict[g, t, role, cat]:
                raise ValueError("Independent period credits disagree on certified full position total")
        actual = z[cat] if eligible else None
        exposure = None
        if eligible and den:
            if den == "team_target":
                exposure = ge["periods"][per].get("rec_tgt", 0) if ge["qualified"]["rec_tgt"] else None
            elif den == "dropback_credit":
                if {"pass_att", "sacks_taken"}.isdisjoint(disputed_fields[g, t]):
                    exposure = z["pass_att"] + z["sacks_taken"]
            elif den not in disputed_fields[g, t] and ge["qualified"].get(den):
                exposure = z[den]
        reasons = []
        # The source reported 15 exact player totals. No complete independent team,
        # role, location, quarter or depth target census was delivered for these sides.
        # A zero net change for two players cannot certify the allocation by quarter.
        if (role in target_positions[g, t] or "Unknown" in target_positions[g, t]) and cat == "rec_tgt":
            actual = None
            reasons.append("Role target census requires credited attribution")
        if den == "team_target" and touched_sides[g, t]:
            exposure = None
            reasons.append("Affected team target census")
        if den == "rec_tgt" and (role in target_positions[g, t] or "Unknown" in target_positions[g, t]):
            exposure = None
            reasons.append("Affected role target opportunity")
        if actual != r["actual"] or exposure != r["exposure"]:
            reason = "; ".join(reasons) or "Individually bound role and period credits"
            new_positions.append(
                dict(
                    event=g,
                    team=t,
                    position=role,
                    category=cat,
                    period=per,
                    previous=r["actual"],
                    corrected=actual,
                    previous_opportunities=r["exposure"],
                    corrected_opportunities=exposure,
                    reason=reason,
                )
            )
        for old, new, kind in ((r["actual"], actual, "actual"), (r["exposure"], exposure, "exposure")):
            if old == new:
                state = "preserved"
            elif old is None:
                state = "qualified"
            elif new is None:
                state = "withheld"
            else:
                state = "revised"
            flows[kind + "_" + state] += 1
            by_period[per][kind + "_" + state] += 1
    team_period_rows = sum(len(games[key]["periods"]) for key in touched_sides if touched_sides[key])
    target_sources = {key for key, r in targets.items() if r["accepted"] is not None}
    return (
        dict(
            period_position_rows=len(positions),
            changed_period_position_rows=len(new_positions),
            period_position_cells=dict(flows),
            by_period={p: dict(c) for p, c in sorted(by_period.items())},
            affected_player_target_games=len(target_sources),
            player_game_targets_present=len(target_sources) - len(unrepresented),
            affected_player_period_target_cells=len(revised_players),
            qualified_player_full_or_regulation=sum(r["corrected"] is not None for r in revised_players),
            withheld_player_period_target_cells=sum(r["corrected"] is None for r in revised_players),
            team_games=len(games),
            affected_offensive_team_games=sum(bool(v) for v in touched_sides.values()),
            affected_team_period_target_profiles=team_period_rows,
            role_bound_play_ids=len(role_credits),
            confirmed_strict_player_game_roles=len(assigned),
            target_disagreements_bound_to_a_play=0,
            tactical_disposition="Unlocated target credit changes leave role/location/depth/quarter allocation open for the affected side. Original stat-115 chart and all frozen forecasts retain their input edition.",
            team_disposition="Original team play, snap and score totals are preserved. Corrected target team aggregates are withheld pending an exhaustive independent team target census.",
            player_period_coverage_exclusions=len(unrepresented),
        ),
        new_positions,
        revised_players,
    )


def factor_grade_sensitivity(previous, grades):
    """Regrade already-saved point estimates, without recomputing pregame features."""
    candidates = ("none", "half", "full", "pilot", "v0", "peer_rows", "equal_game")
    label = {tuple(r["key"]): r for r in grades}
    rows = read(previous / "result/role_peer_cases.json")
    result = []
    for cat in sorted({r["category"] for r in rows}):
        pop = [r for r in rows if r["category"] == cat]
        for a in candidates:
            paired = [
                (r, label[(r["week"], r["event"], r["player_id"], cat)]) for r in pop if r.get(a) is not None
            ]
            if any(o["actual"] != u["old_actual"] for o, u in paired):
                raise ValueError("Saved factor grading population differs")
            d = {}
            for oldnew, field in (("previous", "old_actual"), ("corrected", "new_actual")):
                scored = [(r[a], u[field]) for r, u in paired if u[field] is not None]
                d[oldnew + "_known"] = len(scored)
                d[oldnew + "_mae"] = (
                    round(sum(abs(x - y) for x, y in scored) / len(scored), 6) if scored else None
                )
            result.append(
                dict(
                    category=cat,
                    candidate=a,
                    available=len(paired),
                    saved_factors_changed=0,
                    independently_refitted_factors=0,
                    **d,
                )
            )
    return result

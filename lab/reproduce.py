"""Replay the December 2 checkpoint from locked public source bytes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path

from .reproduce_evaluation import alpha_point, evaluation_tables, ordinary_sides, provider_panels, statistical_tickets
from .reproduce_inputs import BOARD_REF, Inputs
from .reproduce_rates import EXPOSURES, POSITION_CATEGORIES, TEAMS, RateDiagnostic, numeric, observations, omit_one_game_range, verified_int_overlay


PRIMARY = "opportunity-rate-exploratory-v0"
SECONDARY = "OAR-DIAG-v1"
BOARD_ISSUE = "2026-12-02T12:24:12.954391+00:00"
SEASON, CURRENT = 2026, 13


def rank(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["factor"] is not None:
            groups[(row["week"], row["position"], row["category"], row["model"])].append(row)
        row["rank"] = None
    for (_, _, category, _), group in groups.items():
        ordering = sorted(group, key=lambda r: r["factor"], reverse=category == "pass_int")
        next_position = 1
        for _, tied in groupby(ordering, key=lambda r: r["factor"]):
            tied = list(tied)
            for row in tied:
                row["rank"] = next_position
            next_position += len(tied)


def estimate_values(state, estimate, category, mode):
    status = "experimental"
    if estimate.factor is None:
        if mode == "player" and estimate.prior_games < 2:
            status = "insufficient target history"
        elif estimate.peer_games < 3:
            status = "insufficient usable peer games"
        else:
            status = "insufficient peer coverage"
    return dict(model=state.model, status=status, factor=estimate.factor, peer_games=estimate.peer_games,
                peer_rows=estimate.peer_rows, eligible=estimate.eligible, denominator=EXPOSURES[category][0])


def compute(inputs):
    board = inputs.read(BOARD_REF, "week.json")
    if board["generated_at"] != BOARD_ISSUE:
        raise ValueError("wrong board issuance")
    manifest = inputs.read(BOARD_REF, Path(board["history_admission"]["feature_input"]["path"]).name)
    boards = {w: inputs.read(BOARD_REF, f"2026_w{w:02}.json") for w in range(1, CURRENT)}
    historical = {w: observations(b, SEASON, w) for w, b in boards.items()}
    vintage, int_zeros = verified_int_overlay(manifest, historical, SEASON)
    current = observations(board, SEASON, CURRENT)
    target_props = {(str(p["game_id"]), str(p["id"]), q["key"]): q
                    for p in board["players"] for q in p.get("props", [])
                    if p.get("pos") in POSITION_CATEGORIES and q.get("key") in POSITION_CATEGORIES[p["pos"]]
                    and numeric(q.get("mf")) and numeric(q.get("adj"))}
    if len(target_props) != sum(1 for p in board["players"] for q in p.get("props", [])
                               if p.get("pos") in POSITION_CATEGORIES and q.get("key") in POSITION_CATEGORIES[p["pos"]]
                               and numeric(q.get("mf")) and numeric(q.get("adj"))):
        raise ValueError("duplicate current numerical target")
    names = {(w, str(p["game_id"]), str(p["id"])): p["name"] for w, b in {**boards, CURRENT: board}.items()
             for p in b["players"] if p["pos"] in POSITION_CATEGORIES}
    v0, oar = RateDiagnostic(PRIMARY), RateDiagnostic(SECONDARY)
    cases, defense, comparisons, comps = [], [], [], []
    lookup = {}
    for week in range(1, CURRENT + 1):
        if week == CURRENT:
            v0 = RateDiagnostic(PRIMARY)
            for w, rows in vintage.items():
                v0.learn_week(w, rows)
        for state in (oar, v0):
            for team in TEAMS:
                for pos, cats in POSITION_CATEGORIES.items():
                    for cat in cats:
                        estimate = state.estimate(team, pos, cat)
                        defense.append(dict(week=week, team=team, position=pos, category=cat,
                                            raw_ratio=estimate.ratio, **estimate_values(state, estimate, cat, "team")))
        for row in current if week == CURRENT else historical[week]:
            for cat in POSITION_CATEGORIES[row.position]:
                key = (row.event, row.player, cat)
                prop = target_props.get(key) if week == CURRENT else None
                if week == CURRENT and prop is None:
                    continue
                identity = dict(week=week, player=names[week, row.event, row.player], player_id=row.player,
                                team=row.team, opponent=row.opponent, event=row.event, position=row.position, category=cat)
                result = {}
                for state in (oar, v0):
                    estimate = state.player(row, cat)
                    values = estimate_values(state, estimate, cat, "player")
                    prior = state.priors[row.player, row.position, cat]
                    rate = prior.rate(cat, state.primary)
                    if rate is None:
                        values["status"] = "insufficient target rate history"
                    point = None
                    if (prop and estimate.factor is not None and numeric(prop.get("forecast_base"))
                            and (state.primary or cat == "pass_yd")):
                        product = prop["forecast_base"] * estimate.factor
                        point = round(product, 2) if state.primary else js_point(product)
                    if estimate.factor is not None:
                        low, high = omit_one_game_range(state, row.opponent, row.position, cat, rate)
                        values.update(sensitivity_low=low, sensitivity_high=high)
                    result[state.model] = estimate.factor
                    cases.append(dict(**identity, **values, prior_games=estimate.prior_games, research_point=point))
                    if state is oar and week == CURRENT and estimate.factor is not None:
                        for peer in oar.comparable_rows(row.opponent, row.position, cat, rate):
                            comps.append(dict(**identity, peer=names[peer.week, peer.event, peer.player],
                                              peer_id=peer.player, prior_week=peer.week, prior_event=peer.event,
                                              denominator=EXPOSURES[cat][0], observed_workload=peer.workload,
                                              expected=round(peer.prior_rate * peer.workload, 6),
                                              observed=peer.observed, prior_rate=round(peer.prior_rate, 6),
                                              target_prior_rate=round(rate, 6), model=oar.model,
                                              status="descriptive peer evidence"))
                lookup[(week, *key)] = result[SECONDARY], result[PRIMARY]
                if prop:
                    pts = [alpha_point(cat, prop["forecast_base"], prop["mf"], a) for a in (0, .5, 1)]
                    if pts[-1] != prop["adj"]:
                        raise ValueError("current Alpha 1 board mismatch")
                    comparisons.append(dict(**identity, factor=prop["mf"], none=pts[0], half=pts[1], full=pts[2],
                                            base_type=prop.get("forecast_base_source"), model=board["execution_model"]["model"],
                                            status="published full · research half and none"))
        if week < CURRENT:
            for state in (v0, oar):
                state.learn_week(week, historical[week])
    rank(cases)
    rank(defense)
    counts = Counter(r["model"] for r in cases if r["week"] == CURRENT and r["factor"] is not None)
    current_pair = defaultdict(dict)
    for case in cases:
        if case["week"] == CURRENT:
            current_pair[case["event"], case["player_id"], case["category"]][case["model"]] = case
    rejection = defaultdict(Counter)
    overlaps = Counter()
    for pair in current_pair.values():
        oar, v0 = pair[SECONDARY], pair[PRIMARY]
        if oar["factor"] is not None and v0["factor"] is not None:
            overlaps["both"] += 1
            overlaps["different_values_when_both"] += oar["factor"] != v0["factor"]
        elif oar["factor"] is not None:
            rejection["v0_rejection_when_only_oar_supported"][v0["status"]] += 1
        elif v0["factor"] is not None:
            rejection["oar_rejection_when_only_v0_supported"][oar["status"]] += 1
        else:
            overlaps["neither"] += 1
    public = dict(rate_factors=cases, adjusted_defense=defense, adjustment_comparison=comparisons, oar_comparables=comps)
    facts = dict(season=SEASON, checkpoint_week=CURRENT, source_issue_utc=BOARD_ISSUE, manifest_cutoff=manifest["cutoff"],
                 admitted_current_v0_int_zeros=int_zeros, current_targets=len(target_props), current_supported=dict(counts),
                 retained_games=len({r.event for rows in historical.values() for r in rows}),
                 retained_player_games=sum(map(len, historical.values())),
                 history_targets_per_model=sum(r["week"] < CURRENT and r["model"] == SECONDARY for r in cases),
                 defense_rows_per_model=sum(r["model"] == SECONDARY for r in defense),
                 w13_oar_peer_uses=len(comps), w13_overlap=dict(overlaps), w13_disagreement_reasons=dict(rejection))
    return public, lookup, facts


def js_point(value):
    import math
    return math.floor(value * 100 + .5) / 100


def run(cache, artifact=None, site=None, workbook_db=None, handoff_script=None, private_out=None):
    inputs = Inputs(cache)
    tables, lookup, report = compute(inputs)
    panel, coverage = provider_panels(inputs, lookup)
    tables["accuracy"], pilot = evaluation_tables(panel)
    tables["ordinary_sides"] = ordinary_sides(inputs, panel, inputs.read(BOARD_REF, "week.json")["categories"])
    tables["top_picks"] = statistical_tickets(inputs, artifact)
    report.update(provider=coverage, passing_yard_pilot=pilot, ticket_derivation=("frozen artifact and individual grades"
                                                                                if artifact else "pinned B review aggregates"))
    if handoff_script or workbook_db:
        from .reproduce_parity import handoff_parity, workbook_parity
        if workbook_db:
            report["workbook_reopen"] = workbook_parity(workbook_db, tables, panel, inputs)
        if handoff_script:
            report["original_v0_reopen"] = handoff_parity(inputs, handoff_script, tables)
    report["w9_w12_v0"] = [r for r in tables["accuracy"] if r["cohort"].startswith("v0") and r["week"] is None]
    report["strict_v2_top_lists"] = tables["top_picks"]
    if private_out:
        private_out.mkdir(exist_ok=True, parents=True)
        (private_out / "replay-receipt.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        (private_out / "matched-panel.json").write_text(json.dumps(panel, separators=(",", ":"), allow_nan=False))
    if site:
        from .reproduce_site import publish
        publish(tables, site, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--artifact", type=Path, help="B-reviewed original Website workflow ZIP")
    parser.add_argument("--site", type=Path, help="approved derived study export directory")
    parser.add_argument("--workbook-db", type=Path, help="private SQLite output of lab.migrate")
    parser.add_argument("--handoff-script", type=Path, help="original SHA-256-bound rate_candidate_v0.py")
    parser.add_argument("--private-out", type=Path)
    args = parser.parse_args()
    if args.private_out:
        from .reproduce_inputs import ROOT
        if args.private_out.resolve().is_relative_to(ROOT):
            parser.error("private replay receipts and case records must be outside the public checkout")
    result = run(**vars(args))
    print(json.dumps({k: v for k, v in result.items() if k not in ("w9_w12_v0", "strict_v2_top_lists")}, indent=2))

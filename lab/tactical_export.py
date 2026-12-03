"""Publish only allowlisted derived measures from the independently reproducible audit edition."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from . import tactical_inputs as src
from .release import validate_pack

REGISTRY = "https://github.com/NickNicky19/NFL-matchup-context-lab/blob/0d43795/docs/registrations/tactical-matchups-v1.json"
SOURCE = "https://github.com/nflverse/nflverse-data"
PROB = "https://github.com/NickNicky19/NFL-matchup-context-lab/blob/3e9716a/docs/registrations/tactical-saved-law-v1.json"
ASOF = max(v["observed_at"] for v in src.REVISIONS.values())
RANKS = "team position category native_mean_rank group_mean_rank efficiency_rank opponent_rate_residual_rank native_known appearances native_coverage status native_mean native_rate_rank native_rate native_games native_paired native_opps overlay_known overlay_mean_rank overlay_rate_rank overlay_mean overlay_rate overlay_coverage group_mean complete_games scheduled_games group_coverage group_status omit_game_low omit_game_high native_omit_low native_omit_high app_mean_rank app_mean app_known app_eligible off_mean_rank off_mean off_known off_eligible high_mean_rank high_mean high_known high_eligible efficiency denominator paired opportunities opponent_game_residual_rank opponent_game_residual opponent_game_support opponent_rate_residual opponent_rate_support season week model source_revision source_cutoff corrected_source_as_of"
RUSH = "team side context_type group player gsis_id player_id efficiency_rank attempts share yards per_carry epa success stuff explosive first_down touchdowns red_zone goal_line games epa_known season week"
PASS = "team side context_type group player gsis_id player_id efficiency_rank targets share receptions yards per_target per_reception catch_rate completion_rate air_yards air_known yac yac_known touchdowns epa success explosive red_zone goal_line qb_hits credit_only_yards games epa_known season week"
TEAM = "team side games epa_rank epa pass_epa_rank pass_epa rush_epa_rank rush_epa success success_rank pass_opponent_adjusted_epa_rank pass_opponent_adjusted_epa pass_adjustment_games run_opponent_adjusted_epa_rank run_opponent_adjusted_epa run_adjustment_games plays plays_per_game official_attempts official_carries attempts carries drives drives_per_game possession_seconds_per_game known_drive_clocks neutral_pass neutral_run neutral_plays neutral_proe_pp proe_pp proe_known first_down_epa red_zone_drives red_zone_td_rate explosive scrimmage_tds qb_hits sacks turnovers mean_game_clock_seconds_between_plays pace_intervals epa_known season week"
SCORES = "category model source_eligible case_forecasts known games players weeks mae raw_mae delta_raw rmse bias event_low event_high week_low week_high delta_global matched_forecast_population missing_forecast source_outcomes missing_outcome dnp over_win over_loss over_unknown over_dnp over_push under_win under_loss under_unknown under_dnp under_push no_line side_abstained status season"
H1 = "category model eligible available outcome_known scored brier log_loss infinite_log_loss delta_raw game_low game_high week_low week_high coverage abstained unknown dnp push decisive_ties probability_bias correct decided games weeks players season status"
VIEWS = {
    "defense_rank_comparison": (
        "Defensive ranks by denominator",
        "Within one position and category, rank 1 is the least allowed. For interceptions it is the most pressure. Compare known player-games, complete position-group games, actual opportunities and earlier-offense residuals. A group game is withheld when a statistical credit cannot be allocated. The 80% coverage and three-game flags mark thin samples.",
        "Native and repaired means retain the native appearance cohort. The independent group mean uses complete group totals per NFL game. Appearance includes any verified participation, offensive requires positive offensive snaps, and heavy workload requires at least half the offensive snaps. Opportunity efficiency pools offensive player-games with matched positive exposure. Opponent-adjusted efficiency subtracts the offense’s pooled rate in at least three strictly earlier games. Omit-one bounds describe sensitivity to one observed game. They cannot recover missing values.",
        RANKS,
        REGISTRY,
    ),
    "team_play_efficiency": (
        "Offense and defense per scrimmage play",
        "Compare the selected side across 32 teams. Rank 1 is higher offensive EPA or lower defensive EPA allowed. Pass includes dropbacks and scrambles. Neutral means Q1–3 and a score margin of seven or fewer.",
        "Non-kneel, non-spike scrimmage plays. EPA is averaged over known values. PROE is in percentage points. Drive time uses represented offensive drives with a known clock. Opponent-adjusted EPA subtracts the opponent’s prior per-play rate after three eligible games. Official attempts and carries also include administrative statistical credits such as spikes and kneels.",
        TEAM,
        SOURCE,
    ),
    "run_directions": (
        "Rushing by direction and gap",
        "Recorded direction and gap describe where the rush went. Compare teams within one side and group. Rank 1 means the fewest yards per carry for defense or the most for offense.",
        "Non-kneel, ordinary carries with individual official credit. Shares use that team’s tactical carries. Stuff means zero or negative yards, explosive means at least 10, and success means positive EPA. Red zone begins at the 20 and goal line at the five. Location, gap and rusher role are separate views of the same carries.",
        RUSH,
        SOURCE,
    ),
    "individual_rushing": (
        "Individual rushing tendencies",
        "Explore recorded locations, gaps and roles for identified rushers. Unknown directions remain in the denominator.",
        "Player-team tactical carries with official credit. Yards and touchdowns follow the credited athlete. Rusher role distinguishes scrambles from other QB carries. A recorded direction does not establish a blocking assignment.",
        RUSH,
        SOURCE,
    ),
    "pass_directions": (
        "Passing by position, location and depth",
        "Inspect target shares and yards allowed to RBs, WRs, TEs and other roles. Depth is behind the line, 0–9, 10–19 or 20+ air yards. Rank within a single group and side.",
        "Target, reception and yardage use official individual credits. A lateraled yard can belong to a different player from the target. Credit-only yards are shown separately. Catch rate uses credited receptions per target. Pass location describes the throw. Presnap alignment and route counts are unknown.",
        PASS,
        SOURCE,
    ),
    "individual_passing": (
        "Quarterback and receiver tendencies",
        "Compare a passer’s or receiver’s targets, depth and location. Player identity uses GSIS and the game’s team.",
        "QB records follow pass-attempt credits and receiver records follow individual credited statistics. Air yards and YAC have separate known counts. Sacks and untargeted throws have no receiver target denominator.",
        PASS,
        SOURCE,
    ),
    "team_scheme": (
        "Current charted scheme and personnel evidence",
        "FTN charting provides observed box counts, blitzers, rushers, motion, play action, screens and RPO. A missing or impossible count is excluded from its own denominator.",
        "FTN Data via nflverse, CC BY-SA 4.0. Counts show known observations among charted tactical snaps. Rushers and blitzers are measured on dropbacks. Positive means a true flag or a count above zero. Positive EPA is the mean EPA on those plays. Detailed 2026 coverage and receiver alignment remain unavailable.",
        "team side context_type eligible known games mean positive rate positive_epa season week status",
        SOURCE,
    ),
    "past_coverage": (
        "Historical recorded coverage and personnel",
        "2025 recorded man/zone, coverage, formation, personnel, pressure and rushers. Select one charted feature to compare teams.",
        "Rates divide by known observations for the same team and feature. Unknown groups retain their counts. These measurements have a different season and publication horizon from current-season charting.",
        "team side context_type group observations eligible known rate games season status",
        SOURCE,
    ),
    "current_peer_reference": (
        "Opportunity-conditioned defensive factors",
        "This edition independently computes both inherited research specifications at the current source origin. Rank 1 means lower adjusted production, except higher expected interceptions indicate more pressure.",
        "Observed prior production divided by the production expected at the matched observed workload, then shrunk by distinct games and clipped. v0 additionally requires 80% known coverage. OAR-DIAG-v1 has category-specific minimum prior workload. Neither estimator uses target-game workload as a pregame input.",
        "team position category model rank factor peer_games peer_rows eligible season week",
        src.SOURCE,
    ),
    "player_factor_audit": (
        "Player-specific factor verification",
        "The published Classic multiplier compares same-position peers. A 1.10 factor increases the numerical base by 10%. For interceptions a higher multiplier means greater interception pressure.",
        "Peer rows are player-games and can share an NFL game. Compare the original point with the distinct-game shrinkage sensitivity and any unissued tactical point. A missing neutral reason with factor 1 can describe a supported estimate.",
        "player team opponent position category factor point base peer_rows peer_games game_shrink_factor game_shrink_point tactical_factor research_point prior_player_games prior_player_opportunities prior_defense_games fallback_opps neutral_reason alternative_status event player_id trace_sha season week model status",
        src.SOURCE,
    ),
    "tactical_points": (
        "Incremental value for numerical forecasts",
        "W6–12 exposed player forecasts. Compare raw provider (none), half and full Classic, global defense and tactical direction. Lower MAE and RMSE are better. Negative paired differences favor the challenger.",
        "Literal provider comparisons use identical supported rows for raw, global, half, full and tactical. The venue and v0 sensitivities can use narrower subsets and carry their own matched raw MAE. Primary differences use 1,000 game or week block draws with 98.33% intervals across three categories.",
        SCORES,
        REGISTRY,
    ),
    "tactical_laws": (
        "Tactical probability scores",
        "W9–12 H1 half-points. Lower binary Over Brier and natural-log loss are better. Each yardage row covers only the cases eligible for recentering. All includes fallback cases.",
        "Use C’s published W6–7 residual bank and original half-point law. The tactical arm has no fitted calibration. C’s calibrated comparators retain their W8 calibration/fallback. Zero-probability contradictions carry an infinite-loss flag. Settlement, quote-time and bookmaker action remain unqualified.",
        H1,
        PROB,
    ),
    "tactical_capacity": (
        "Tactical Top Picks and ticket results",
        "Historical exact H1 membership, one player per weekly list. Compare Website scaled gap with tactical ordering on either the fixed Website side or the C zero-strength eligibility mask.",
        "Capacities 1, 3, 6 and 12 per side. Tickets retain ordered members. Each known loss resolves statistical failure. The pooled view sums four weeks. DNP is a participation state. Whole-ticket probabilities and venue settlements are unqualified.",
        "model side capacity weeks selected wins losses unknown dnp push unfilled games tickets_won tickets_lost tickets_unresolved decided season week status",
        PROB,
    ),
    "tactical_reliability": (
        "Tactical law calibration by probability bin",
        "Each eligible offer contributes a potential Over and Under to separate side panels. Compare mean marginal with observed hit frequency, known cases and game coverage.",
        "Bins are fixed from below 50% through 90–100%. Intervals use 1,000 game-block draws at 98.33% on decided statistical outcomes. Coverage uses the full H1 population. These development-exposed observed rates have no prospective admission.",
        "side group available known prediction hit gap lower upper games weeks coverage season status",
        PROB,
    ),
}
LABELS = {
    "native_mean_rank": "Production allowed rank (per known player-game)",
    "group_mean_rank": "Position-group rank (per complete NFL game)",
    "efficiency_rank": "Efficiency rank (per opportunity)",
    "opponent_rate_residual_rank": "Opponent-adjusted efficiency rank",
    "native_rate_rank": "Native efficiency rank (per opportunity)",
    "app_mean_rank": "Rank per verified appearance",
    "off_mean_rank": "Rank per offensive appearance",
    "high_mean_rank": "Rank per ≥50% offensive snap player",
    "group_mean": "Mean position-group total / complete game",
    "appearances": "Native recorded appearances",
    "native_known": "Native known outcomes",
    "app_known": "Known verified appearances",
    "source_revision": "Website source revision",
    "scheduled_games": "Completed team games",
    "native_coverage": "Native known fraction",
    "group_coverage": "Complete game fraction",
    "denominator": "Opportunity unit",
    "group": "Tendency group",
    "share": "Opportunity share",
    "explosive": "Explosive fraction",
    "success": "Positive EPA fraction",
    "stuff": "Nonpositive yardage fraction",
    "gap": "Observed minus predicted",
    "game_shrink_point": "Unissued distinct-game point",
    "research_point": "Unissued tactical point",
    "epa": "EPA per eligible play",
    "official_attempts": "Official pass attempts",
    "official_carries": "Official carries",
    "possession_seconds_per_game": "Possession seconds / game",
    "proe_pp": "Pass rate over expectation (pp)",
    "brier": "Binary Over Brier",
    "event_low": "Game interval, low",
    "event_high": "Game interval, high",
    "mean_game_clock_seconds_between_plays": "Mean game-clock seconds between plays",
}


def publish(inputs, destination):
    data = json.loads((inputs / "tables.json").read_bytes())
    law = json.loads((inputs / "h1_tables.json").read_bytes())
    groups = dict(
        defense_rank_comparison=data["ranks"],
        team_play_efficiency=data["teams"],
        team_scheme=data["scheme"],
        past_coverage=data["prior_scheme"],
        player_factor_audit=data["matchups"],
        current_peer_reference=json.loads((inputs / "peer_current_defense.json").read_bytes()),
        tactical_points=data["scores"],
        tactical_laws=law["scores"],
        tactical_capacity=law["selections"],
        tactical_reliability=law["confidence"],
    )
    for srcname, tm, ind in [
        ("rush", "run_directions", "individual_rushing"),
        ("passing", "pass_directions", "individual_passing"),
    ]:
        groups[tm] = [r for r in data[srcname] if r["side"] in ("offense", "defense")]
        groups[ind] = [r for r in data[srcname] if r["side"] not in ("offense", "defense")]
    bindings = defaultdict(set)
    for r in json.loads((inputs / "native_cases.json").read_bytes()):
        if r.get("gsis"):
            bindings[r["gsis"]].add(r["player_id"])
    for name in ("individual_rushing", "individual_passing"):
        for r in groups[name]:
            ids = bindings[r["gsis_id"]]
            r["player_id"] = next(iter(ids)) if len(ids) == 1 else None
    datasets = []
    for id, (title, desc, definition, whitelist, url) in VIEWS.items():
        keys = whitelist.split()
        members = groups[id]
        if not members:
            raise ValueError("Empty audit dataset " + id)
        parts = []
        periods = defaultdict(list)
        for r in members:
            season = r.get("season", 2026)
            week = r.get(
                "week",
                None
                if id in ("tactical_laws", "tactical_points", "tactical_reliability", "past_coverage")
                else 13,
            )
            row = {k: r[k] for k in keys if k in r}
            row["season"] = season
            if id == "defense_rank_comparison":
                row.update(source_cutoff=src.ASOF, corrected_source_as_of=ASOF)
            if "week" in keys:
                row["week"] = week
            periods[season, week].append(row)
        for (season, week), rows in sorted(periods.items(), key=lambda pair: (pair[0][0], pair[0][1] or 0)):
            for start in range(0, len(rows), 384):
                part = f"{id}/{season}-w{week or 0:02}-{start // 384 + 1:02}.json"
                chunk = rows[start : start + 384]
                src.put(destination / part, chunk)
                parts.append(
                    dict(
                        season=season,
                        week=week,
                        path=part,
                        rows=len(chunk),
                        sha256=src.digest((destination / part).read_bytes()),
                    )
                )
        columns = [
            dict(key=k, label=LABELS.get(k, k.replace("_", " ").capitalize()))
            for k in keys
            if any(k in r for r in members)
            or k in ("season", "week", "source_cutoff", "corrected_source_as_of")
        ]
        datasets.append(
            dict(
                id=id,
                title=title,
                description=desc,
                denominator=definition,
                columns=columns,
                partitions=parts,
                rows=len(members),
                status="Exposed research" if id.startswith("tactical_") else "Retained historical evidence",
                source_url=url,
                as_of=ASOF,
            )
        )
    manifest = dict(
        schema_version=1,
        as_of=ASOF,
        edition="2026-W13-audit3",
        season=2026,
        week=13,
        revision=src.BOARD,
        registration="tactical-matchups-v1 / tactical-saved-law-v1",
        datasets=datasets,
    )
    src.put(destination / "index.json", manifest)
    return validate_pack(destination / "index.json")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--inputs", type=Path, required=True)
    cli.add_argument("--destination", type=Path, required=True)
    args = cli.parse_args()
    print([(d["id"], d["rows"]) for d in publish(args.inputs, args.destination)["datasets"]])

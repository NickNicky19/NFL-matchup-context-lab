"""Objective-specific public player, opponent and recency comparisons on exact-line cohorts."""

from collections import defaultdict
from itertools import chain

from .s77_site import HISTORICAL, INSUFFICIENT, add, interval, selected

SCORES = "windows-results.json"
PANELS = "windows-panels.ndjson.gz"
PAIRS = "windows-matched.ndjson.gz"
PROPER = {
    "mae": "MAE",
    "rmse": "RMSE",
    "brier_multiclass_sum": "Multiclass Brier (sum)",
    "natural_log_loss": "Multiclass log loss",
    "brier_binary_halfpoint": "Binary Brier (half-point lines)",
    "brier_binary_decisive": "Binary Brier (conditional decisive outcome)",
}


def attributes(arm):
    d = {"model": arm["arm_id"], "family": arm["family"], "method": arm["family"]}
    if "player_window" not in arm:
        return d
    punit, plen = arm["player_window"]
    dunit, dlen = arm["defense_window"]
    if punit == dunit == "c" and plen == dlen:
        d["calendar_window"] = plen or "all"
    if punit == "a":
        d["player_window"] = plen or "all"
    if dunit == "g":
        d["defense_window"] = dlen or "all"
    d["recency"] = (
        f"{arm['half_life']}-observation half-life" if arm["half_life"] else "Uniform"
    )
    return d


def frame(r):
    return {
        "season": 2026,
        "origin": r["edition"],
        "window": r.get("evaluation"),
        "cohort": f"Minimum {r['cohort_minimum_prior_known']} known earlier appearances"
        if "cohort_minimum_prior_known" in r
        else None,
    }


def include(load, rows):
    data = load(SCORES)
    registry = {r["arm_id"]: attributes(r) for r in data["registry"]}
    for r in load(PANELS):
        dim, v = r["dimension"], r["value"]
        base = {
            **frame(r),
            **registry[r["arm_id"]],
            "group": dim,
            "comparison": r["mask"],
            "eligible": r["eligible"],
            "available": r["available"],
            "category": "all",
            "games": r["distinct_games"],
            "players": r["distinct_players"],
            "weeks_represented": r["weeks"],
            "matched": r["matched"],
            "dnp": r["statistical_dnp"],
            "unknown": r["unresolved"],
            "abstentions": r["abstentions"],
            "venue_settlements": r["venue_settlements"],
            "cohort": f"Minimum {4 + int(r['evaluation'].startswith('W6'))} known earlier appearances"
            if r["mask"].startswith("history")
            else "All external offers",
        }
        if dim == "week":
            base["week"] = int(v)
        elif dim == "category and target week":
            base["category"], week = v.split("/", 1)
            base["week"] = int(week)
        elif dim == "category and issued direction":
            base["category"], base["side"] = v.split("/", 1)
        elif dim == "category and position":
            base["category"], base["position"] = v.split("/", 1)
        elif dim == "category":
            base["category"] = v
        elif dim == "role":
            base["position"] = v
        elif dim == "issued direction":
            base["side"] = v
        add(
            rows,
            "window_points",
            {
                **base,
                **selected(r, "mae", "rmse"),
                "bias": r["signed_bias"],
                "scored": r["graded_points"],
                "coverage": r["point_forecasts"] / r["eligible"]
                if r["eligible"]
                else None,
                "status": HISTORICAL
                if r["mae"] is not None
                else "Multiple category units"
                if r["graded_points"]
                else INSUFFICIENT,
            },
            source_name=PANELS,
        )
        add(
            rows,
            "window_scores",
            {
                **base,
                **selected(
                    r,
                    "brier_multiclass_sum",
                    "brier_binary_decisive",
                    "brier_binary_halfpoint",
                    "binary_decisive_n",
                    "binary_halfpoint_n",
                    "natural_log_loss",
                    "loss_state",
                    "zero_probability_observations",
                    "wins",
                    "losses",
                    "decisions",
                    "directional_abstentions",
                    "over_decisions",
                    "under_decisions",
                ),
                "push": r["statistical_pushes"],
                "scored": r["graded_probability"],
                "coverage": r["probability_forecasts"] / r["eligible"]
                if r["eligible"]
                else None,
                "status": HISTORICAL
                if r["graded_probability"] or r["decisions"]
                else INSUFFICIENT,
            },
            source_name=PANELS,
        )

    def pair(r, primary):
        d = {
            **frame(r),
            **registry[r["candidate"]],
            **selected(
                r,
                "category",
                "eligible",
                "matched",
                "difference",
                "weeks",
                "common_pregrade",
            ),
            "reference": r["baseline"],
            "games": r["distinct_games"],
            "players": r["distinct_players"],
            "metric": {
                "absolute_error": "MAE",
                "multiclass_sum_brier": "Multiclass Brier (sum)",
            }.get(r["metric"], r["metric"]),
            "value": r["candidate_score"],
            "reference_value": r["baseline_score"],
            "status": HISTORICAL if r["matched"] else INSUFFICIENT,
            "comparison": "Identical scored candidate and reference cases",
            "coverage": r["matched"] / r["eligible"] if r["eligible"] else None,
        }
        interval(d, r["ci95"] or r.get("exploratory_game_cluster_normal_95"))
        if not r["ci95"] and r.get("exploratory_game_cluster_normal_95"):
            d["interval_scope"] = "Exploratory game-cluster normal 95%"
        interval(d, r["familywise_48"], "family_ci_low", "family_ci_high")
        interval(d, r["leave_one_week_out"], "omit_week_low", "omit_week_high")
        d["conclusion"] = (
            "No identical scored cases"
            if not r["matched"]
            else "Paired historical effect"
        )
        if primary:
            d["admitted"] = False
        return d

    for r in load(PAIRS):
        add(rows, "window_paired", pair(r, False), source_name=PAIRS)
    for r in data["paired"]:
        add(rows, "window_leaders", pair(r, True), source_name=SCORES)
    for mask in data["fixed_masks"]:
        by_compare = defaultdict(list)
        for r in mask.get("method_scores", []):
            for key, title in PROPER.items():
                n = (
                    r["graded_points"]
                    if key in {"mae", "rmse"}
                    else r["binary_decisive_n"]
                    if key == "brier_binary_decisive"
                    else r["binary_halfpoint_n"]
                    if key == "brier_binary_halfpoint"
                    else r["graded_probability"]
                )
                if r[key] is None and key != "natural_log_loss":
                    continue
                info = {
                    **frame(mask),
                    **registry[r["arm_id"]],
                    "category": r["category"],
                    "metric": title,
                    "value": r[key],
                    "eligible": r["eligible"],
                    "matched": n,
                    "same_graded_mask": (
                        r["graded_points"] == r["matched"]
                        if key in {"mae", "rmse"}
                        else r["graded_probability"] == r["matched"]
                        and key != "brier_binary_decisive"
                    ),
                    "games": r["distinct_games"],
                    "comparison": mask["mask"],
                    "status": HISTORICAL if n else INSUFFICIENT,
                    "admitted": False,
                }
                if key == "natural_log_loss":
                    info["loss_state"] = r["loss_state"]
                by_compare[(r["category"], key)].append(info)
        for (_, key), group in by_compare.items():
            # The producer intersected pregrade methods before applying one identical label mask.
            complete = (
                len(group) >= 2
                and all(
                    r["matched"] and r["value"] is not None and r["same_graded_mask"]
                    for r in group
                )
                and len({r["matched"] for r in group}) == 1
            )
            values = sorted({r["value"] for r in group}) if complete else []
            for r in group:
                if complete:
                    r["within_mask_rank"] = 1 + sum(
                        other["value"] < r["value"] for other in group
                    )
                r["conclusion"] = (
                    (
                        "Lowest observed score on the identical mask"
                        if r["value"] == values[0]
                        else "Within-mask historical comparison"
                    )
                    if complete
                    else "Insufficient comparable coverage for ordering"
                )
                add(rows, "window_leaders", r, source_name=SCORES)
    for r in data["support"]:
        n = r["subjects"]
        add(
            rows,
            "window_support",
            {
                "season": 2026,
                "origin": r["edition"],
                **registry[r["arm_id"]],
                "group": r["component"],
                "eligible": n,
                "available": r["nonzero_ess"],
                "coverage": r["nonzero_ess"] / n if n else None,
                "effective_sample_size": r["mean_kish_ess_over_supported"],
                **selected(
                    r,
                    "mean_contributing_games",
                    "mean_schedule_blocks",
                    "missing_workload_donor_occurrences_repeated",
                    "pooled_eligible_donor_rows_repeated",
                    "pooled_known_donor_rows_repeated",
                ),
                "status": HISTORICAL if r["nonzero_ess"] else INSUFFICIENT,
            },
            source_name=SCORES,
        )
    for info in data["cohorts"]:
        for r in info["expanding_origins"]:
            count = r["eligible"]
            add(
                rows,
                "window_support",
                {
                    **frame(info),
                    "model": "Expanding forecast origins",
                    "method": "Earlier calendar weeks",
                    "calendar_window": r["minimum_earlier_calendar_weeks"],
                    "eligible": count,
                    "games": r["distinct_games"],
                    "known": r["statistical_outcomes_known"],
                    "dnp": r["statistical_DNP"],
                    "unknown": r["unresolved"],
                    "status": HISTORICAL if count else INSUFFICIENT,
                },
                source_name=SCORES,
            )
    sup = data["support_aware"]
    for r in sup["panels"]:
        for name, mae in r["mae"].items():
            add(
                rows,
                "window_points",
                {
                    "season": 2026,
                    "window": r["evaluation"],
                    "category": r["category"],
                    "origin": "Bound original external offers",
                    "model": "Support-aware partial replay"
                    if name == "point"
                    else "Bound original " + name,
                    "comparison": "Identical identified support-aware cases",
                    "eligible": r["original_bound_lines"],
                    "available": r["identified"],
                    "games": r["distinct_games"],
                    "scored": r["known_positive_and_issued"],
                    "mae": mae,
                    "abstentions": r["point_abstentions"],
                    "status": HISTORICAL if mae is not None else INSUFFICIENT,
                },
                source_name=SCORES,
            )
    reliability = "windows-reliability.ndjson.gz"
    for name, r in chain(
        ((SCORES, r) for r in data["confidence_bins"]),
        ((reliability, r) for r in load(reliability)),
    ):
        d = {
            **frame(r),
            **registry[r["arm_id"]],
            "side": "chosen",
            "minimum_probability": r["low"],
            "upper_probability": r["high"],
            "selected": r["selected"],
            "scored": r["known"],
            "wins": r["wins"],
            "other_known": r["known"] - r["wins"],
            "coverage": r["selection_coverage"],
            "eligible": r["eligible"],
            "games": r["games"],
            "observed_hit": r["observed_hit"],
            "mean_probability": r["forecast_mean"],
            "status": HISTORICAL if r["known"] else INSUFFICIENT,
        }
        d["category"] = r.get("category", "all")
        interval(d, r["game_cluster_normal_95"])
        add(rows, "window_confidence", d, source_name=name)
    for category, reason in data["unsupported"].items():
        add(
            rows,
            "window_qualification",
            {
                "season": 2026,
                "category": category,
                "status": INSUFFICIENT,
                "objective": "Compatibility with the historical offer origin",
                "scored": 0,
                "conclusion": reason,
            },
            source_name=SCORES,
        )

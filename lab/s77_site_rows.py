"""Read public aggregates and map their exact cohort definitions to the research browser."""

from datetime import datetime
from hashlib import sha256
import re

from .s77_site import HISTORICAL, INSUFFICIENT, add, interval, selected, source

EXPANDED = "Fixed statistical targets from credited football plays"


def window_attributes(model, *, team=False):
    out = {"model": model}
    own = "team_window" if team else "player_window"
    if m := re.fullmatch(r"cal(\d+)", model):
        return {
            **out,
            "calendar_window": int(m[1]),
            "window_unit": "Calendar weeks",
            "method": "Own and opponent mixture",
            "recency": "Uniform",
        }
    if m := re.fullmatch(r"own(all|\d+)_def(all|\d+)", model):
        return {
            **out,
            own: m[1] if m[1] == "all" else int(m[1]),
            "defense_window": m[2] if m[2] == "all" else int(m[2]),
            "method": "Own and opponent mixture",
            "recency": "Uniform",
        }
    if m := re.fullmatch(r"decay(\d+)", model):
        return {
            **out,
            own: "all",
            "defense_window": "all",
            "recency": f"{m[1]}-observation half-life",
            "method": "Own and opponent mixture",
        }
    attributes = {
        "own_all": {own: "all", "method": "Own history"},
        "defense_all": {"defense_window": "all", "method": "Opponent history"},
        "all_mix": {
            own: "all",
            "defense_window": "all",
            "calendar_window": "all",
            "method": "Own and opponent mixture",
        },
        "league": {"method": "League history"},
        "prior_season_shrink3": {"method": "Prior-season shrinkage"},
    }
    return {
        **out,
        **attributes.get(model, {"method": "Saved source comparator"}),
        **({"recency": "Uniform"} if model in attributes else {}),
    }


def expanded(scores, rows, primary=False, pair=True):
    for r in scores:
        source_name = (
            "expanded-primary.json"
            if primary
            else "expanded-pairs.ndjson.gz"
            if pair
            else "expanded-scores.ndjson.gz"
        )
        base = {
            **selected(
                r,
                "season",
                "period",
                "eligible",
                "games",
                "players",
                "matched",
                "metric",
                "comparison",
                "reference",
                "reference_value",
                "difference",
                "level",
            ),
            **window_attributes(r["model"], team=r["role"].lower() == "team"),
            "category": r["target"],
            "position": r["role"],
            "origin": EXPANDED,
            "window": f"W5–{18 if r['season'] == 2025 else 12}",
            "status": HISTORICAL,
        }
        if pair:
            if r.get("week"):
                base["week"] = r["week"]
            if (
                r["comparison"]
                in {
                    "weekly available-window common intersection",
                    "joint calendar 3-12 intersection",
                }
                and r["matched"]
            ):
                # The producing study intersected every listed calendar arm and the reference before scoring.
                base["matched_panel"] = " / ".join(
                    map(
                        str,
                        (
                            r["season"],
                            r.get("week", "pooled"),
                            r["target"],
                            r["role"],
                            r["period"],
                            r["metric"],
                            r["comparison"],
                        ),
                    )
                )
            base.update(
                value=r["model_value"],
                weeks_represented=len(r["weeks"]),
                scored_by_candidate=r["model_scored"],
                scored_by_reference=r["reference_scored"],
                coverage=r["matched"] / r["eligible"] if r["eligible"] else None,
            )
            for objective, stats in r.get("additional_matched_scores", {}).items():
                if objective not in {
                    "rmse",
                    "bias",
                    "binary_brier",
                    "log_loss",
                    "log_loss_state",
                    "natural_log_loss",
                    "signed_bias",
                } or not isinstance(stats, dict):
                    continue
                for kind in ("model", "reference", "difference"):
                    if isinstance(stats.get(kind), (int, float)):
                        base[f"{objective}_{kind}"] = stats[kind]
                interval(
                    base,
                    stats.get("game_interval"),
                    f"{objective}_game_low",
                    f"{objective}_game_high",
                )
                interval(
                    base,
                    stats.get("week_interval"),
                    f"{objective}_week_low",
                    f"{objective}_week_high",
                )
            interval(base, r.get("game_interval"))
            interval(base, r.get("week_interval"), "week_ci_low", "week_ci_high")
            if not r["matched"]:
                base.update(status=INSUFFICIENT, conclusion="No identical scored cases")
            elif primary:
                bounds = [r.get("game_interval"), r.get("week_interval")]
                if all(b is not None and b[0] > 0 for b in bounds):
                    reading = (
                        "Higher loss with the shorter window in both adjusted intervals"
                    )
                elif all(b is not None and b[1] < 0 for b in bounds):
                    reading = (
                        "Lower loss with the shorter window in both adjusted intervals"
                    )
                else:
                    reading = "Adjusted intervals allow no difference"
                base.update(conclusion=reading, admitted=False)
            if primary:
                add(rows, "window_leaders", base, source_name=source_name)
            else:
                add(rows, "window_expanded", base, source_name=source_name)
        else:
            base.update(
                week=r["week"] or None,
                available=r["numerical_available"],
                scored=r["scored_points"],
                games=r["distinct_games"],
                players=r["distinct_players"],
                **selected(
                    r,
                    "mae",
                    "rmse",
                    "bias",
                    "binary_brier",
                    "log_loss",
                    "log_loss_state",
                    "qualification_brier",
                    "threshold_available",
                    "scored_probabilities",
                    "graded_directions",
                    "wins",
                    "losses",
                    "over_wins",
                    "over_losses",
                    "under_wins",
                    "under_losses",
                    "own_effective_sample_mean",
                    "defense_effective_sample_mean",
                    "zero_mass_errors",
                ),
            )
            if not r["scored_points"] and not r["scored_probabilities"]:
                base["status"] = INSUFFICIENT
            add(rows, "window_expanded_scores", base, source_name=source_name)


def original_selections(data, rows):
    for r in data["weekly"] + data["aggregates"]:
        model, grade = r["method"], r["edition"]
        origin = {
            "original_preslate": "Original Website pre-slate",
            "later_week_archive": "Later saved Website archive",
        }.get(model, "Session C reconstructed pregrade order")
        d = {
            "season": data["season"],
            **selected(
                r,
                "week",
                "capacity",
                "side",
                "unfilled",
                "unknown",
                "push",
                "selected",
                "window",
                "venue_settled",
            ),
            "origin": origin,
            "view": grade,
            "category": "all",
            "selection": "Original ordered first six"
            if r["capacity"] == 6
            else "Original Top 12",
            "model": model,
            "comparison": "Exact saved membership",
            "wins": r["win"],
            "losses": r["loss"],
            "dnp": r["statistical_dnp"],
            "status": "Retrospective statistical grade",
            "observed_hit": r["win"] / (r["win"] + r["loss"])
            if r["win"] + r["loss"]
            else None,
        }
        if origin.startswith("Session C"):
            d["selection"] = (
                "Reconstructed first six"
                if r["capacity"] == 6
                else "Reconstructed Top 12"
            )
        if "whole_weeks" in r:
            d.update(
                tickets_won=r["whole_weeks"].get("all_hit", 0),
                tickets_lost=r["whole_weeks"].get("known_loss", 0),
                weeks_represented=len(r["weeks"]),
            )
        if r.get("whole"):
            d["ticket_result"] = r["whole"]
        add(rows, "window_ranked", d, source_name="originals-website.json")
        if (
            r.get("window") == "W9-12"
            and model
            in {"original_preslate", "later_week_archive", "C_pregrade_website"}
            and (
                (
                    model in {"original_preslate", "later_week_archive"}
                    and grade == "section77_statistical_outcomes"
                )
                or (model == "C_pregrade_website" and grade == "C_final")
            )
        ):
            add(
                rows,
                "window_leaders",
                {
                    **d,
                    "admitted": False,
                    "metric": "Decided side accuracy",
                    "value": d["observed_hit"],
                    "scored": r["win"] + r["loss"],
                    "conclusion": "Original ordering and grade edition retained",
                },
                source_name="originals-website.json",
            )


def pregame(data, rows, witness):
    confirmed = bool(witness)
    origin = "Lab rest-of-week pregame issue"
    base = {
        "origin": origin,
        "season": data["season"],
        "week": data["week"],
        "issued_at": data["issued_at"],
        "first_kickoff": data["cohort_first_kickoff"],
        "games": data["games_with_cases"],
        "eligible_games": data["eligible_games"],
        "scored": 0,
        "status": "Prospective outcome pending"
        if confirmed
        else "Pregame persistence unverified",
    }
    if witness:
        if (
            witness["case_sha256"] != data["case_identity_sha256"]
            or witness["ordered_sha256"] != data["ordered_membership_sha256"]
            or witness["cases"] != data["case_count"]
            or witness["issued_utc"] != data["issued_at"]
            or not datetime.fromisoformat(data["issued_at"])
            <= datetime.fromisoformat(witness["observed_utc"])
            < datetime.fromisoformat(data["cohort_first_kickoff"])
        ):
            raise ValueError(
                "Pregame readback does not bind the recorded issue before kickoff"
            )
        base.update(
            witness_utc=witness["observed_utc"], source_revision=witness["commit"]
        )
    for r in data["coverage"]:
        eligible = r["eligible"]
        available = r["over"] + r["under"]
        add(
            rows,
            "window_forecasts",
            {
                **base,
                **selected(r, "model", "over", "under", "abstentions"),
                "eligible": eligible,
                "available": available,
                "coverage": available / eligible if eligible else None,
                "selection": "Ordinary statistical directions",
            },
            source_name="forward-issue.json",
        )
    for r in data["lists"]:
        add(
            rows,
            "window_forecasts",
            {
                **base,
                **selected(r, "model", "side", "capacity", "filled", "unfilled"),
                "selection": "Ordered pregame selection",
                "coverage": r["filled"] / r["capacity"] if r["capacity"] else None,
            },
            source_name="forward-issue.json",
        )


def production_bands(report, rows):
    n = "matchup-bands-results.json"
    for r in report["panels"]:
        d = {
            "season": 2026,
            "window": "W5–12",
            "origin": r["edition"],
            "player_band": r["player"],
            "defense_band": r["defense"],
            "group": r["split"],
            "model": "Production and allowance bands",
            "comparison": "All observed band opportunities",
            "eligible": r["offers"],
            "scored": r["decisions"],
            "games": r["games"],
            "players": r["athletes"],
            "dnp": r["dnp"],
            "unknown": r["unresolved"],
            "push": r["pushes"],
            "overs": r["overs"],
            "unders": r["unders"],
            "over_rate": r["over_rate"],
            "under_rate": r["under_rate"],
            "status": HISTORICAL if r["decisions"] else INSUFFICIENT,
        }
        if r["split"] == "week":
            d["week"] = int(r["value"])
        elif r["split"] in {"role", "category", "line_signal"}:
            d[
                {
                    "role": "position",
                    "category": "category",
                    "line_signal": "line_signal",
                }[r["split"]]
            ] = r["value"]
        add(rows, "window_bands", d, source_name=n)
    for r in report["primary"]:
        band = "high" if r["direction"] == "over" else "low"
        d = {
            "season": 2026,
            "window": "W5–12",
            "origin": r["edition"],
            "player_band": band,
            "defense_band": band,
            "side": r["direction"],
            "comparison": "Identical scored directions",
            "metric": "Decided side accuracy",
            "model": f"{band.title()} player and {band} allowance",
            "reference": r["baseline"],
            "wins": r["band_wins"],
            "reference_wins": r["baseline_wins"],
            "matched": r["matched"],
            "games": r["matched_games"],
            "weeks_represented": r["matched_weeks"],
            "players": r["matched_athletes"],
            "eligible": r["offers"],
            "value": r["band_wins"] / r["matched"] if r["matched"] else None,
            "reference_value": r["baseline_wins"] / r["matched"]
            if r["matched"]
            else None,
            "difference": r["accuracy_difference"],
            "status": HISTORICAL if r["matched"] else INSUFFICIENT,
            "admitted": False,
            "conclusion": "Statistical comparison on paired offers",
        }
        interval(
            d,
            (r["game_block"] or {}).get("family98_75"),
            "family_game_low",
            "family_game_high",
        )
        interval(
            d,
            (r["week_block"] or {}).get("family98_75"),
            "family_week_low",
            "family_week_high",
        )
        for name in ("window_leaders", "window_bands"):
            add(rows, name, d, source_name=n)


def extract(readme, rows, sources):
    from .s77_site_portfolios import include as policies, weekly_and_paired, repeated
    from .s77_site_windows import include as window_scores

    commitments = {}
    documents = {}

    def load(name):
        if name in documents:
            return documents[name]
        data, info = source(readme, name)
        sources[name] = info
        if isinstance(data, dict):
            documents[name] = data
        return data

    core = load("expanded-primary.json")
    commitments.update({f: v["sha256"] for f, v in core["aggregate_files"].items()})
    commitments.update(
        {v["file"]: v["sha256"] for v in load("windows-results.json")["partitions"]}
    )
    portfolios = load("portfolio-results.json")
    method_inputs = portfolios["source_sha256"]
    producer = load("windows-results.json")["producer_readback"]
    tie = load("windows-rank-tie-audit.json")
    if not (
        producer["predictor_sha256"]
        == method_inputs["predictions"]
        == tie["corrected_forecast_sha256"]
        and method_inputs["gate_index"] == producer["offer_index_sha256"]
        and load("ranked-results.json")["source_sha256"] == method_inputs
    ):
        raise ValueError(
            "Public scores and selection policies use different pregrade editions"
        )
    weekly = portfolios["owner_files_sha256"]
    if (
        load("portfolio-repeat.json")["distinct_policy_weekly"]
        != weekly["portfolio-weekly.ndjson.gz"]
    ):
        raise ValueError("Repeated tickets cite a different distinct-ticket baseline")
    for name in ("rank-weekly.ndjson.gz", "portfolio-weekly.ndjson.gz"):
        commitments[name] = weekly[name]
    if (
        load("portfolio-paired.json")["input_weekly_sha256"]
        != weekly["portfolio-weekly.ndjson.gz"]
    ):
        raise ValueError("Portfolio comparison cites a different weekly source")
    expanded(core["rows"], rows, primary=True)
    expanded(load("expanded-pairs.ndjson.gz"), rows)
    expanded(load("expanded-scores.ndjson.gz"), rows, pair=False)
    intake = load("intake.json")
    clocks = {(r["week"], r["edition"]): r for r in intake["sources"]}
    for r in intake["weeks"]:
        edition = r["edition"]
        c = clocks[(r["week"], edition)]
        common = {
            "season": 2026,
            "week": r["week"],
            "origin": edition,
            "eligible": r["external_groups"],
            "source_revision": c["revision"],
            "issued_at": c["issued_at"],
            "cutoff": c["cutoff"],
            "archive_at": c["archive_at"],
        }
        add(
            rows,
            "window_qualification",
            {
                **common,
                "objective": "Original offer and outcome coverage",
                "status": HISTORICAL,
                "scored": r["known_statistical"],
                "dnp": r["statistical_DNP"],
                "both_sides_priced": r["both_sides_priced"],
                "threshold_only": r["threshold_only"],
                "source_ordered": r["source_ordered_picks"],
                "ordered_bound": r["source_picks_bound_to_external"],
                "conclusion": "Source-clocked forecast and statistical outcome availability",
            },
            source_name="intake.json",
        )
        add(
            rows,
            "window_qualification",
            {
                **common,
                "objective": "Documented venue settlement",
                "status": "Unqualified for venue settlement",
                "scored": 0,
                "conclusion": "No verified action and event-level settlement record",
            },
            source_name="intake.json",
        )
    production_bands(load("matchup-bands-results.json"), rows)
    original_selections(load("originals-website.json"), rows)
    forward = load("forward-issue.json")
    witness = load("forward-witness.json")
    commitments["forward-issue.json"] = witness["public_sha256"]
    grade_contract = load("forward-grading-contract.json")
    add(
        rows,
        "window_qualification",
        {
            "season": forward["season"],
            "week": forward["week"],
            "origin": "Lab rest-of-week pregame issue",
            "objective": "Current statistical grading protocol",
            "status": "Research grading contract",
            "conclusion": grade_contract["operating_scope"],
        },
        source_name="forward-grading-contract.json",
    )
    first_check = grade_contract["first_actual_verification"]
    if (
        first_check["eligible"] != forward["case_count"]
        or first_check["first_eligible_kickoff_utc"] != forward["cohort_first_kickoff"]
    ):
        raise ValueError("Initial grading observation differs from the issued cohort")
    add(
        rows,
        "window_forecasts",
        {
            "season": forward["season"],
            "week": forward["week"],
            "origin": "Lab rest-of-week pregame issue",
            "model": "Official statistical grading",
            "selection": "Initial authenticated grading observation",
            "status": "Prospective outcome pending"
            if not first_check["known"]
            else "Historical grade observation",
            "eligible": first_check["eligible"],
            "scored": first_check["known"],
            "unknown": first_check["unresolved"],
            "observed_at": first_check["observed_utc"],
            "source_revision": first_check["source_revision"],
            "final_games": len(first_check["qualified_original_final_games"]),
            "venue_settlements": first_check["venue_settlements_verified"],
            "first_kickoff": first_check["first_eligible_kickoff_utc"],
        },
        source_name="forward-grading-contract.json",
    )
    pregame(forward, rows, witness)
    correction = load("windows-rank-tie-audit.json")
    add(
        rows,
        "window_qualification",
        {
            "season": 2026,
            "objective": "Defensive percentile tie correction",
            "status": "Verified source correction",
            "method": "Exact rational means and tied midranks",
            "scored": correction["counts"]["compared_rows"],
            **selected(
                correction["counts"],
                "changed_percentiles",
                "gained_forecast",
                "removed_forecast",
                "same_support",
                "abstention_explanation_changed",
            ),
            "conclusion": correction["reason"],
        },
        source_name="windows-rank-tie-audit.json",
    )
    window_scores(load, rows)
    policies(load, rows)
    weekly_and_paired(load, rows)
    repeated(load, rows)
    for name, info in sources.items():
        if sha256((readme / name).read_bytes()).hexdigest() != info["sha256"]:
            raise ValueError(f"Source changed during Section 77 publication: {name}")
    for name, digest in commitments.items():
        if sources[name]["sha256"] != digest:
            raise ValueError(
                f"Aggregate file differs from the producer's declared edition: {name}"
            )


def navigation(rows):
    """Select a real, coherent opening slice from the published editions."""
    defaults = {
        "window_leaders": {
            "origin": "original_preslate",
            "comparison": "Identical scored directions",
            "reference": "player_direction",
            "metric": "Decided side accuracy",
            "sort": "side",
        },
        "window_bands": {
            "origin": "original_preslate",
            "comparison": "Identical scored directions",
            "reference": "player_direction",
            "sort": "side",
        },
        "window_expanded": {
            "category": "rb_first_five",
            "period": "FULL",
            "reference": "all_mix",
            "metric": "binary Brier",
            "comparison": "against all earlier",
            "sort": "calendar_window",
        },
        "window_expanded_scores": {
            "category": "qb_pass",
            "period": "H1",
            "sort": "calendar_window",
        },
        "window_ranked": {
            "origin": "Original Website pre-slate",
            "view": "section77_statistical_outcomes",
            "side": "under",
            "capacity": "12",
            "window": "W9-12",
        },
        "window_points": {
            "origin": "original_preslate",
            "window": "W6–12",
            "group": "category",
            "category": "pass_yd",
            "comparison": "history eligibility, own model",
            "method": "combined",
            "sort": "calendar_window",
        },
        "window_scores": {
            "origin": "original_preslate",
            "window": "W6–12",
            "group": "category",
            "category": "rec",
            "comparison": "history eligibility, own model",
            "method": "combined",
            "sort": "calendar_window",
        },
        "window_paired": {
            "origin": "original_preslate",
            "window": "W6–12",
            "category": "rec",
            "model": "window-c08-combined",
            "reference": "window-c08-player",
            "metric": "Multiclass Brier (sum)",
        },
        "window_confidence": {
            "origin": "original_preslate",
            "window": "W6–12",
            "model": "saved-c-1_cal",
            "sort": "minimum_probability",
        },
        "window_portfolios": {
            "side": "under",
            "window": "W09-12",
            "schedule": "3x6+10x2",
            "model": "saved-website",
            "ticket_size": "all",
            "comparison": "own",
            "eligibility": "all",
            "sort": "tickets_won",
            "dir": "desc",
        },
        "window_portfolio_pairs": {
            "origin": "Registered pre-slate statistical policy",
            "window": "W09-12",
            "schedule": "3x6+10x2",
            "side": "under",
            "eligibility": "all",
            "portfolio": "U",
        },
        "window_forecasts": {
            "selection": "Ordinary statistical directions",
            "sort": "model",
        },
    }
    shortcuts = [
        {
            "label": "High and low matchup bands",
            "query": {
                "dataset": "window_bands",
                "week": "~",
                **defaults["window_bands"],
            },
        },
        {
            "label": "Point-error leaders",
            "query": {
                "dataset": "window_leaders",
                "metric": "MAE",
                "origin": "original_preslate",
                "window": "W6–12",
                "category": "pass_yd",
                "comparison": "core raw, player, opponent and combination",
                "sort": "within_mask_rank",
            },
        },
        {
            "label": "Reception probability comparison",
            "query": {"dataset": "window_paired", **defaults["window_paired"]},
        },
        {
            "label": "First-six Overs",
            "query": {
                "dataset": "window_ranked",
                "side": "over",
                "origin": "Registered pre-slate statistical policy",
                "capacity": "6",
                "category": "all",
                "window": "W09-12",
                "comparison": "own",
                "eligibility": "all",
                "selection": "First 6",
            },
        },
        {
            "label": "Mixed Top 12",
            "query": {
                "dataset": "window_ranked",
                "side": "mixed",
                "origin": "Registered pre-slate statistical policy",
                "capacity": 12,
                "category": "all",
                "window": "W09-12",
                "comparison": "own",
                "eligibility": "all",
            },
        },
        {
            "label": "Repeat the same ticket",
            "query": {
                "dataset": "window_portfolio_pairs",
                "portfolio": "Repeated identical tickets",
                "window": "W09-12",
                "schedule": "3x6+10x2",
                "side": "under",
                "model": "saved-website",
                "ticket_size": "all",
                "eligibility": "all",
                "comparison": "own",
            },
        },
        {
            "label": "38-slot portfolios",
            "query": {"dataset": "window_portfolios", **defaults["window_portfolios"]},
        },
        {
            "label": "Original Top 12 Unders",
            "query": {
                "dataset": "window_ranked",
                "week": "~",
                **defaults["window_ranked"],
            },
        },
        {
            "label": "Pregame coverage",
            "query": {
                "dataset": "window_forecasts",
                "selection": "Ordinary statistical directions",
            },
        },
        {
            "label": "Source and venue coverage",
            "query": {
                "dataset": "window_qualification",
                "objective": "Documented venue settlement",
            },
        },
        {
            "label": "Longest reception",
            "query": {
                "dataset": "window_leaders",
                "season": 2026,
                "category": "receiver_longest",
                "period": "FULL",
                "metric": "binary Brier",
            },
        },
        {
            "label": "Same-case 3–12 weeks",
            "query": {
                "dataset": "window_expanded",
                "season": 2025,
                "week": 13,
                "category": "qb_pass",
                "period": "H1",
                "metric": "MAE",
                "comparison": "weekly available-window common intersection",
                "sort": "calendar_window",
            },
        },
        {
            "label": "First-five window comparisons",
            "query": {"dataset": "window_expanded", **defaults["window_expanded"]},
        },
    ]
    return defaults, shortcuts

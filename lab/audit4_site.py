"""Publish allowlisted statistical summaries from the fourth independent audit."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from .release import validate_pack
from .tactical_inputs import put

ROOT = Path(__file__).resolve().parents[1]
LAB = "https://github.com/NickNicky19/NFL-matchup-context-lab"

# Every field is an aggregate or public qualification. Private single-case offers stay in the owner replay.
TABLES = {
    "context_field_qualification": (
        "Observed tracking and advanced-statistics coverage",
        "Earlier observed NFL Next Gen Stats and PFR game records joined to stable player, team and event identifiers. Missing source rows and explicit zeros are counted separately. A published weekly average time to throw or yards after contact is a player-game measurement. Historical original cutoff clocks remain separately counted.",
        "source_dataset comparison_population source_keys population_exact_known population_without_source source_only games_known players_known explicit_zero historical_cutoff_available",
        "context-qualification.json",
    ),
    "prior_line_stability": (
        "Prior offensive-line changes and passing errors",
        "High turnover means at least two changes in the five leading linemen by offensive snaps in the two earlier team games. The study covers existing QB point errors at that grouping. This exposed descriptive comparison supplies no fitted change to a forecast.",
        "group model cases players games weeks mae rmse bias",
        "context-qualification.json",
    ),
    "integrity_game_groups": (
        "Defense after role and credit reconciliation",
        "Compare the same 2026 Week 13 defense, position and category across the second and third statistical editions. Production averages known opposing player-games. Group production averages separately complete NFL game totals. Rank 1 allows the least production, except that a higher interception rate indicates greater pressure. Ties share rank. Incomplete groups and game-level corrections without individual play assignments remain identifiable.",
        "team position category model season week production_rank prior_production_rank production prior_production known prior_known appearances group_rank prior_group_rank group complete prior_complete scheduled_games efficiency_rank prior_efficiency_rank efficiency opportunities prior_opportunities support",
        "integrity-ranks.json",
    ),
    "integrity_provider_scores": (
        "Original points graded against revised statistical outcomes",
        "The same literal raw, half and full provider-derived points are graded on prior and newly reconciled outcome editions. More graded cases change the evaluation population. Missing statistics, statistical nonappearance and actual venue settlements each have separate meanings.",
        "category view model population available scored games weeks mae rmse bias over_win over_loss under_win under_loss over_dnp under_dnp over_unknown under_unknown",
        "integrity-summary.json",
    ),
    "dependence_yards": (
        "Opportunity and efficiency beyond the provider",
        "Exposed 2026 Weeks 6–12. The candidate adds the estimated dependence between earlier opportunities and yards per opportunity to the unchanged raw point. Negative MAE differences favor the candidate. Intervals resample NFL games and account for three yardage comparisons.",
        "category model eligible forecast_available abstentions known unknown dnp matched games players weeks mae rmse bias delta_mae_vs_raw ci_low ci_high",
        "opportunity-dependence.json",
    ),
    "opportunity_laws": (
        "Player opportunity distributions",
        "Earlier player shares are applied to joint team volumes. Each arm uses the same qualified offensive appearances within its comparison. CRPS scores the full opportunity distribution. Raw provider point forecasts have no comparable distribution here.",
        "category model cohort eligible available_yardage_laws matched games players weeks mae rmse bias crps interval_coverage",
        "opportunity-dependence.json",
    ),
    "h1_grade_diagnostics": (
        "Probability performance by statistical grade edition",
        "W9–12 saved H1 half-points. Binary Over Brier scores the squared error in the Over probability. A positive calibration bias means Over was forecast too often. Linear reliability is descriptive. The final roster and credit edition, previous corrected edition and newly graded records have separate counts.",
        "view category model eligible available abstentions known_outcomes graded unknown_outcomes statistical_dnps scored_players scored_games coverage binary_brier natural_log_loss zero_mass_contradictions mean_over observed_over calibration_bias linear_reliability_intercept linear_reliability_slope auc",
        "probability-final-labels.json",
    ),
    "h1_confidence_thresholds": (
        "Observed accuracy at 80%, 85% and 90% confidence",
        "Use the named side and probability threshold together. Graded and issued counts use separate denominators. The interval resamples complete NFL games. Each of the three minimum thresholds includes all higher probabilities.",
        "view category model side minimum_probability eligible issued graded unknown statistical_dnp graded_players graded_games mean_named_probability_graded observed_hit calibration_gap ci_low ci_high share_of_eligible",
        "probability-final-labels.json",
    ),
    "h1_capacity_editions": (
        "Original selections at fixed capacity",
        "Every historical order keeps its original members and game relationships. A first-six ticket counts as an all-hit week only if all six original statistical decisions win. A verified statistical nonappearance does not establish a bookmaker void.",
        "season week view model side capacity selected unfilled decided wins losses dnp push unknown games tickets_won tickets_lost tickets_unresolved",
        "probability-final-labels.json",
    ),
    "h1_preserved_under_orders": (
        "Original Under selection orders after outcome review",
        "Each row preserves one weekly order at its original capacity. Pool-wide and selected outcomes use the same statistical grade edition. DNP identifies statistical nonappearance. A six-leg probability requires further joint calibration.",
        "week model capacity eligible slots known wins losses dnp push unknown games players ticket_state rate",
        "probability-diagnosis.json",
    ),
    "support_decision_bounds": (
        "Historical support-aware point bounds",
        "Earlier saved points lack a complete as-issued peer trace. The bounds allow either raw or half strength on the missing decisions. They bound mean absolute error under unknown support and do not describe an achievable backtest.",
        "category eligible available abstained all_known matched games players raw_mae lower upper lower_minus_raw_mae upper_minus_raw_mae unknown_decisions",
        "support-historical.json",
    ),
    "support_issue": (
        "Frozen support-aware Week 13 cohort",
        "One row per statistical category and base source. Half strength was applied only where its registered direction and leave-one-game support passed. Forecasts were independently witnessed before the earliest kickoff.",
        "category base_source eligible candidate_available adjusted_half points_changed games players issued_at",
        "support-w13-issue.json",
    ),
    "expanded_fixed_results": (
        "Expanded targets and period forecasts",
        "Fixed earlier-history controls on matched priors in 2025 Weeks 6–18 and 2026 Weeks 6–12. Positive denominators and played periods govern eligibility. A positive infinity count preserves a zero-probability miss even when numeric log loss cannot be represented.",
        "season category period model eligible available abstained outcome_known missing_outcome scored games players weeks mae rmse bias brier log_loss infinite_log_loss crps covered_p10_p90",
        "expanded-results.json",
    ),
    "expanded_matched_effects": (
        "Paired expanded-target comparisons",
        "Candidate minus baseline on the same cases. Lower loss is better. The eight registered primary contrasts use 99.375% game-cluster intervals within each season. Period comparisons are exploratory.",
        "season category period family metric model baseline matched games delta ci_low ci_high",
        "expanded-results.json",
    ),
    "expanded_target_stages": (
        "Scientific qualification of all 53 targets",
        "Each statistical contract is assessed at ten stages. Read the evidence and population for each stage. A verified calculation, an issued forecast and an independently demonstrated predictive gain require different evidence.",
        "category role stage stage_name status evidence scope_limitations",
        "expanded-target-matrix.json",
    ),
    "expanded_frozen_controls": (
        "New Week 13 expanded-control issue",
        "One target per identified player or team, game and period. Supported counts require at least one eligible registered arm. All applicable arms were frozen together. The original Week 13 team, period and threshold issues have separate origins.",
        "season week category period eligible supported abstained model issued_at first_kickoff",
        "expanded-w13-issue.json",
    ),
}


def select(data, key):
    if key == "context_field_qualification":
        for field, r in data["metrics"].items():
            yield dict(r, source_dataset=field)
    elif key == "prior_line_stability":
        for group in ("high", "low"):
            row = data["provider_ol_continuity"][group]
            for arm in ("none", "half", "full"):
                yield dict(row, **row[arm], model=arm, group=group)
    elif key == "integrity_game_groups":
        yield from data
    elif key == "integrity_provider_scores":
        for r in data["provider_point_scores_and_directions"]:
            counts = r["states"]
            yield dict(
                r,
                view=r["edition"],
                **{
                    k: counts.get(k, 0)
                    for k in (
                        "over_win",
                        "over_loss",
                        "under_win",
                        "under_loss",
                        "over_dnp",
                        "under_dnp",
                        "over_unknown",
                        "under_unknown",
                    )
                },
            )
    elif key == "dependence_yards":
        for r in data["yardage"]:
            ci = r["paired_game_interval"] or [None, None]
            yield dict(r, ci_low=ci[0], ci_high=ci[1])
    elif key == "opportunity_laws":
        yield from data["opportunities"]
    elif key == "h1_grade_diagnostics":
        for r in sorted(
            data["score_panels"],
            key=lambda z: (
                z["view"] != "final",
                z["category"] != "all",
                z["arm"] != "neutral",
            ),
        ):
            yield dict(r, model=r["arm"])
    elif key == "h1_confidence_thresholds":
        records = [r for r in data["confidence"] if r["group"] == "at_least"]
        for r in sorted(
            records,
            key=lambda z: (
                z["view"] != "final",
                z["category"] != "all",
                z["arm"] != "1_cal",
                z["side"] != "chosen",
            ),
        ):
            ci = r.get("game_ci95") or [None, None]
            yield dict(
                r,
                model=r["arm"],
                minimum_probability=r["low"],
                ci_low=ci[0],
                ci_high=ci[1],
            )
    elif key == "h1_capacity_editions":
        yield from sorted(
            data["selection_grades"],
            key=lambda r: (
                r["view"] != "final",
                r["side"] != "under",
                r["model"] != "website",
            ),
        )
    elif key == "h1_preserved_under_orders":
        for r in data["original_under_diagnosis"]["pool_and_tickets"]:
            yield dict(r, model=r["method"], eligible=r.get("pool", {}).get("slots"))
    elif key == "support_decision_bounds":
        for r in data["scores"]:
            yield {**r, **r["identification"]}
    elif key == "support_issue":
        for r in data["by_category_and_base"]:
            yield dict(r, issued_at=data["issued_at"])
    elif key in ("expanded_fixed_results", "expanded_matched_effects"):
        for r in data["scores" if key == "expanded_fixed_results" else "paired"]:
            yield dict(
                r, category=r["target"], model=r.get("model", r.get("challenger"))
            )
    elif key == "expanded_target_stages":
        for r in data["targets"]:
            for stage in r["stages"]:
                yield dict(
                    stage,
                    category=r["id"],
                    role=r["role"],
                    stage_name=stage["name"],
                    scope_limitations=r["scope_limitations"],
                )
    elif key == "expanded_frozen_controls":
        for name, r in data["by_target_period"].items():
            cat, period = name.rsplit(".", 1)
            yield dict(
                r,
                category=cat,
                period=period,
                season=data["season"],
                week=data["week"],
                model="expanded-fixed-controls-v1",
                issued_at=data["issued_utc"],
                first_kickoff=data["first_kickoff"],
            )
    else:
        raise KeyError(key)


def build(reports, destination, edition):
    datasets = []
    cache = {}
    for key, (title, definition, fields, filename) in TABLES.items():
        if filename not in cache:
            raw = (reports / filename).read_bytes()
            if hashlib.sha256(raw).hexdigest() != edition["inputs"][filename]:
                raise ValueError(
                    "Public scientific report differs from its release: " + filename
                )
            cache[filename] = json.loads(raw)
        cols = fields.split()
        parts = defaultdict(list)
        for r in select(cache[filename], key):
            if not set(cols).intersection(r):
                raise ValueError("Empty public projection: " + key)
            row = {col: r.get(col) for col in cols}
            parts[row.get("season", 2026), row.get("week")].append(row)
        partitions = []
        for (season, wk), rows in sorted(
            parts.items(), key=lambda pair: (pair[0][0] or 0, pair[0][1] or 0)
        ):
            for i in range(0, len(rows), 300):
                name = f"{key}/{season}-{wk or 'all'}-{1 + i // 300:02}.json"
                chunk = rows[i : i + 300]
                p = destination / name
                put(p, chunk)
                partitions.append(
                    dict(
                        path=name,
                        rows=len(chunk),
                        season=season,
                        week=wk,
                        sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                    )
                )
        datasets.append(
            dict(
                id=key,
                title=title,
                description=definition,
                denominator=definition,
                columns=[
                    dict(key=c, label=c.replace("_", " ").capitalize()) for c in cols
                ],
                as_of=edition["as_of"],
                source_url=f"{LAB}/blob/{edition['revision']}/reports/audit4/{filename}",
                status="Frozen pregame research"
                if key in ("expanded_frozen_controls", "support_issue")
                else "Scientific qualification"
                if key == "expanded_target_stages"
                else "Development-exposed research",
                rows=sum(p["rows"] for p in partitions),
                partitions=partitions,
            )
        )
    put(
        destination / "index.json",
        dict(
            schema_version=1,
            revision=edition["revision"],
            as_of=edition["as_of"],
            datasets=datasets,
        ),
    )
    validate_pack(destination / "index.json")
    return {d["id"]: d["rows"] for d in datasets}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reports", type=Path, default=ROOT / "reports/audit4")
    p.add_argument("--destination", type=Path, default=ROOT / "site/data/audit4")
    a = p.parse_args()
    print(
        build(
            a.reports,
            a.destination,
            json.loads((a.reports / "website-edition.json").read_bytes()),
        )
    )

"""Publish registered selection, forecast-error and prospective comparisons as aggregate rows."""

from collections import defaultdict
from pathlib import Path
import tempfile

from .rs_refresh import safe_repo_update
from .s77_site import HISTORICAL, LABELS, ROOT, interval, selected, source, write_study_pack


TABLES = {
    "pick_capacity": ("Top Picks by capacity", "Compare the same side, eligibility rule and requested weekly capacity. Wins per slot counts empty and unresolved slots in the denominator. Decided accuracy uses wins and losses. The source-multiplier sensitivity requires both source-side multipliers on the common offer mask. Blank base-line prices do not qualify. A pooled row combines the original weeks."),
    "pick_carryover": ("Prior-season information on matched selections", "Both methods start with the same offers and players. Compare weekly capacity, wins, empty slots and all-hit lists. The difference is shrinkage minus current-season wins per requested slot. The game- and week-block intervals refer to that paired difference."),
    "pick_native": ("Original Website and reconstructed selection orders", "Issued-full preserves the archived native side lists and original ordering. The other methods replay the producer’s eligibility and ranking with another point forecast. Rows outside the exact half-point research frame retain their own count."),
    "pick_margin": ("Projection and line gaps", "The line-to-provider gap plus provider error gives the realized margin in the chosen direction. Positive values favor the selected side. Category rows use the statistic’s units. All-category rows use the producer’s category scales. Standardized wins use the same week and category mix."),
    "pick_random": ("Outcome-blind ranking controls", "The 256 seeded rankings use the same eligible offers. Observed wins are from the Website ranking. Average control wins and losses show how the same scheduled capacity performed under the stated randomization."),
    "pick_selection_effects": ("Website ranking against matched controls", "Each row compares wins per requested slot on the same NFL weeks. Positive differences favor the Website. The Holm-adjusted p-value covers all 12 primary side and capacity comparisons."),
    "pick_workload": ("Workload and selection outcomes", "The workload groups use actual offensive snaps divided by the expected snaps recorded before kickoff. This retrospective breakdown can show reduced playing time. Determining its cause requires separate evidence."),
    "pick_bias": ("Earlier provider error distributions", "Earlier literal provider forecasts and corrected player-game outcomes supply the residual pool. A positive residual means actual production exceeded the provider’s point. Quantiles use the category’s original units."),
    "pick_residuals": ("Provider residual law comparisons", "Compare methods on the same category and eligibility mask. Binary Over Brier and natural-log loss use the statistical outcome at the retained half-point line. Point errors use the category’s units."),
    "pick_paired": ("Residual probability improvements on matched offers", "The Brier difference is challenger minus reference. Negative values favor the challenger. Game- and week-block intervals use the registered familywise correction."),
    "pick_residual_ranks": ("Residual-ranked selections by side", "Capacity is the number of requested weekly slots. Wins and losses use the recorded statistical result. Compare methods within the same category, selection horizon and mask."),
    "pick_confidence": ("Confidence and observed accuracy", "Mean confidence is the probability assigned to the chosen side. Observed accuracy is wins divided by graded decisions. The gap is observed accuracy minus mean confidence. Intervals on the gap group selections by NFL game or week."),
    "pick_scoring": ("Probability accuracy by category and week", "Binary Over Brier and natural-log loss assess probability estimates. AUC measures discrimination. Intercept and slope describe calibration on the named evaluation population."),
    "pick_confirmation": ("Original and challenger prospective results", "The Week 13 origins share offers. Each origin keeps its original membership and grade edition. The Section 79 comparison starts in Week 14 and requires a witnessed pregame issue before a final can qualify."),
}

# These inputs are approved aggregate products. Explicit projection keeps records,
# price/line data, capsules and source body fields out of the browser edition.
FIELDS = """
method mask category side window capacity slots out_of_frame selected issued available graded known unknown
statistical_dnp dnp push pushes unfilled filled fully_graded all_hit players games weeks
lists wins_per_slot accuracy eligible supported wins losses margin_n threshold_minus_raw
provider_minus_actual line_minus_actual full_minus_raw raw_only_correct full_only_correct
both_correct neither_correct same_week_category_expected_wins matched_for_standardization
outside_selected_expected_wins outside_selected_matched outside_selected_observed_wins wins_despite_opposing_provider_error
distinct_games distinct_players distinct_weeks stratum player_games error_mean
error_median error_sd error_q10 error_q90 brier log_loss log_loss_state mae rmse bias auc
group mean_confidence gap game_low game_high week_low week_high binary_brier
calibration_intercept calibration_slope mean_p_over observed_over week objective candidate
reference status differential origin issue_sha256 membership_sha256 source_revision observed_at paired mean_difference
filled loss win unresolved list_id matched delta registered_week scheduled_slots selected_grade_coverage decision_coverage
mean_wins mean_losses mean_push mean_dnp mean_unknown mean_selected observed seeds upper_tail_monte_carlo
advantage_shrink_wins_per_scheduled_slot advantage_website_wins_per_scheduled_slot n_games n_weeks holm_p p_sign_flip
 baseline baseline_brier family_game_low family_game_high family_week_low family_week_high
all_hit_lists filled_lists fully_graded_lists abstentions decisions no_forecast known_outcomes known_unconfirmed_use
eligible_unknown eligible_dnp eligible_known eligible_statistical_dnp zero_mass_misses zero_mass_actuals
use_unconfirmed mean_issued_confidence point_graded point_games issued_over issued_under issued_at first_kickoff
 forecast_issue_sha256 grade_input_sha256 qualified_final_games
""".split()
LABEL = dict(LABELS,
    slots="Requested slots", out_of_frame="Outside matched research frame", possible="Scheduled slots", played="Graded", graded="Graded decisions",
    statistical_dnp="Statistical DNP", all_hit="All-hit lists", wins_per_slot="Wins per requested slot",
    advantage_shrink_wins_per_scheduled_slot="Shrinkage advantage per slot", advantage_website_wins_per_scheduled_slot="Website advantage per slot", upper_tail_monte_carlo="Upper-tail Monte Carlo probability",
    eligible="Eligible offers", margin_n="Cases with both signed terms", threshold_minus_raw="Line-to-provider gap",
    provider_minus_actual="Provider error", line_minus_actual="Realized margin",
    full_minus_raw="Full minus raw point", matched_for_standardization="Comparable decisions",
    same_week_category_expected_wins="Expected wins at week/category rate",
    outside_selected_expected_wins="Expected wins from unselected cases",
    outside_selected_matched="Matched outside selected cases", brier="Binary Over Brier",
    binary_brier="Binary Over Brier", log_loss="Natural-log loss", auc="ROC AUC",
    mean_confidence="Mean predicted confidence", accuracy="Decided accuracy",
    delta="Brier difference", baseline_brier="Reference Brier", family_game_low="Adjusted game low", family_game_high="Adjusted game high",
    family_week_low="Adjusted week low", family_week_high="Adjusted week high", gap="Calibration gap (pp)", game_low="Game-block low", game_high="Game-block high", week_low="Week-block low",
    week_high="Week-block high", eligible_unique_offers="Distinct eligible offers",
    error_mean="Mean residual", error_median="Median residual", error_sd="Residual SD",
    error_q10="10th percentile", error_q90="90th percentile")
FACETS = {"pick_capacity": ["category", "side"], "pick_residuals": ["category"],
          "pick_scoring": ["category"], "pick_confidence": ["category"]}
DEFAULTS = {"pick_capacity": {"category": "all", "side": "under", "capacity": 6, "mask": "common-all"},
            "pick_residual_ranks":{"category":"all","side":"under","capacity":6,"mask":"common"},
            "pick_carryover":{"category":"rec","side":"mixed","capacity":6},
            "pick_native":{"side":"under","capacity":6},
            "pick_random":{"side":"under","capacity":6},
            "pick_margin": {"category": "all","side": "under","capacity": 6},
            "pick_workload": {"side": "under", "capacity": 6},
            "pick_scoring": {"category": "all", "side": "mixed"},
            "pick_residuals": {"category": "all"}, "pick_confidence": {"category": "all"}}


def project(row):
    if isinstance(row.get("qualified_final_games"), list):
        row = {**row, "qualified_final_games": len(set(row["qualified_final_games"]))}
    data = selected(row, *FIELDS)
    if data.get("week") == 0:
        data.pop("week")
    for field, lo, hi in (("game_interval", "game_low", "game_high"),
                          ("week_interval", "week_low", "week_high")):
        interval(data, row.get(field), lo, hi)
    if "intervals" in row:
        for unit in ("game", "week"):
            limits = row["intervals"].get(unit)
            if limits:
                interval(data, limits.get("familywise_95"), f"family_{unit}_low", f"family_{unit}_high")
    return data


def weekly_confirmation(releases, read, add, sources):
    """Bind owner-issued public grades to the independently witnessed original issue."""
    for path in sorted(releases.glob("[0-9][0-9][0-9][0-9]/w[0-9][0-9]/issue.json")):
        folder = path.parent
        season, week = int(folder.parent.name), int(folder.name[1:])
        def load(filename):
            key = f"releases/section79/forward/{season}/w{week:02d}/{filename}"
            return key, read(key)

        key, issue = load("issue.json")
        if (issue["season"], issue["week"]) != (season, week):
            raise ValueError("Section 79 issue does not match its weekly publication path")
        issue_hash = sources[key]["sha256"]
        verified = (folder / "witness.json").is_file()
        if verified:
            from .s79_forward_grade import bound
            _, witness = load("witness.json")
            bound(issue, witness)
            if witness["public_sha256"] != issue_hash:
                raise ValueError("Section 79 witness differs from published issue")
        grade_exists = (folder / "grades/current.json").is_file()
        if grade_exists and not verified:
            raise ValueError("Section 79 grading requires a witnessed public issue")
        status = "Witnessed pregame issue" if verified else "Awaiting independent issue witness"
        add("pick_confirmation", key, {"method": issue["model"], "eligible": issue["case_count"],
            "supported": issue["supported"], "games": issue["distinct_games"], "players": issue["distinct_players"],
            "issued_at": issue["issued_at"], "first_kickoff": issue["cohort_first_kickoff"],
            "membership_sha256": issue["ordered_membership_sha256"], "issue_sha256": issue_hash}, status,
            season=season, week=week)
        if not grade_exists:
            continue
        grade_key, grade = load("grades/current.json")
        if grade["forecast_issue_sha256"] != issue_hash or (grade["season"], grade["week"]) != (season, week):
            raise ValueError("Section 79 grade differs from issued forecast or period")
        if grade["membership_sha256"] != issue["ordered_membership_sha256"] or grade["grade_input_sha256"] != issue["private_packet_sha256"]:
            raise ValueError("Section 79 original selection membership or grading input changed")
        common = selected({**grade,"qualified_final_games":len(set(grade["qualified_final_games"]))}, "membership_sha256", "forecast_issue_sha256", "grade_input_sha256",
                          "source_revision", "observed_at", "eligible", "known", "qualified_final_games")
        status = "Append-only statistical grade"
        for row in grade["lists"]:
            add("pick_confirmation", grade_key, {**common, **row, "objective": "Frozen selection list"},
                status, season=season, week=week)
        for method in ("candidate", "reference"):
            summary = grade["binary"].get(method)
            if isinstance(summary, (float, int)):
                row = {"method": method, "binary_brier": summary}
            elif isinstance(summary, dict):
                row = {**summary, "method": method}
            else:
                row = {"method": method}
            add("pick_confirmation", grade_key,
                {**common, **row, "objective": "Binary Over Brier",
                 "paired": grade["binary"].get("paired"), "mean_difference": grade["binary"].get("mean_difference")},
                status, season=season, week=week)


def make_pack(reports, out, releases=None):
    records, sources = defaultdict(list), {}

    def read(name):
        if name.startswith("releases/section79/forward/"):
            relative = Path(name).relative_to("releases/section79/forward")
            if releases is None or ".." in relative.parts:
                raise ValueError("Invalid weekly publication path")
            body, metadata = source(releases / relative.parent, relative.name, section="section79")
            metadata.update(name=name, download_url=metadata["download_url"].split("/reports/section79/")[0]+"/"+name)
            sources[name] = metadata
        else:
            body, sources[name] = source(reports, name, section="section79")
        return body

    def add(table, name, row, status=HISTORICAL, season=2026, week=None):
        record = project(row)
        if not record:
            raise ValueError(f"Empty aggregate projection for {table} in {name}")
        record.update(season=season, source_report=name, status=status)
        if week is not None:
            record["week"] = week
        records[table].append(record)

    for name, bindings in [
        ("selection-capacity.ndjson.gz", [(None, "pick_capacity")]),
        ("selection-native.json", [("totals", "pick_native"), ("weekly", "pick_native")]),
        ("selection-summary.json", [("primary", "pick_selection_effects")]),
        ("selection-random.json", [("rows", "pick_random")]),
        ("margin-results.json", [("panels", "pick_margin"), ("workload", "pick_workload")]),
        ("residual-results.json", [("ordinary", "pick_residuals"), ("error_distributions", "pick_bias"), ("pairs","pick_paired")]),
        ("residual-ranks.json", [("rows","pick_residual_ranks")]),
        ("confidence-results.json", [("reliability", "pick_confidence"), ("panels", "pick_scoring")]),
    ]:
        body = read(name)
        for key, table in bindings:
            for row in (body if key is None else body[key]):
                add(table, name, row)

    name = "selection-context.json"
    for pair in read(name)["carryover"]:
        for method, counts in pair["methods"].items():
            add("pick_carryover", name, {**pair, **counts, "method":method, "weeks":len(pair["weeks"])})

    name = "forward-registration.json"
    registration = read(name)
    for row in registration["primary"]:
        add("pick_confirmation", name, row, "Registered for Week 14 onward")
    name = "forward-current.json"
    current = read(name)
    if current["registration_sha256"] != sources["forward-registration.json"]["sha256"]:
        raise ValueError("Prospective registration differs from the checked preflight")
    for issue in current["issues"]:
        row = {**issue, "origin": issue["name"], "week": 13, "observed_at": current["checked_at"]}
        add("pick_confirmation", name, row, "Week 13 witnessed pregame issue")

    if releases is not None:
        weekly_confirmation(releases, read, add, sources)

    missing = [t for t in TABLES if not records[t]]
    if missing:
        raise ValueError(f"Missing published research rows for {missing}")
    defaults = {}
    for table, filters in DEFAULTS.items():
        if any(all(str(r.get(k)) == str(v) for k, v in filters.items()) for r in records[table]):
            defaults[table] = filters
        else:
            raise ValueError(f"Default comparison has zero observations in {table}: {filters}")
    return write_study_pack(out, records, sources, TABLES, defaults, [], FACETS, "section79",
                            "Published Website selection and provider-residual research",
                            {"pick_confirmation"}, LABEL)


def build(reports=ROOT / "reports/section79", out=ROOT / "site/data/section79",
          releases=ROOT / "releases/section79/forward"):
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".section79-") as folder:
        stage = Path(folder)
        result = make_pack(reports, stage / "pack", releases)
        safe_repo_update([(stage / "pack", out)], stage)
    return result


if __name__ == "__main__":
    for dataset in build()["datasets"]:
        print(f"{dataset['id']} {dataset['rows']:,} aggregate rows")

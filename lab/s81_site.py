"""Publish aggregate incremental-information comparisons using the existing leaderboard."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from .rs_refresh import safe_repo_update
from .s77_site import HISTORICAL, LABELS, ROOT, interval, selected, source, write_study_pack

TABLES = {
    "incremental_numerical": (
        "Point error on matched offers",
        "Mean absolute error, root mean square error and signed bias are in the category’s original units. Compare methods on the same offer population and coverage.",
    ),
    "incremental_reliability": (
        "Reliability of Over probabilities",
        "Within each probability bin, compare mean predicted Over probability with observed Over frequency. The number of graded offers and the source population describe support for each comparison.",
    ),
    "incremental_variation": (
        "Variation at the same point and threshold",
        "Groups share a baseline point, threshold, position and revision. Count the groups where the saved law gives more than one probability. A difference in output alone cannot establish better calibration.",
    ),
    "incremental_coverage": (
        "Pregame source coverage by side",
        "Replay of source availability on the preserved Week 13 board. The maximum attainable first-six capacity counts unique qualified athletes. Sections 79 and 80 start with their own witnessed eligible slate.",
    ),
    "incremental_original": (
        "Original Website ranked lists",
        "Published Website first-six and Top 12 slots retain their original source order and grades. This is the published list population. Paired reconstructions use separate boards and appear in the comparison tables.",
    ),
    "incremental_probability": (
        "Saved probabilities at the original line",
        "One decisive statistical Over outcome per half-point offer. Binary Brier and natural-log loss measure probability quality. Over and Under are complementary. Compare methods on the same support and decision horizon.",
    ),
    "incremental_ranking": (
        "Order within a fixed Over or Under pool",
        "Both methods rank the same eligible offers on the same preassigned side. Confirmed wins per requested slot includes unfilled slots. Use complete-policy results to assess changes in direction or eligibility.",
    ),
    "incremental_policy": (
        "Complete policies on a common board",
        "Each arm selects directions and ranks its own candidates from the same jointly qualified universe. Coverage and original membership matter when comparing confirmed wins per requested slot.",
    ),
    "incremental_effects": (
        "Matched incremental effects",
        "Method-minus-reference differences use matched cases and the displayed unit. Game and week uncertainty preserve clustered observations. Historical differences are development evidence.",
    ),
    "incremental_information": (
        "Opportunity and role evidence at prediction time",
        "Compare earlier information with the original provider clock. A case without an independently timed input retains its fallback or missing status.",
    ),
    "incremental_fit_support": (
        "Authorized model inputs and controls",
        "Training, diagnostic and exposed replication records use the original split. Counts describe qualified coverage. An authorization and an eligible training population do not establish an executed fit.",
    ),
    "incremental_forward": (
        "Original confirmations and weekly evidence",
        "Section 79 probability and fixed-side Under objectives and Section 80 complete-policy side comparisons preserve their original gates. Shared offers, players, games and weeks count once for each stated contrast.",
    ),
}

FIELDS = """
frame scope category method reference objective side capacity period model source feature_group horizon support_status stage
eligible supported available matched graded wins losses dnp unknown push unfilled requested filled abstentions
athletes games weeks all_hit complete_graded correct_per_slot accuracy forecast_coverage outcome_coverage
brier log_loss auc bias mae rmse difference game_low game_high week_low week_high
mean_p_over observed_over reliability_gap kappa zero_actual_mass witnessed_weeks
policy bin issued native fallback multiclass_sum_brier log_loss_state zero_mass maximum_probability_difference
same_point_threshold_position_revision_groups groups_with_different_probabilities complete_qualified
unconfirmed native_available possible_per_slot matched_primary witnessed_terms common_before_side ceiling
multiplicity overlap net_wins opposite_on_same_offer challenger_only reference_only time_window
status information_cutoff numerator denominator admission execution result time_scope charged_fits
""".split()

DISPLAY = dict(LABELS, requested="Requested slots", filled="Filled slots", games="Distinct games",
               policy="Support and fallback policy", native="Native forecasts", issued="Issued forecasts",
               bin="P(Over) bin", difference="Method − reference", time_window="Evaluation weeks",
               athletes="Distinct athletes", weeks="Evaluated weeks", correct_per_slot="Wins per requested slot",
               accuracy="Decided accuracy", brier="Binary Over Brier", log_loss="Natural-log loss",
               auc="Discrimination (AUC)", frame="Offer population", time_scope="Time qualification",
               mean_p_over="Mean P(Over)", observed_over="Observed Over rate", gate="Fit requirements",
               game_low="Game-block low", game_high="Game-block high", week_low="Week-block low",
               week_high="Week-block high", support_status="Source support")

def projection(row):
    """Only explicitly allowed scalar aggregates and identifiable week counts may be published."""
    row = dict(row)
    for old, new in {
        "players":"athletes", "distinct_games":"games", "distinct_players":"athletes", "distinct_weeks":"weeks",
        "pushes":"push", "unknowns":"unknown", "wins_per_requested":"correct_per_slot",
        "decided_accuracy":"accuracy", "mean_over":"mean_p_over", "predicted_over":"mean_p_over",
        "actual_over":"observed_over", "zero_mass":"zero_actual_mass", "complete_decided":"complete_graded",
        "all_hit_lists":"all_hit", "complete_decided_lists":"complete_graded",
        "complete_qualified_lists":"complete_qualified", "win":"wins", "loss":"losses", "delta":"difference", "binary_brier":"brier", "natural_log_loss":"log_loss",
    }.items():
        if old in row and new not in row:
            row[new] = row[old]
    if isinstance(row.get("weeks"), list):
        weeks = row["weeks"]
        if not all(type(w) is int and 1 <= w <= 18 for w in weeks):
            raise ValueError("Invalid list of evaluated regular-season weeks")
        row["time_window"] = ", ".join(map(str, sorted(set(weeks))))
        row["weeks"] = len(set(weeks))
    return selected(row, *FIELDS)

def fit_rows(read, append):
    name = "fit-preflight.json"
    preflight = read(name)
    for key,method,category in [
        ("ridge","receiving-yardage-residual-ridge-proposal-v1","rec_yd"),
        ("reception_calibration","proposed-reception-provider-error-calibration-v1","rec"),
    ]:
        for period, row in preflight[key].items():
            if key == "ridge":
                data = dict(eligible=row["eligible"], supported=row["jointly_supported"], graded=row["joint_known"],
                            athletes=row["matched_athletes"], games=row["matched_games"], weeks=row["weeks"])
            else:
                data = dict(eligible=row["original_offers"], supported=row["qualified_predictions"],
                            graded=row["positive_use_decisive"], athletes=row["distinct_players"],
                            games=row["distinct_games"], weeks=row["distinct_weeks"])
            append("incremental_fit_support",name,dict(data, method=method, category=category,period=period,
                status="Training-input and fixed-control check"))

def make_pack(reports, out):
    records, sources = defaultdict(list), {}
    def read(name):
        body, sources[name] = source(reports, name, section="section81")
        return body
    def append(table,name,row):
        record = projection(row)
        if not record:
            raise ValueError(f"No allowed aggregate fields for {table}")
        record.setdefault("status",HISTORICAL)
        records[table].append(dict(record,source_report=name,season=2026))
    fit_rows(read,append)
    name = "fit-authority.json"
    for method,r in read(name)["fits"].items():
        append("incremental_fit_support",name,dict(method=method,charged_fits=r["charged_fits"],
               status=r["remaining_gate"] or "All source and authorization gates qualified"))
    name = "forward-status.json"
    forward = read(name)
    for family, row in forward["requested_confirmation"].items():
        append("incremental_forward", name, dict(method=family, requested=row["requested_slots"], filled=row["selected_slots"],
               graded=row["graded_decisions"], witnessed_weeks=row["witnessed_weeks"], status=forward["w14_feasibility"]))
    for row in forward["coverage"]:
        for side, ceiling in row["first_six_capacity_ceiling"].items():
            append("incremental_coverage", name, dict(
                category=row["category"], side=side, witnessed_terms=row["witnessed_terms"],
                matched_primary=row["matched_primary"], common_before_side=row["common_before_side"],
                athletes=row["common_athletes"], games=row["common_games"], ceiling=ceiling,
                period="Week 13 source replay", status="Pregame availability replay only"))
    original_name = "section80/mechanism-results.json"
    native,sources[original_name] = source(reports.parent/"section80", "mechanism-results.json", section="section80")
    for r in native["native"]:
        append("incremental_original",original_name,dict(r,method="Original Website",period=r["window"],
               dnp=r["statistical_dnp"],weeks=r["lists"],unfilled=r["requested"]-r["filled"],status="Original archived order"))
    scientific_rows(read,append)
    defaults = {
        "incremental_probability": {"frame":"broad","category":"all","policy":"common-supported"},
        "incremental_ranking": {"frame":"broad","category":"all","policy":"common-supported","capacity":6},
        "incremental_policy": {"frame":"broad","category":"all","policy":"common-supported","capacity":6},
        "incremental_original": {"capacity":12},
    }
    facets = {table: ["frame"] for table in ("incremental_probability", "incremental_ranking",
                                             "incremental_policy", "incremental_effects", "incremental_numerical",
                                             "incremental_reliability", "incremental_variation")}
    return write_study_pack(out, records, sources, TABLES, defaults, [], facets,
                            "section81", "Incremental predictive information at the original horizon",
                            {"incremental_forward", "incremental_fit_support", "incremental_information"}, DISPLAY)

def packed_rows(table):
    for values in table["rows"]:
        yield dict(zip(table["columns"], values, strict=True))


def effect(row):
    for block in ("game", "week"):
        interval(row, row.get(block + "_interval"), block + "_low", block + "_high")
    return row


VOLUME_LAWS = {
    "base":"Provider-error law",
    "changed":"Provider-error law with same-board QB volume",
    "earlier":"Earlier category prevalence",
    "neutral":"Neutral 0.50",
}


def scientific_rows(read, append):
    name = "saved-results.json"
    saved = read(name)
    for measure, table in (
        ("probability", "incremental_probability"), ("reliability", "incremental_reliability"),
        ("variation", "incremental_variation"), ("numerical", "incremental_numerical"),
    ):
        for row in packed_rows(saved[measure]):
            append(table, name, row)
    for row in packed_rows(saved["selection"]):
        scope = row["comparison"]
        table = {"ranking-only":"incremental_ranking", "complete-policy":"incremental_policy"}[scope]
        append(table, name, dict(row, scope=scope))
    for row in packed_rows(saved["paired"]):
        append("incremental_effects", name, effect(dict(row, scope=row.get("comparison"), objective=row["type"])))

    name = "information-results.json"
    info = read(name)
    for row in info["availability"]:
        append("incremental_information", name, row)
    personnel_name = "personnel-clocks.json"
    personnel = read(personnel_name)
    clocks = {board["revision"]: board["board_generated_at"] for board in personnel["sources"]}
    for change in personnel["transitions"]:
        append("incremental_information", personnel_name, dict(
            feature_group="Changed player designation", source="Successive original roster snapshots",
            horizon=clocks[change["earlier"]] + " to " + clocks[change["later"]],
            eligible=change["common"], available=change["changed_designations"], supported=0,
            status=personnel["clock_limit"]))
    for row in info["comparisons"]:
        common = dict(category=row["category"], frame=row["mask"], policy=row["population"], matched=row["n"])
        for metric, result in row["metrics"].items():
            append("incremental_effects", name, effect(dict(common, **result, objective=metric,
                   method=VOLUME_LAWS["changed"], reference=VOLUME_LAWS["base"])))
        for method, values in row["point_sources"].items():
            append("incremental_numerical", name, dict(common, **values, method=method, graded=values["n"]))
    for row in info["probabilities"]:
        common = dict(frame=row["mask"], policy=row["population"], category=row["category"],
                      method=VOLUME_LAWS[row["method"]])
        append("incremental_probability", name, dict(row | common, graded=row["qualified"], issued=row["law_available"],
               dnp=row["statistical_dnp"], unconfirmed=row["known_unconfirmed_use"], abstentions=row["no_law"]))
        for bucket in row["reliability"]:
            append("incremental_reliability", name, dict(common, graded=bucket["count"], mean_over=bucket["mean_over"],
                   observed_over=bucket["observed_over"], bin=f"{bucket['lower']:.1f}–{bucket['upper']:.1f}"))
    for row in info["selections"]:
        scope = row["mode"]
        table = {"fixed-website-side":"incremental_ranking", "complete-policy":"incremental_policy"}[scope]
        append(table, name, dict(row, scope=scope, frame=row["mask"], policy=row["population"],
               method=VOLUME_LAWS[row["method"]], possible_per_slot=row["confirmed_bounds"][1]))

def build(reports=ROOT/"reports/section81",out=ROOT/"site/data/section81"):
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".section81-",dir=out.parent) as tmp:
        stage = Path(tmp)
        result = make_pack(reports,stage/"pack")
        safe_repo_update([(stage/"pack",out)],stage)
    return result

if __name__=="__main__":
    for dataset in build()["datasets"]:
        print(f"{dataset['id']} {dataset['rows']:,} aggregate rows")

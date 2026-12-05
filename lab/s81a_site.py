"""Publish Addendum A aggregate evidence through the existing research site."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from .rs_refresh import safe_repo_update
from .s77_site import ROOT, selected, source, write_study_pack
from .s81a_capture import coverage_signature, timestamp
from .s81a_site_rows import collect

TABLES = {
    "additional_products": ("Expanded statistical targets",
        "Season and week summaries of credited player or team statistics. First-five incomplete sequences and undefined maxima have separate counts. Historical production alone does not establish that a matching market was offered."),
    "additional_personal_history": ("Expanded props on individual historical pages",
        "These selected source records link a stated personal threshold to a game. Inspect the evidence class, available side, clock and action contract before interpreting a statistical grade. Upcoming or source-only observations retain their own status."),
    "additional_personal_scores": ("Saved statistical laws at personal thresholds",
        "Where identities and contracts match, saved statistical forecasts can be evaluated at a later-recovered personal line. The forecast, archived line, qualification and final grade have separate clocks. Subset scores cannot establish a whole-board first-six result."),
    "additional_licensed": ("Recovered historical PrizePicks lines",
        "PropLine retained source-reported opening and closing observations for 2026 Weeks 2–3. The September 29 release followed the games. Distinguish raw sided records, deduplicated quote observations, simultaneous standard pairs and distinct football outcomes. Archive membership does not establish venue settlement."),
    "additional_recovered_support": ("Archived-slate forecast and grade coverage",
        "Separate weekly simultaneous standard offers from each game’s later side-specific origin. Compare within the same vintage, product variant and evidence tier. The historical size of the complete venue board remains unknown."),
    "additional_recovered_probability": ("Probability quality on recovered lines",
        "Earlier 2025 statistical credits supply retrospective controls for recovered 2026 thresholds. Binary Brier uses decisive outcomes; multiclass scores retain any defined tie class. Neither an archived quote nor a later model replay authenticates original preslate model issuance."),
    "additional_recovered_selection": ("More and Less selections on recovered lines",
        "Fixed-side methods reorder the same side pool. Complete policies choose a side and order within available terms. Confirmed wins per requested slot counts missing and unfilled slots in its denominator. Several offers can share one athlete and game."),
    "additional_recovered_effects": ("Paired differences on recovered lines",
        "Compare fixed methods at the same vintage. Game- and week-block intervals and the registered multiplicity adjustment govern each historical contrast. Two exposed NFL weeks cannot demonstrate prospective superiority."),
    "additional_amendment": ("Integer-line sensitivity after historical scoring",
        "The separately registered sensitivity changes the probability law only at integer thresholds. The original and sensitivity rows score the same offers. They are dependent editions and the sensitivity was evaluated after opening the original historical results."),
    "additional_coherence": ("Threshold coherence in the original archive laws",
        "For a given outcome distribution, the probability of exceeding a higher line must not exceed the probability at a lower line. The original asynchronous study preserved two reversals; examine the source diagnostic and the edition before using its probabilities."),
    "additional_recovered_reliability": ("Reliability on recovered lines",
        "Compare predicted event frequency with observed performance in each preregistered bin. The support counts describe historical statistical grades; a winning More or Less entry requires actual venue settlement."),
    "additional_lines": ("Historical offer evidence",
        "Count offers within one source, target and decision period. Pregame-witnessed, later-recovered, partially specified and research-defined terms have different availability evidence. More, Less and tie are statistical grades. Venue settlement requires its own receipt. Individual lines, athlete-level selections and grades are retained in the owner evidence."),
    "additional_capture": ("Weekly producer-board capture",
        "The canonical writer records the venue named by each source term. Each producer revision appears once, with its latest observed timestamp. These counts measure this source’s coverage, not the size of the PrizePicks board."),
    "additional_registry": ("Target and offer coverage",
        "Use each target’s exact statistical contract, evidenced side availability and horizon to determine which comparisons qualify. Missing forecasts and unsupported offers remain visible."),
    "additional_rules": ("PrizePicks rules and source coverage",
        "Each rule has its own source and scope. A qualified statistic, editorial quote or general platform rule can leave the settlement of a particular offer unresolved."),
    "additional_scoring": ("Offensive and kicker fantasy scoring",
        "Exact component arithmetic is defined separately for offense and kickers. An incomplete row retains its known components. Stage coverage and statistical grades are distinct from PrizePicks settlement."),
    "additional_components": ("Missing fantasy scoring components",
        "The denominator is the product’s eligible player-games for this season. Several components can be missing in the same game."),
    "additional_style": ("Team play style and observed departures",
        "Compare the offense’s observed share with its earlier expected share. Matchup departures, prior comparable games and sample support describe behavior. Offensive and defensive efficiency use separate outcome-per-opportunity measures."),
    "additional_efficiency": ("Situational passing and rushing efficiency",
        "Each row groups observed plays by earlier season, down, distance, clock, field position and score. EPA per play divides known EPA by its corresponding opportunity count. Play shares measure frequency, not production."),
    "additional_frozen": ("Existing Week 13 statistical issues",
        "These archived commitments retain their own issuance timestamps and original populations. Counts across models and overlapping issues do not add independent players or games. Open the linked versioned issue for the frozen bodies and grading contract."),
    "additional_team_errors": ("Pregame forecasts of team playcalling",
        "Compare the offense-only, league and opponent-conditioned forecasts within a season and target. Smaller absolute and squared errors are better. These historical games were available during development."),
    "additional_player_results": ("Player forecasts and exact-line evaluation",
        "Use matching sources, action contracts, cutoffs and earlier information. Point errors, probability scores, fixed-side first-six rankings and complete policies have separate units and populations."),
}

FIELDS = set("""
season week category position period role target product team opponent side venue source source_scope frame variant comparison
status topic finding contract source_class feature_group model method reference stage objective mask policy horizon reason binary_graded abstentions fallback native completely_graded
athlete_games statistical_events zero_mass zero_mass_contradictions
eligible known undefined missing unique_games games weeks athletes player_games players matched supported
value_sum zeros negatives opportunities partial_signed_sum incomplete
observed_at changed_integer_laws integers unchanged_nonintegers zero_tie_mass_at_integer zero_mass_actual_integer_ties
weekly_lists order_changed membership_changed replacements opposite_direction_members
distinct_adjacent_thresholds reversals subjects edition claim correct incorrect
supported_sides_verified game_bound settlement_entries scheduled_kickoff prospective_issues_created
evidence_class cohort grade_state over under distinct_players distinct_games log_loss_state restriction
generated_at qualified_venue_terms observations same_instant_pairs player_game_categories standard active_known distinct_player_games
issued graded brier_binary brier_multiclass mean_more actual_more all_hit decided_accuracy loss win bin mean_probability predicted_more observed_more delta k description
clock down distance field score_group play_type epa_per_play epa_count plays issued_at qualified
value_sum source_records exact_terms witnessed_terms recovered_terms partial_terms internal_terms fixed_research_cases
sides_both sides_more_only sides_less_only sides_unestablished matched_points matched_laws statistical_more
statistical_less statistical_tie statistical_dnp statistical_unknown venue_settled
complete partial known_zero_scores partially_bounded recovered_snap_only component missing_components_count rule_id settled mean_donors supported_analog
n mae rmse bias brier log_loss auc accuracy wins losses ties push dnp unknown unfilled filled requested correct_per_slot
mean_predicted observed difference game_low game_high week_low week_high support denominator coverage actual
team_games offense_expected analog_expected observed_departure forecast_departure expected departure baseline analog forecast_status line_status rule_status action_status grade_status
""".split())

DISPLAY = dict(
    source_records="Source records", exact_terms="Exact terms", witnessed_terms="Witnessed before kickoff",
    recovered_terms="Recovered later", partial_terms="Partial terms", internal_terms="Research-defined thresholds",
    statistical_more="Above line", statistical_less="Below line", statistical_tie="At line", statistical_dnp="Statistical DNPs",
    venue_settled="Venue-settled results", source_scope="Source population", week="NFL week", category="Statistical category",
    incomplete="Incomplete sequences", known="Known grades", partial_signed_sum="Partial sequence yards",
    epa_per_play="EPA per qualified play", epa_count="Known EPA opportunities",
    observed_departure="Observed minus offense baseline", forecast_departure="Forecast minus offense baseline",
    offense_expected="Offense-only forecast", analog_expected="Comparable-opponent forecast",
    correct_per_slot="Wins per requested slot", mae="MAE", rmse="RMSE", brier="Binary Brier", log_loss="Natural-log loss",
    athletes="Distinct athletes", games="Distinct games", observed="Observed", mean_donors="Mean prior donor games",
)


def publishable(row):
    """Exclude case identifiers, exact quotes, player records, ranks and sensitive fields."""
    item = selected(row, *sorted(FIELDS))
    for name in ("season", "week"):
        if name in item and (type(item[name]) is not int or not (
                1920 <= item[name] <= 2100 if name == "season" else 1 <= item[name] <= 18)):
            raise ValueError(f"Unexpected {name} for a published regular-season observation")
    return item


def make_pack(reports, out):
    reports = Path(reports)
    data, references = defaultdict(list), {}

    def read(name):
        if name.startswith("ranking-supplement/"):
            file = name.removeprefix("ranking-supplement/")
            rows, references[name] = source(reports.parent / "ranking-supplement", file, section="ranking-supplement")
        elif name.startswith("releases/section81a/venue-coverage/"):
            path = reports.parent.parent / name
            rows, references[name] = source(path.parent, path.name)
            references[name]["download_url"] = ("https://raw.githubusercontent.com/NickNicky19/"
                "NFL-matchup-context-lab/main/" + name)
        else:
            rows, references[name] = source(reports, name, section="section81a")
        return rows

    def add(table, name, row):
        item = publishable(row)
        if not item or table not in TABLES:
            raise ValueError("Missing qualified public data or an unknown Addendum A table")
        data[table].append(dict(item, source_report=name))

    root = reports.parent.parent
    observations = [("capture-current.json", read("capture-current.json"))]
    for path in sorted((root / "releases/section81a/venue-coverage").glob("*/*.json")):
        name = path.relative_to(root).as_posix()
        row = read(name)
        if (path.parent.name != row["origin"] or path.stem != coverage_signature(row)
                or timestamp(row["inspected_at"]) < timestamp(row["board_generated_at"])):
            raise ValueError("Unbound source observation in the venue coverage ledger")
        observations.append((name, row))
    latest = {}
    for name, row in sorted(observations, key=lambda item: timestamp(item[1]["inspected_at"])):
        latest[row["origin"]] = name, row
    for name, row in sorted(latest.values()):
        for venue, count in row["board_terms"].items():
            add("additional_capture", name, dict(season=row["season"], week=row["week"], venue=venue,
                source_records=count, generated_at=row["board_generated_at"], observed_at=row["inspected_at"],
                status="Venue reported on the original producer board"))
        add("additional_capture", name, dict(season=row["season"], week=row["week"], venue="PrizePicks",
            eligible=row["observed_statistical_offers"], generated_at=row["board_generated_at"],
            observed_at=row["inspected_at"], qualified_venue_terms=row["qualified_prizepicks_offers"], status=row["status"]))
    collect(read, add)
    defaults = {"additional_amendment": {"stage":"Probability sensitivity","category":"all","frame":"weekly-standard"},
                "additional_recovered_selection": {"frame":"weekly-standard", "category":"all",
                    "variant":"standard", "period":"all", "comparison":"complete-policy"},
                "additional_recovered_probability": {"frame":"weekly-standard", "category":"all",
                    "variant":"standard", "side":"both"},
                "additional_lines": {"source_scope": "Later official editorial reads"},
                "additional_products": {"position": "RB", "target": "first_five"},
                "additional_style": {"target": "neutral_dropback_share"},
                "additional_team_errors": {"target": "neutral_dropback_share"}}
    return write_study_pack(out, data, references, TABLES, defaults, [], {}, "section81a",
                            "PrizePicks source qualification, credited targets and playcalling departures",
                            set(TABLES), DISPLAY)


def build(reports=ROOT / "reports/section81a", out=ROOT / "site/data/section81a"):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".section81a-", dir=out.parent) as folder:
        stage = Path(folder)
        index = make_pack(reports, stage / "pack")
        safe_repo_update([(stage / "pack", out)], stage)
    return index


if __name__ == "__main__":
    for dataset in build()["datasets"]:
        print(f"{dataset['id']} {dataset['rows']:,} aggregate rows")

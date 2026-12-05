"""Build the offer-coverage, source-qualified selection and prospective research tables."""

from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from .rs_refresh import safe_repo_update
from .s77_site import ROOT, interval, selected, source, write_study_pack

TABLES = {
    "archive_coverage": (
        "Recovered offer coverage",
        "Each row counts one source, season, week, platform, category and game period. One observation is one timestamped version. Distinct terms can share a player outcome. Total market size is unknown.",
    ),
    "archive_contracts": (
        "NFL market qualification",
        "Read the statistical definition, original offer status and native settlement separately. Coverage varies by position, source, period and scoring edition.",
    ),
    "archive_scores": (
        "Probability and numerical error",
        "Compare methods within one archive, board and forecast horizon. Binary Brier uses a single More label. Numerical errors retain the units of the category. Historical replays use later-recovered offers.",
    ),
    "archive_selections": (
        "First-six More and Less",
        "Fixed-side methods rank the same pool. Complete policies choose a side and order. Each requested slot remains in the denominator. October uses individual game boards with an observed Over side only.",
    ),
    "archive_effects": (
        "Matched comparisons and uncertainty",
        "Differences compare the challenger with the stated reference on matched cases. Negative Brier differences favor the challenger. Whole-game and whole-week intervals preserve shared observations. The three registered DraftKings primary comparisons use familywise adjustment.",
    ),
    "archive_forward": (
        "Pregame evidence and grades",
        "Each issue keeps its original source, clock and event population. Statistical targets on a partially specified display have a separate scope from venue-qualified selections.",
    ),
    "archive_sports": (
        "Other sports and period-specific evidence",
        "Each sport and period has its own coverage, timing, participation and settlement rules. These records describe source qualification.",
    ),
}
FIELDS = """season week period archive venue category role frame side comparison method mask
raw_rows observations distinct_terms athletes games history_weeks supported_sides stage eligible issued graded known
unknown dnp push losses wins requested filled unfilled decided_accuracy correct_per_slot completely_graded all_hit
athlete_games statistical_events binary_graded binary_brier binary_auc mean_more observed_more mae rmse bias log_loss
reference challenger matched challenger_brier reference_brier delta game_low game_high week_low week_high
market_evidence contract next_evidence sport status witnessed_weeks source_labeled_rows targets evidence_class""".split()


def public_row(row):
    result = selected(
        row,
        *[f for f in FIELDS if not (f == "log_loss" and isinstance(row.get(f), dict))],
    )
    for field in ("game", "week"):
        interval(result, row.get(field + "_interval"), field + "_low", field + "_high")
    if isinstance(row.get("weeks"), list):
        result["history_weeks"] = ", ".join(str(w) for w in sorted(set(row["weeks"])))
    return result


def make_pack(reports, out):
    data = defaultdict(list)
    refs = {}

    def load(name):
        value, refs[name] = source(reports, name, section="section82")
        return value

    def add(table, src, row):
        data[table].append(dict(public_row(row), source_report=src))

    a = "propline.json"
    for r in load(a)["coverage_matrix"]:
        add(
            "archive_coverage",
            a,
            dict(
                r,
                archive="PropLine",
                venue=r["platform"],
                observations=r.get("unique_timed_observations", 0),
                distinct_terms=r.get("unsided_terms", 0),
            ),
        )
    a = "sources-gap.json"
    for r in load(a)["matrix"]:
        add(
            "archive_coverage",
            a,
            dict(
                r, archive="The Odds Gap", venue=r["book"], supported_sides="Over / Yes"
            ),
        )
    a = "sources-scorer-supplement.json"
    for r in load(a)["coverage"]:
        add(
            "archive_coverage",
            a,
            dict(
                archive="The Odds Gap, identity supplement",
                season=2026,
                week=r["week"],
                venue=r["book"],
                category="anytime_td",
                period="full-game statistical",
                observations=r["versions"],
                supported_sides="Yes",
                stage="Additional qualified quote; settlement and model grading unavailable",
            ),
        )
    a = "sources-publisher.json"
    for r in load(a)["coverage"]:
        add(
            "archive_coverage",
            a,
            dict(
                archive="Independent PrizePicks publisher",
                season=2026,
                week=r.get("week"),
                venue="PrizePicks source display",
                category=r["market"],
                role=r["position"],
                period=r["period"] or "Unverified",
                observations=r["numeric"],
                raw_rows=r["rows"],
                games=r["distinct_games"],
                stage=r["display"],
                supported_sides="Unverified",
            ),
        )
    a = "sources-editorial.json"
    editorial = load(a)
    for name, count in editorial["per_market"].items():
        add(
            "archive_coverage",
            a,
            dict(
                archive="Official PrizePicks editorial",
                season=2026,
                week=13,
                venue="PrizePicks source display",
                category=name,
                period="Native period unverified",
                observations=count,
                stage="First-party pregame article",
                supported_sides="Term-specific side unverified",
            ),
        )
    a = "prior-coverage.json"
    for row in load(a)["rows"]:
        add("archive_coverage", a, row)
    a = "market-contracts.json"
    for r in load(a)["contracts"]:
        add("archive_contracts", a, r)
    for src, archive in (
        ("eval-probability.json", "PropLine"),
        ("eval-selection.json", "PropLine"),
        ("eval-coverage.json", "PropLine"),
        ("eval-october.json", "The Odds Gap"),
    ):
        j = load(src)
        for group in (
            "probability",
            "points",
            "selection",
            "brier_pairs",
            "cross_book",
            "selection_pairs",
        ):
            for r in j.get(group, []):
                row = dict(
                    r,
                    archive=archive,
                    venue=r.get("book", "All matched books"),
                    frame=r.get("frame", "game-K30 Over-only"),
                    side=r.get("side", "over" if archive == "The Odds Gap" else "both"),
                    category=r.get("category", "all"),
                )
                if isinstance(row.get("log_loss"), dict):
                    row["log_loss"] = row["log_loss"]["value"]
                if group in ("probability", "points"):
                    row["stage"] = (
                        "Binary probability"
                        if group == "probability"
                        else "Numerical forecast"
                    )
                    table = "archive_scores"
                elif group == "selection":
                    table = "archive_selections"
                else:
                    table = "archive_effects"
                    row["stage"] = (
                        "Wins per requested slot"
                        if group == "selection_pairs"
                        else "Binary Brier"
                    )
                add(table, src, row)
    src = "sources-prior-results.json"
    prior = load(src)
    for r in prior["measures"]:
        add(
            "archive_scores",
            src,
            dict(
                r,
                archive="EndzoneAPI",
                season=2025,
                stage="Point and probability",
                frame="source snapshot",
                venue=r["book"],
                binary_brier=r["brier"],
                binary_auc=r["auc"],
                log_loss=r["ln_loss"],
            ),
        )
        if r["category"] != "all" and r["method"] == "book-paired-price":
            add(
                "archive_coverage",
                src,
                dict(
                    archive="EndzoneAPI",
                    season=2025,
                    week=r["week"],
                    venue=r["book"],
                    category=r["category"],
                    period="full-game statistical",
                    distinct_terms=r["eligible"],
                    athletes=r["athletes"],
                    games=r["games"],
                    supported_sides="More and Less",
                ),
            )
    for r in prior["lists"]:
        add(
            "archive_selections",
            src,
            dict(
                r,
                archive="EndzoneAPI",
                season=2025,
                frame="source snapshot",
                category="all",
                venue=r["book"],
                mask="full",
                comparison=r["policy"],
                correct_per_slot=r["wins_per_requested"],
                wins=r.get("wins", 0),
                losses=r.get("losses", 0),
            ),
        )
    for r in prior["paired_brier"]:
        add(
            "archive_effects",
            src,
            dict(
                r,
                archive="EndzoneAPI",
                season=2025,
                frame="source snapshot",
                stage="Binary Brier",
                venue=r["book"],
                challenger=r["a"],
                reference=r["b"],
                delta=r["difference"],
                matched=r["paired"],
            ),
        )
    src = "editorial-shadow-commitment.json"
    editorial_issue = load(src)
    add(
        "archive_forward",
        src,
        dict(
            season=2026,
            week=13,
            method=editorial_issue["id"],
            stage="Witnessed statistical forecast",
            eligible=editorial_issue["source_terms"],
            targets=editorial_issue["forecast_terms"],
            issued=editorial_issue["model_term_forecasts"],
            games=editorial_issue["supported_games"],
            requested=editorial_issue["venue_selection_slots"],
            status="Official editorial thresholds. Three anytime-TD abstentions. Native selection and settlement remain unverified.",
        ),
    )
    src = "editorial-grade.json"
    grade = load(src)
    add(
        "archive_forward",
        src,
        dict(
            season=2026,
            week=13,
            method="First-party editorial statistical forecasts",
            stage="Terminal readback",
            targets=grade["original_terms"],
            graded=grade["graded_model_case_laws"],
            requested=0,
            status="Authenticated independent finals; frozen statistical rankings are owner-private.",
        ),
    )
    src = "publisher-grade.json"
    grade = load(src)
    add(
        "archive_forward",
        src,
        dict(
            season=2026,
            week=13,
            method="Pregame publisher statistical shadow",
            stage="Terminal readback",
            targets=grade["eligible_statistical_targets"],
            graded=grade["decided_yardage_or_defined_maxima"],
            requested=grade["venue_selections"],
            status="Owner-private append-only grade on the independent outcome source",
        ),
    )
    src = "operations.json"
    forward = load(src)["forward"]
    for method, info in forward["confirmation_census"]["sections"].items():
        add(
            "archive_forward",
            src,
            dict(
                season=2026,
                week=14,
                method=method,
                issued=info["issues"],
                requested=info["requested_slots"],
                graded=info["graded_decisions"],
                witnessed_weeks=info["witnessed_weeks"],
                status="Requested Week 14; source returned Week 13",
            ),
        )
    src = "publisher-issue-commitment.json"
    j = load(src)
    add(
        "archive_forward",
        src,
        dict(
            season=j["season"],
            week=j["week"],
            method=j["registration"],
            athletes=j["athletes"],
            games=j["games"],
            targets=j["statistical_targets"],
            issued=j["model_target_forecasts"],
            requested=j["venue_selection_slots"],
            status=j["status"],
        ),
    )
    src = "sports-inventory.json"
    for r in load(src)["sport_periods"]:
        add("archive_sports", src, r)
    defaults = {
        "archive_scores": {
            "archive": "PropLine",
            "venue": "draftkings_us",
            "frame": "weekly-standard",
            "category": "all",
            "mask": "full",
            "stage": "Binary probability",
        },
        "archive_selections": {
            "archive": "PropLine",
            "venue": "draftkings_us",
            "category": "all",
            "mask": "full",
            "comparison": "complete-policy",
        },
        "archive_effects": {
            "archive": "PropLine",
            "venue": "draftkings_us",
            "category": "all",
            "frame": "weekly-standard",
            "mask": "full",
        },
    }
    for table in defaults:
        book = next(
            (
                r["venue"]
                for r in data[table]
                if r.get("venue", "").lower().replace("_", "").startswith("draftkings")
            ),
            None,
        )
        if book:
            defaults[table]["venue"] = book
    labels = dict(
        history_weeks="Evaluation weeks",
        distinct_terms="Distinct terms",
        observations="Timed observations",
        correct_per_slot="Wins per requested slot",
        challenger_brier="Challenger Brier",
        reference_brier="Reference Brier",
        binary_graded="Binary decisions",
        game_low="Game interval low",
        game_high="Game interval high",
        week_low="Week interval low",
        week_high="Week interval high",
    )
    return write_study_pack(
        out,
        data,
        refs,
        TABLES,
        defaults,
        [],
        {},
        "section82",
        "Timestamped historical markets and prospective statistical evidence",
        set(TABLES),
        labels,
    )


def build(reports=ROOT / "reports/section82", out=ROOT / "site/data/section82"):
    with TemporaryDirectory(dir=out.parent) as folder:
        stage = Path(folder)
        result = make_pack(reports, stage / "pack")
        safe_repo_update([(stage / "pack", out)], stage)
    return result


if __name__ == "__main__":
    for dataset in build()["datasets"]:
        print(dataset["id"], dataset["rows"], "aggregate rows")

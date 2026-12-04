"""Publish Section 78 historical and prospective evidence on the history-length page."""

import argparse
from collections import defaultdict
from pathlib import Path
import tempfile

from .rs_refresh import safe_repo_update
from .s77_site import HISTORICAL, LABELS, ROOT, interval, selected, source, write_study_pack


TABLES = {
    "history_interactions": ("Player and defensive history matrix", "Choose the board, statistical category and window unit. Each cell uses a strict pair of earlier windows. The scored count can change with the history requirement. Use paired comparisons for conclusions about accuracy."),
    "history_matchups": ("Production and allowance bands by window", "Players and defenses are ranked within their position and category before the game. Greater interception allowance means more interceptions. Counts describe exact-line statistical results among comparable observations."),
    "history_grid_contrasts": ("Window lengths on identical offers", "Candidate minus reference on the same offers. Negative Brier and error differences favor the candidate. Both NFL-game and week-block intervals retain within-block dependence."),
    "history_axes": ("Adjacent and reversed player–defense windows", "Both methods are scored on the exact same offers. Reversing unequal windows tests whether longer player or defensive history mattered. Exploratory contrasts retain their own category and case count."),
    "history_components": ("Player and defensive evidence separately", "Player-only and defense-only controls expose contributing player credits, NFL game blocks and effective sample size. Each window has its own eligibility and forecast coverage."),
    "history_stability": ("Window length by earlier workload stability", "Earlier snap changes define the study strata. Matched Brier differences compare fixed windows with all earlier history within the same group."),
    "history_mixtures": ("Player and defensive mixture weights", "Each fixed weight combines qualified earlier evidence. A probability and a numerical forecast have separate scoring populations. Compare a single category, origin and eligibility mask. The source-multiplier mask requires both displayed side multipliers. Original book update clocks and venue settlement are unverified."),
    "history_mixture_contrasts": ("Fixed mixtures on matched offers", "Each row compares two sources on the same cases. The interval, multiplicity family and score convention apply to that single contrast."),
    "history_top_picks": ("Top Picks by side and weekly capacity", "Top 1, 3, 6, 10, 12 and 20 retain source order and empty slots. Statistical DNP and unresolved outcomes stay separate. Compare the same mask, side, capacity and target weeks."),
    "history_confidence": ("Confidence, accuracy and coverage", "Compare the mean predicted side probability with the observed fraction of decided selections that hit. Small player and game samples limit the interpretation of extreme confidence."),
    "history_portfolios": ("Portfolio all-hit outcomes", "Repeated winning entries, distinct successful tickets, dependence on the same athlete and unfilled capacity have different denominators. These are statistical outcomes."),
    "history_seasons": ("Previous seasons and current-season history", "Past performance is grouped by evaluation season, category, source history and method. Historical statistical targets have separate populations from original external offers."),
    "history_prior_contrasts": ("Prior-season information on common cases", "A matched comparison retains each player's statistical category, season and target definition. Both historical sources and role changes affect earlier evidence."),
    "history_football_grid": ("Expanded statistical targets by history length", "Compare earlier player and defense windows using prespecified football targets. Scoring populations retain the target-specific appearance, reach-five and playing-period requirements."),
    "history_future_grid": ("Pregame availability across window combinations", "Each row counts issued Week 13 statistical forecasts with sufficient earlier player, same-position defense and earlier-workload-comparable defense evidence. A zero denotes an unsupported arm. Future grades require authenticated finals."),
    "history_contracts": ("Category and source qualifications", "Every category retains its own scoring and timing requirements, including exact inherited chart-PPR and anytime touchdown."),
    "history_confirmation": ("Prospectively witnessed selections and grades", "Issue time, coverage, original order and independent final statistics belong to each distinct pregame issue. Unplayed games remain pending."),
}
FIELDS = """
season week category period archive clock player_window defense_window method reference mask side capacity
group objective policy portfolio schedule ticket_size status history_seasons weighting role_group cohort model
eligible available supported issued known scored matched abstentions selected unfilled wins losses pushes unknown dnp
players games weeks coverage observed_hit mae rmse bias binary_brier multiclass_brier log_loss zero_mass
mean_confidence confidence_bin player_weight defense_weight comparison metric value reference_value difference
ci_low ci_high week_ci_low week_ci_high game_lo game_hi family_game_low family_game_high family_week_low family_week_high
position actual_over actual_under player_band defense_band player_wins defense_wins mixed_wins provider_wins
all_hit_weeks all_graded_weeks all_filled_weeks tickets_won tickets_lost tickets_unresolved entries
baseline_brier delta_brier reason conclusion issued_at source_revision observed_at distinct_players abstained
all_hit distinct_hit_tickets log_loss_state points_scored probabilities_scored known_with_forecast known_without_forecast
binary_n outcome_coverage eligible_unknown eligible_dnp wins_per_slot wins_per_eligible full_weeks fully_graded_weeks
over_wins under_wins over_losses under_losses over_issued under_issued evaluation_weeks interval_type
eligible_games eligible_players mean_player_effective_games mean_defense_effective_games mean_effective_games mean_effective_n
mean_known_credits mean_game_blocks mean_eligible_credits neutral_binary_brier known_without_offensive_use
n_all n_player n_provider delta_brier_all delta_brier_player delta_mae_provider matched_provider_mae matched_all_brier
gate directions unresolved_issued evidence window lower upper calibration_gap distinct_winning_memberships
eligible_exact_offers qualified_settlements credited_events actual_zero first_kickoff issue_hash ordered_hash
witness_commit witnessed_at unavailable weeks_observed denom_policy full unknowns membership_sha256
player_decided defense_decided mixed_decided provider_decided matched_personal_over matched_comparable_over matched_mixed_over
matched_provider_over same_role_decided same_role_wins production_mean_decided production_mean_wins agreement_decided agreement_wins
dispersion_decided dispersion_wins baseline_player_window baseline_defense_window candidate_brier candidate_mae baseline_mae delta_mae
total_finals qualified_finals player_available defense_available comparable_available common_same_role unfilled_entries

 weeks_with_a_hit known_outcomes over under supported_over supported_under
""".split()
ALIASES = {
    "target":"category", "edition":"archive", "frame":"cohort", "available_forecasts":"available",
    "forecast_available":"available", "graded":"scored", "decided_accuracy":"observed_hit",
    "accuracy":"observed_hit", "hit_rate":"observed_hit", "brier_binary":"binary_brier",
    "brier":"binary_brier", "natural_log_loss":"log_loss", "brier_multiclass_sum":"multiclass_brier",
    "multiclass_sum_brier":"multiclass_brier", "scored_games":"games", "scored_players":"players", "scored_weeks":"weeks",
    "hits":"wins", "issued_directions":"issued", "forecast_coverage":"coverage", "missing":"reason",
    "paired":"matched", "baseline":"reference", "bin":"confidence_bin", "impossible":"zero_mass",
}
FACETS = {
    "history_interactions":["archive","clock","category"],
    "history_axes":["archive","clock","category"], "history_matchups":["archive","clock","category"], "history_top_picks":["side","capacity"],
    "history_football_grid":["category","clock"], "history_grid_contrasts":["category"],
    "history_mixtures":["category"], "history_seasons":["cohort"],
}
LABEL = dict(LABELS, archive="Board edition", clock="History unit", player_window="Player window", defense_window="Defense window", supported="Supported forecasts", known="Known outcomes", scored="Scored observations", observed_hit="Decided accuracy", player_weight="Player weight", defense_weight="Defense weight", binary_brier="Binary Over Brier", multiclass_brier="Over/Under/push Brier (sum)", log_loss="Natural-log loss", zero_mass="Zero mass on realized outcome", week_ci_low="Week interval low", week_ci_high="Week interval high", ci_low="Game interval low", ci_high="Game interval high")
DEFAULTS = {
    "history_future_grid":{"category":"ALL","clock":"calendar"},
    "history_axes":{"category":"rec","archive":"original_preslate","clock":"calendar"},
    "history_stability":{"category":"rec","archive":"original_preslate","clock":"calendar"},
    "history_confirmation":{"objective":"Statistical grades","category":"all"},
    "history_interactions":{"category":"rec", "clock":"calendar","archive":"original_preslate"},
    "history_matchups":{"category":"rec", "clock":"calendar","archive":"original_preslate","player_window":"all","defense_window":"all"},
    "history_grid_contrasts":{"category":"rec"},
    "history_mixtures":{"category":"rec"}, "history_top_picks":{"category":"all","side":"under","capacity":6},
    "history_mixture_contrasts":{"category":"rec"}, "history_confidence":{"category":"all"},
    "history_football_grid":{"season":2026}, "history_seasons":{"season":2026,"category":"rec"},
    "history_prior_contrasts":{"season":2026,"category":"rec"},
}


def projection(raw):
    """Project only named aggregate fields; retain zeros and omit absent estimates."""
    raw = dict(raw)
    if isinstance(raw.get("scored_weeks"), list):
        raw["evaluation_weeks"] = ", ".join(map(str, raw["scored_weeks"]))
        raw["scored_weeks"] = len(raw["scored_weeks"])
    if isinstance(raw.get("weeks"), list):
        raw["evaluation_weeks"] = ", ".join(map(str, raw["weeks"]))
        raw["weeks"] = len(raw["weeks"])
    if isinstance(raw.get("evaluation_weeks"), list):
        raw["evaluation_weeks"] = ", ".join(map(str, raw["evaluation_weeks"]))
    result = selected(raw, *FIELDS)
    for key, dest in ALIASES.items():
        if dest not in result and key in raw and raw[key] is not None:
            result[dest] = selected(raw, key)[key]
    if result.get("week") == 0:
        result.pop("week")
    return result


def comparison(raw):
    result = projection(raw)
    for field, low, high in (
        ("game_interval", "ci_low", "ci_high"), ("week_interval", "week_ci_low", "week_ci_high"),
        ("game_95", "ci_low", "ci_high"), ("week_95", "week_ci_low", "week_ci_high"),
        ("game_family95", "family_game_low", "family_game_high"), ("week_family95", "family_week_low", "family_week_high"),
        ("adjusted_game_interval", "family_game_low", "family_game_high"),
        ("adjusted_week_interval", "family_week_low", "family_week_high"),
    ):
        interval(result, raw.get(field), low, high)
    return result


def make_pack(readme, out, releases=None):
    from .s78_site_rows import extract
    records, sources = defaultdict(list), {}
    expected = {}

    def read(name):
        if name.startswith("releases/section78/forward/"):
            if releases is None:
                raise ValueError("No registered grade directory supplied")
            relative = Path(name).relative_to("releases/section78/forward")
            if ".." in relative.parts:
                raise ValueError("Invalid release reference")
            data, meta = source(releases/relative.parent, relative.name, section="section78")
            meta.update(name=name, download_url=meta["download_url"].split("/reports/section78/")[0]+"/"+name)
        else:
            data, meta = source(readme, name, section="section78")
        if name=="forward-grid-issue.json":
            expected["forward-grid-support.ndjson.gz"]=data["support_sha256"]
        if name in expected and meta["sha256"]!=expected[name]:
            raise ValueError("Prospective window support differs from original committed bytes")
        if name in {"forward-witness.json","transport-witness.json","carryover-witness.json","forward-grid-witness.json"}:
            issue_name=Path(data["path"]).name
            if issue_name not in sources or sources[issue_name]["sha256"] != data["public_sha256"]:
                raise ValueError("Git-witnessed issue bytes differ from the report being published")
        sources[name] = meta
        return data

    def emit(table, name, row):
        if name not in sources or table not in TABLES:
            raise ValueError("Unbound report or table")
        if set(row) - set(FIELDS):
            raise ValueError(f"Unexpected aggregate field in {table}: {set(row)-set(FIELDS)}")
        clean = selected(row, *FIELDS)
        clean.setdefault("status", HISTORICAL)
        clean["source_report"] = name
        records[table].append(clean)

    extract(read, emit)
    if releases is not None and releases.is_dir():
        from .s78_site_rows import ongoing_editions
        ongoing_editions(releases, read, emit)
    if any(not records[table] for table in TABLES):
        raise ValueError(f"Missing completed research table: {[t for t in TABLES if not records[t]]}")
    # A default binds only to a real single combination in the released edition.
    defaults = {}
    for table, filters in DEFAULTS.items():
        if any(all(str(row.get(k)) == str(v) for k,v in filters.items()) for row in records[table]):
            defaults[table] = filters
        else:
            raise ValueError(f"Default selection has zero rows in {table}: {filters}")
    return write_study_pack(out, records, sources, TABLES, defaults, [], FACETS, "section78",
                            "Section 78 registered historical and prospective studies",
                            {"history_contracts","history_confirmation","history_future_grid"}, LABEL)


def build(reports=ROOT/"reports/section78", out=ROOT/"site/data/section78", releases=ROOT/"releases/section78/forward"):
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".history-windows-") as folder:
        stage = Path(folder)
        result = make_pack(reports, stage / "pack", releases)
        safe_repo_update([(stage / "pack", out)], stage)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=ROOT/"reports/section78")
    parser.add_argument("--out", type=Path, default=ROOT/"site/data/section78")
    parser.add_argument("--releases", type=Path, default=ROOT/"releases/section78/forward")
    args = parser.parse_args()
    for ds in build(args.reports, args.out, args.releases)["datasets"]:
        print(ds["id"], ds["rows"], len(ds["partitions"]))


if __name__ == "__main__":
    main()

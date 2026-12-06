"""Publish Section 83 aggregate comparisons through the existing research site writer."""

from pathlib import Path
from tempfile import TemporaryDirectory

from .rs_refresh import safe_repo_update
from .s77_site import ROOT, source, write_study_pack

# Each source is an allowlisted aggregate projection. Case bodies and quotes stay private.
TABLES = {
    "future_board": (
        "Pregame offers and original grades",
        "Each row describes one source, study and decision time. Requested slots belong to that study. Overlapping forecast issues may cover the same athletes and games.",
    ),
    "maximum_probability": (
        "Longest-play probabilities at observed lines",
        "October sportsbook Overs, conditional on a qualifying credited play. Brier scores weight each athlete–game–stat event equally. The support filter distinguishes original laws from forecasts using a fallback.",
    ),
    "maximum_ranking": (
        "First-six longest-play Overs",
        "Each book and game has its own pregame decision time. Fixed-side lists reorder a common Over pool. Complete policies choose which Overs to issue. Six slots are requested per eligible list.",
    ),
    "maximum_effects": (
        "Longest-play comparisons on matched offers",
        "Compare the same targets and thresholds. A negative Brier difference favors the challenger. Game- and week-block intervals retain dependence among repeated offers.",
    ),
    "punt_errors": (
        "Team punt forecast errors",
        "One observation is a team’s credited full-game punts. Forecasts use only earlier regular-season weeks. Mean absolute error is measured in punts per team game.",
    ),
    "punt_effects": (
        "Opponent information in team punt forecasts",
        "The registered comparison holds the offense weight fixed and replaces the opposing defense’s history with the earlier league mean. The two seasons have separate results.",
    ),
    "punt_matchups": (
        "Punts by earlier offense and defense rank",
        "Bands use offensive EPA per play and defensive EPA allowed. The residual is observed punts minus the pregame offense/opponent forecast. Sample size and uncertainty accompany each cell.",
    ),
}
SOURCES = {
    "forward-site.json": {"forward": "future_board"},
    "max-site.json": {"scores": "maximum_probability", "selections": "maximum_ranking", "effects": "maximum_effects"},
    "punt-site.json": {"scores": "punt_errors", "effects": "punt_effects", "groups": "punt_matchups"},
}
LABELS = {
    "case_count": "Team games", "binary_brier": "Brier score", "binary_auc": "AUC",
    "mae": "MAE", "rmse": "RMSE", "bias": "Forecast minus actual", "delta": "Paired difference",
    "game_low": "Game interval low", "game_high": "Game interval high",
    "week_low": "Week interval low", "week_high": "Week interval high", "known": "Known outcomes",
    "correct_per_slot": "Confirmed wins / requested", "offensive_group": "Offense rank band",
    "defensive_group": "Defense rank band", "source_report": "Aggregate source",
}
# Only aggregates with documented meanings can appear in a public partition.
PUBLIC_FIELDS = set("""
    study venue status season week issued_at observation_utc method side eligible issued requested filled graded
    wins unknown games evidence role supported categories statistical_targets book category position mask stage
    matched events athletes binary_brier log_loss log_loss_infinite binary_auc mae rmse bias
    maximum_fallback_terms predicted_over observed_over forecast_coverage outcome_coverage zero_mass_failures
    boards decided decided_accuracy push losses dnp unfilled all_hit all_six completely_graded completely_filled
    wins_per_slot correct_per_slot confidence challenger challenger_loss reference reference_loss delta
    endpoint multiple net_wins common_members challenger_exclusive reference_exclusive known cases weeks
    game_low game_high week_low week_high metric estimate primary family_size ungraded abstentions
    offensive_group defensive_group sample mean_actual offense_defense_mixture residual
    own_drives_per_prior_game own_prior_punt_ending_rate forced_drives_per_prior_game forced_prior_punt_ending_rate
    registration witnesses source_week observed_terms supported_sides source_games settled pending original_issues
    newly_known qualified confirmation_weeks evidence_status
""".split())


def public_row(row):
    out = {k: v for k, v in row.items() if k in PUBLIC_FIELDS and not isinstance(v, (list, dict))}
    if isinstance(row.get("weeks"), list):
        if any(type(w) is not int or not 1 <= w <= 18 for w in row["weeks"]):
            raise ValueError("Invalid evaluation weeks")
        out["weeks"] = ", ".join(map(str, row["weeks"]))
    for key, prefix in (("game_interval", "game"), ("week_interval", "week"),
                        ("confirmed_win_bounds", "wins"), ("net_win_bounds", "net_wins")):
        if row.get(key) is not None:
            low, high = row[key]
            out[prefix + "_low"], out[prefix + "_high"] = low, high
    if out.get("log_loss_infinite"):
        out["log_loss"] = "Infinity"
    return out


def make_pack(reports, out):
    datasets, references = {}, {}
    for name, groups in SOURCES.items():
        document, references[name] = source(reports, name, section="section83")
        for group, dataset in groups.items():
            rows = document[group]
            if not rows:
                raise ValueError(f"Missing aggregate evidence for {dataset}")
            values = []
            for row in rows:
                values.append(dict(public_row(row), source_report=name))
            datasets[dataset] = values
    return write_study_pack(out, datasets, references, TABLES, {}, [], {}, "section83",
                            "Prospective offers and fixed maximum and punt comparisons",
                            {"future_board"}, LABELS)


def build(reports=ROOT / "reports/section83", out=ROOT / "site/data/section83"):
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as folder:
        stage = Path(folder)
        result = make_pack(reports, stage / "pack")
        safe_repo_update([(stage / "pack", out)], stage)
    return result


if __name__ == "__main__":
    for dataset in build()["datasets"]:
        print(dataset["id"], dataset["rows"], "aggregate rows")

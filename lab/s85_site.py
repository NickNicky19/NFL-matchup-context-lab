"""Publish the Week 13 closeout from reviewed aggregate reports."""
from pathlib import Path
from tempfile import TemporaryDirectory

from .rs_refresh import safe_repo_update
from .s77_site import ROOT, selected, source, write_study_pack

REPORTS = {
    "website_closeout": ("web-site.json", "Website editions and experimental arms", "Use the edition, original side, stage and requested capacity to interpret the record."),
    "sleeper_closeout": ("grade-site.json", "Lab frozen issues and first-six results", "Original offers and lists share games. Use the grade edition to distinguish the registered source and the supplemental statistical readback."),
    "issued_arms": ("selection-reconciliation.json", "Frozen Lab opponent-adjustment arms", "Compare the original no, half and full adjustment on the same December 2 board. Numerical labels and statistical inactivity use the final official readback."),
    "game_closeout": ("games-site.json", "Weekly game forecasts and market controls", "A winner direction scores a saved game probability. Spread and total records count only selected leans."),
    "punts_closeout": ("punt-site.json", "Team punts and named-punter observations", "Errors use official team punt credits. Card counts describe individual credit relative to the displayed term."),
    "issue_closeout": ("forward-site.json", "Prospective issuance and witnesses", "Each witness covers the listed methods and origin. Read the next action for incomplete or missed issues."),
}
FIELDS = """
week season edition method study stage phase side category comparison mask mode period status
eligible opportunities supported eligible_events issued filled requested decided wins losses dnp
unknown pending unavailable unfilled zero verified_zeros abstentions push pushes equal above below
cases games athletes weeks athlete_game_stats accuracy decided_accuracy correct_per_slot wins_per_slot
mae rmse bias binary_brier brier log_loss calibration auc mean_actual mean_expected mean_probability
observed_rate all_hit completely_graded qualification source witness reason origin next_action
forecast_provenance line_provenance favorite_wins favorite_losses market_brier neutral_brier
scope issue_provenance board_games hit_rate market_direction_pairs market_favorite_wins
tie abstain excluded_final excluded_late excluded_missing_forecast capacity_contract unique_weeks
capacity coverage_offers point_eligible point_issued point_known wins_per_requested zero_snaps did_not_play
comparator common confirmed_wins_per_requested forecast_coverage numerical_zeros other_side outcome_coverage
selected side_eligible unique_athlete_game_stats unique_athletes unique_games unknown_credit_or_participation zero_offense
""".split()


def build(reports=ROOT / "reports/section85", out=ROOT / "site/data/section85"):
    datasets, bindings, tables = {}, {}, {}
    for key, (filename, title, description) in REPORTS.items():
        rows, bindings[filename] = source(reports, filename, section="section85")
        if key == "issued_arms":
            rows = rows["lists"]
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"Missing aggregate rows in {filename}")
        period = {"season": 2026}
        if key in ("website_closeout", "punts_closeout"):
            period["week"] = 13
        datasets[key] = [period | selected(row, *FIELDS) | {"source_report": filename} for row in rows]
        tables[key] = title, description
    from .s86_site import extend
    extend(Path(reports).parent / "section86", datasets, bindings, tables)
    defaults = {"grade_editions":{"arm":"original"}, "frozen_windows":{"category":"ALL"},
                "frozen_metrics":{"study":"Section 84","edition":"native"},
                "frozen_outcomes":{"edition":"supplemental","study":"Section 84"}}
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as folder:
        stage = Path(folder)
        result = write_study_pack(stage / "pack", datasets, bindings, tables, defaults, [], {},
                                  "section85", "Week 13 and Week 14 statistical grades", set(tables))
        safe_repo_update([(stage / "pack", out)], stage)
    return result


if __name__ == "__main__":
    for dataset in build()["datasets"]:
        print(dataset["id"], dataset["rows"], "aggregate rows")

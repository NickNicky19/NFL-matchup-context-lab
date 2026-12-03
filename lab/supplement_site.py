"""Display qualified aggregate comparisons from the independent rank, factor and label review."""

from pathlib import Path
import argparse
import json

from .environment_refresh import view
from .release import ROOT, encoded, validate_pack

URL = "https://github.com/NickNicky19/NFL-matchup-context-lab/tree/main/reports/audit3"


def publish(reports, destination):
    sensitivity = json.loads((reports / "selection-sensitivity.json").read_bytes())
    factors = json.loads((reports / "factor-support.json").read_bytes())
    arms = {r["arm"] for r in sensitivity["probabilities"]}
    if "1_cal" not in arms or "neutral" not in arms or "tactical" not in arms:
        raise ValueError("Saved probability comparisons are incomplete")
    datasets = []
    destination.mkdir(parents=True, exist_ok=True)

    def add(identifier, title, description, fields, records):
        keys = fields.split()
        rows = [{k: r[k] for k in keys if k in r} for r in records]
        if not rows:
            raise ValueError(f"Empty independent review table {identifier}")
        meta, body = view(identifier, title, description, URL, keys, rows, identifier + ".json", 2026)
        meta.update(denominator=description, status="Exposed research")
        (destination / (identifier + ".json")).write_bytes(body)
        datasets.append(meta)

    add(
        "classic_bounds",
        "How often Classic reaches a factor limit",
        "One Week 13 numerical target. Upper and lower count issued factors of 1.250 and 0.750. Unsupported neutrality uses zero qualifying peers. Repeated players in a game can contribute multiple observations.",
        "category targets upper lower above_neutral below_neutral unsupported_neutral evidence_supported_neutral median_player_game_n median_distinct_games clipped_rows_staying_at_bound_after_omitting_any_matched_game",
        [dict(data, category=k) for k, data in sorted(factors["target_by_category"].items())],
    )
    add(
        "factor_size_errors",
        "Did larger historical factors improve point forecasts?",
        "W6–12 saved factor versions on matched later statistical grades. Each forecast can be closer under full strength or raw, or tie. The interval is the pointwise 95% game-cluster interval for the difference in closer proportions.",
        "group eligible forecasts graded missing statistical_dnp games players raw_closer full_closer equal_absolute_error low high",
        [
            dict(
                data,
                group=k,
                low=data["game_cluster_95_pointwise"][0],
                high=data["game_cluster_95_pointwise"][1],
            )
            for k, data in factors["historical_by_band"].items()
        ],
    )
    add(
        "corrected_probability_scores",
        "Frozen probabilities against original and revised outcomes",
        "W9–12 half-point statistical outcomes. Binary Brier scores the Over probability for known outcomes. Natural-log loss uses the assigned probability of the realized class. Cases, probability availability and matched scores have separate counts.",
        "view category arm eligible available abstained outcome_known scored coverage games weeks players unknown dnp push brier log_loss infinite_log_loss probability_bias correct decided",
        sensitivity["probabilities"],
    )
    add(
        "corrected_statistical_selections",
        "Ordered selections on original and corrected labels",
        "Original order and fixed capacity, graded on each named outcome edition. A DNP records statistical participation. Tickets win only when every selected leg wins with complete membership.",
        "view model side capacity week selected decided wins losses unknown dnp push unfilled games weeks tickets_won tickets_lost tickets_unresolved",
        sensitivity["selections"],
    )
    add(
        "corrected_confidence",
        "Confidence and coverage on revised statistical grades",
        "Six prespecified bins per side. Observed direction rate and game-cluster interval concern the matched known outcomes. Coverage includes the entire eligible population. These are development-exposed estimates.",
        "arm side low high available known availability_share mean_probability observed calibration_gap lower upper games weeks",
        sensitivity["reliability"],
    )
    (destination / "index.json").write_bytes(
        encoded(dict(schema_version=1, revision=factors["board_revision"], datasets=datasets))
    )
    validate_pack(destination / "index.json")
    return {d["id"]: d["row_count"] for d in datasets}


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--destination", type=Path, default=ROOT / "site/data/supplement")
    args.add_argument("--reports", type=Path, default=ROOT / "reports/audit3")
    print(json.dumps(publish(**vars(args.parse_args())), sort_keys=True))

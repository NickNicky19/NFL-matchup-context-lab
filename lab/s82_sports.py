"""Reproduce the Section 82 multi-sport source inventory without network access."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import json
from pathlib import Path


EDITION = "f37857bfdc67ac4e3ecb2851eb274aee7601057d"
PUBLISHER = "https://huggingface.co/datasets/propline/graded-player-props-sample"
MLB_PARTS = ["mlb_graded_props_14d_part1.csv.gz", "mlb_graded_props_14d_part2.csv.gz"]


def qualifying_point(text):
    try:
        point = Decimal(text)
    except InvalidOperation:
        return None
    return point if point.is_finite() else None


def pregame(clock, first_pitch):
    if not clock or not first_pitch:
        return None
    try:
        observed = datetime.fromisoformat(clock)
        start = datetime.fromisoformat(first_pitch)
        if observed.utcoffset() is None or start.utcoffset() is None or observed >= start:
            return None
        return observed
    except (ValueError, TypeError):
        return None


def summarize_mlb(root):
    files = []
    raw_by_book = Counter()
    raw_by_market = Counter()
    pp_by_market = Counter()
    side_ids = set()
    events = set()
    days = set()
    athletes = set()
    observations = set()
    pp_pairs = defaultdict(set)
    by_phase = Counter()
    rows_with_pp_multiplier = 0
    rows_missing_id = 0
    pp_events = set()
    pp_players = set()
    pp_versions = set()
    for name in MLB_PARTS:
        path = root / name
        rows = 0
        with gzip.open(path, "rt", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                rows += 1
                player = row["player_id"]
                event = row["event_id"]
                book = row["bookmaker"]
                market = row["market"]
                side = row["outcome_name"]
                variant = row["dfs_odds_type"]
                start = row["commence_time"]
                raw_by_book[book] += 1
                raw_by_market[market] += 1
                if row["outcome_id"]:
                    side_ids.add(row["outcome_id"])
                if event:
                    events.add(event)
                if player:
                    athletes.add(player)
                else:
                    rows_missing_id += 1
                if start:
                    days.add(start[:10])
                if book == "prizepicks":
                    pp_by_market[market] += 1
                    rows_with_pp_multiplier += bool(row["payout_multiplier"])
                for phase in ("opening", "closing"):
                    point = qualifying_point(row[f"{phase}_point"])
                    clock = pregame(row[f"{phase}_at"], start)
                    if not all((event, player, market, book, row["home_team"], row["away_team"])):
                        by_phase[phase + "_missing_identity"] += 1
                        continue
                    if not clock or point is None or side not in ("Over", "Under"):
                        by_phase[phase + "_missing_or_nonpregame_clock_threshold_or_side"] += 1
                        continue
                    key = (event, player, market, book, variant, point, clock)
                    observations.add((*key, side))
                    by_phase[phase + "_qualified"] += 1
                    if book == "prizepicks":
                        pp_events.add(event)
                        pp_players.add(player)
                        pp_versions.add((*key, side))
                        if variant == "standard":
                            pp_pairs[key].add(side)
        files.append({
            "name": name,
            "rows": rows,
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "url": f"{PUBLISHER}/resolve/{EDITION}/{name}",
        })
    return {
        "source": "PropLine MLB/NFL graded sample, CC BY 4.0; two MLB shards of one edition",
        "files": files,
        "raw_side_version_rows": sum(raw_by_book.values()),
        "raw_by_book": dict(sorted(raw_by_book.items())),
        "raw_by_market": dict(sorted(raw_by_market.items())),
        "events": len(events),
        "native_player_ids": len(athletes),
        "source_outcome_ids": len(side_ids),
        "raw_missing_player_id": rows_missing_id,
        "first_pitch_utc_date_first": min(days),
        "first_pitch_utc_date_last": max(days),
        "distinct_first_pitch_utc_dates": len(days),
        "phase_funnel": dict(sorted(by_phase.items())),
        "distinct_pregame_side_observations": len(observations),
        "prizepicks_raw_by_market": dict(sorted(pp_by_market.items())),
        "prizepicks_distinct_pregame_side_observations": len(pp_versions),
        "prizepicks_pregame_distinct_events": len(pp_events),
        "prizepicks_pregame_native_athletes": len(pp_players),
        "prizepicks_exact_clock_standard_pairs": sum(sides == {"Over", "Under"} for sides in pp_pairs.values()),
        "prizepicks_raw_rows_with_supplier_multiplier_field": rows_with_pp_multiplier,
        "native_entry_settlement_receipts": 0,
        "decision_horizon": "No weekly cutoff or executable board asserted. Observed opening/closing sides only.",
        "deduplication_key": ["supplier_event_id", "supplier_player_id", "market", "book", "variant", "point", "physical_observation_utc", "side"],
        "price_scope": "Opening and closing price fields belong to their own phase. Terminal displayed odds and supplier resolution do not authenticate fill, entry eligibility, payout, settlement or account-specific terms.",
    }


def build(root):
    facts = json.loads((root / "sports-evidence.json").read_text())
    return {"schema": "s82-sports-inventory-v1", "mlb": summarize_mlb(root), **facts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(build(args.evidence), sort_keys=True, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

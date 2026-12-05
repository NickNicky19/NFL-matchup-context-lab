"""Audit personal publisher displays separately from clock-qualified selection studies."""

from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import argparse

from .s77_windows import gz_records, digest
from .s82_publisher import encoded

CATEGORIES = {
    "Longest Reception": "longest_reception",
    "Longest Rush": "longest_rush",
    "Rush Attempts": "rush_att",
    "Rush Yards": "rush_yd",
    "Rush TDs": "rush_td",
    "Fantasy Score": "offensive_fantasy_score",
    "Anytime TDs": "anytime_td",
}
PRIOR = {
    "longest_reception": "longest_reception",
    "longest_rb_rush": "longest_rush",
    "offensive_fantasy_score": "offensive_fantasy_score",
}


def audit(rows, earlier, census, fantasy):
    counts = Counter()
    groups = {}
    old = {
        (r["entity"], r.get("game"), PRIOR[r["market"]], Fraction(r["threshold"]))
        for r in earlier
        if r["state"] == "historical_game_bound_clock_side_variant_unresolved"
        and r["market"] in PRIOR
    }
    keys = set()
    cases = []
    for r in rows:
        g = r["game"]
        cat = CATEGORIES[r["market"]]
        key = (r["player"], g["event"] if g else None, cat, Fraction(r["threshold"]))
        if key in keys:
            raise ValueError("Duplicate historical statistical term")
        keys.add(key)
        known = census.get(key[:2]) if g else None
        actual = None
        if known and (
            known["season"],
            known["week"],
            known["team"],
            known["opponent"],
            known["role"],
        ) == (2026, g["week"], g["team"], g["opponent"], "RB"):
            if cat == "offensive_fantasy_score":
                f = fantasy.get(key[:2])
                actual = f["score"] if f and not f["missing"] else None
            elif cat != "anytime_td":
                actual = known["full"].get(cat)
        source = Fraction(r["publisher_actual"])
        outcome = "unknown"
        if actual is not None:
            val = Fraction(str(actual))
            outcome = "over" if val > key[-1] else "under" if val < key[-1] else "push"
            counts[
                "supplier_value_agrees" if val == source else "supplier_value_differs"
            ] += 1
            counts[
                "supplier_direction_agrees"
                if outcome == r["publisher_statistical_direction"]
                else "supplier_direction_differs"
            ] += 1
        counts[outcome] += 1
        group = groups.setdefault(cat, Counter())
        group["displayed"] += 1
        group["already_examined" if key in old else "newly_examined"] += 1
        group[outcome] += 1
        cases.append(
            dict(
                case=r,
                category=cat,
                official_value=actual,
                statistical_grade=outcome,
                previously_examined=key in old,
            )
        )
    return cases, dict(
        aggregate=dict(counts),
        markets=[dict(category=k, **v) for k, v in sorted(groups.items())],
        known_market_size=None,
        historical_offer_clocks=0,
        selectable_sides_verified=0,
        venue_settled=0,
        decision_time_eligible=0,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--census", type=Path, required=True)
    p.add_argument("--fantasy", type=Path, required=True)
    p.add_argument("--prior", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    pins = {
        a.census: "65e5ab96ae38791528ad5f4d52ce31a3f526e60c5d14283bf83e37bfddd6cc38",
        a.prior: "3bc36d062d5dce9e64269328d5f831923f92f48d8749435e7ceb5027b5ecff2a",
        a.fantasy: "e8a516a3884126202e621e884100fc6ae2f2c995d21791ad7fe3e62772155ffd",
        a.folder
        / "history-projection.json": "22441561033d7ef58f274c55739a96ef287a56206500ff83af040d65094597e4",
    }
    if any(digest(path) != expected for path, expected in pins.items()):
        raise ValueError("Input differs from the qualified source edition")
    projected = json.loads((a.folder / "history-projection.json").read_bytes())
    census = {
        (r["player"], r["event"]): r
        for r in gz_records(a.census)
        if r.get("player") in projected["entities"]
    }
    fantasy = {
        (r["player"], r["game"]): r
        for r in gz_records(a.fantasy)
        if r["product"] == "offense" and r["player"] in projected["entities"]
    }
    cases, summary = audit(
        projected["records"], json.loads(a.prior.read_bytes())["rows"], census, fantasy
    )
    a.output.mkdir(parents=True, exist_ok=True)
    (a.output / "publisher-history-cases.json").write_bytes(encoded(cases))
    summary.update(
        edition="s82-partial-public-page-statistical-crosscheck-v1",
        observed_utc=projected["clocks"],
        snapshots=projected["source_hashes"],
        inputs={p.name: digest(p) for p in (a.census, a.fantasy, a.prior)},
        scope="Two public athlete pages, original quote time, term period, tier and selectable sides unverified. Two underlying player-games. Full-game statistical comparisons only. Exact anytime-TD and native payout remain unresolved.",
        attribution_url="https://prizepicksapi.com/?ref=attribution",
    )
    (a.output / "publisher-history.json").write_bytes(encoded(summary))


if __name__ == "__main__":
    main()

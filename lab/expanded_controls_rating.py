"""Calculate one-decimal NFL passer rating exactly and audit retained cases without changing predictions."""

import argparse
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path

from . import expanded_controls as model
from . import expanded_controls_sources as src


def exact_rating(c, a, y, td, i):
    if any(v is None for v in (c, a, y, td, i)) or a <= 0:
        return None
    if not (0 <= c <= a and 0 <= td <= c and 0 <= i <= a and c + i <= a):
        raise ValueError("Inconsistent official passing components")
    parts = (
        Fraction(5 * c, a) - Fraction(3, 2),
        Fraction(y - 3 * a, 4 * a),
        Fraction(20 * td, a),
        Fraction(19, 8) - Fraction(25 * i, a),
    )
    tenths = sum(min(Fraction(19, 8), max(0, v)) for v in parts) * Fraction(1000, 6)
    return (2 * tenths.numerator + tenths.denominator) // (2 * tenths.denominator) / 10


def audit(inputs, raw_cases, boxes):
    players, _, _, _ = src.sources(inputs)
    fixed, changed = {}, []
    for r in players:
        box = r["periods"]["FULL"]
        if r["position"] != "QB":
            continue
        components = [box[q] for q in model.RATING_FIELDS]
        correct = exact_rating(*components)
        k = (r["event"], r["team"], r["gsis_id"])
        fixed[k] = correct
        if correct != r["passer_rating"]:
            changed.append(
                dict(
                    season=r["season"],
                    event=r["event"],
                    team=r["team"],
                    player=r["gsis_id"],
                    components=components,
                    reported=r["passer_rating"],
                    correct=correct,
                )
            )
    identities = {r["gsis_id"]: r for r in src.read_csv(inputs, "players") if r["gsis_id"]}
    schedule = src.schedule(inputs)
    for r in changed:
        game = r["event"]
        espn = json.loads((boxes / (game + ".json")).read_bytes())
        nfl = json.loads((boxes / ("nfl-" + game + ".json")).read_bytes())
        official = r["components"]
        passing = espn["source_display"]
        espn_vector = [
            *map(int, passing["completions/passingAttempts"].split("/")),
            *[int(passing[f]) for f in ("passingYards", "passingTouchdowns", "interceptions")],
        ]
        if (
            espn_vector != official
            or str(identities[r["player"]]["espn_id"]) != espn["player"]
            or schedule[game]["espn"] != espn["event"]
            or nfl["event"] != game
            or len(nfl["candidate_rows"]) != 1
        ):
            raise ValueError("Independent source player/event/passing identity differs")
        record = nfl["candidate_rows"][0]
        cols = record["headers"][0]
        line = record["line"]
        if [int(line[cols.index(k)]) for k in ("COMP", "ATT", "YDS", "TD", "INT")] != official:
            raise ValueError("Official NFL game log display does not agree on credited components")
        r["player_name"] = identities[r["player"]]["display_name"]
        r["official_nfl_display"] = float(line[cols.index("RATE")])
        r["independent_espn_display"] = float(passing["QBRating"])
        r["source_readbacks"] = [
            {k: v[k] for k in ("url", "observed_at", "source_sha256", "source_bytes")} for v in (nfl, espn)
        ]
        r["rule_scope"] = (
            "correct denotes the declared analytical half-up version. Official displayed RATE remains separate."
        )
    scores = model.Book()
    parity, impact = Counter(), Counter()
    h = sha256()
    for line in gzip.open(raw_cases, "rb"):
        h.update(line)
        row = json.loads(line)
        if row["target"] != "passer_rating":
            continue
        label = fixed.get((row["event"], row["team"], row["player"]))
        if (row["actual"] is None) != (label is None):
            raise ValueError("Qualified passer rating case population differs")
        if row["actual"] != label and row["forecasts"]:
            impact[row["season"]] += 1
        parity[row["season"]] += 1
        scores.update(dict(row, actual=label))
    reference = json.loads((model.ROOT / "reports/audit4/expanded-results.json").read_bytes())
    if h.hexdigest() != reference["case_ndjson_sha256"]:
        raise ValueError("Original historical cases differ")
    out = scores.export()
    original = [v for v in reference["scores"] if v["target"] == "passer_rating"]
    for row in out["scores"]:
        baseline = next(r for r in original if r["season"] == row["season"] and r["model"] == row["model"])
        row["original_mae"] = baseline["mae"]
        row["mae_change_from_label_correction"] = row["mae"] - baseline["mae"]
    return dict(
        schema="official-passer-rating-label-audit/1",
        rows_with_a_revised_label=changed,
        checked_qb_game_rows=len(fixed),
        original_case_ndjson_sha256=h.hexdigest(),
        evaluated_keys=parity,
        revised_scored_game_rows=impact,
        scores=out["scores"],
        paired=out["paired"],
        rule="Exact rational four-component clipping, one decimal with mathematical half-up. Positive attempts only.",
        dispositions="All originally issued values are preserved. Only the retrospective outcome labels were independently corrected in this sensitivity. Pregame features and estimates still use the exact originally issued method.",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inputs", required=True, type=Path)
    ap.add_argument("--cases", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--boxes", required=True, type=Path)
    args = ap.parse_args()
    r = audit(args.inputs, args.cases, args.boxes)
    model.dump(args.out, r)
    print(r["checked_qb_game_rows"], len(r["rows_with_a_revised_label"]), r["revised_scored_game_rows"])

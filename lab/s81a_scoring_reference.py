"""Registered earlier-only statistical forecast controls. Score one paired case per player-week."""

import argparse
import gzip
import json
import math
import random
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from .s81a_scoring import digest, emit, encode, write_ndjson

REGISTRATION = "3355fcd0d1e85d9fc8be53f412749e0965ba5efa9834650172ef5a663034cef5"
SEED = 810521


def predict(rows):
    """Build pairs before joining target-week participant rows. No current-row features."""
    index = defaultdict(dict)
    for row in rows:
        k = row["product"], row["position"], row["player"]
        if k[1] not in ({"QB", "RB", "FB", "WR", "TE"} if k[0] == "offense" else {"K"}):
            continue
        bucket = index[row["season"], row["week"]]
        if k in bucket:
            raise ValueError("Duplicate target player-week-product-position")
        bucket[k] = row
    cases = []
    for season, last in [(2025, 18), (2026, 12)]:
        individual, position = {}, {}
        for week in range(1, last + 1):
            observations = index[season, week]
            if week >= 5:
                issues = []
                for k, (total, n) in sorted(individual.items()):
                    group_total, group_n = position[k[:2]]
                    if n >= 3 and group_n - n >= 30:
                        issues.append(
                            dict(
                                season=season,
                                week=week,
                                product=k[0],
                                position=k[1],
                                player=k[2],
                                personal=str(total / n),
                                position_control=str((group_total - total) / (group_n - n)),
                                personal_n=n,
                                position_other_n=group_n - n,
                            )
                        )
                for issue in issues:
                    target = observations.get((issue["product"], issue["position"], issue["player"]))
                    score = target["score"] if target is not None else None
                    state = "absent" if target is None else "partial" if score is None else "complete"
                    cases.append(
                        issue | dict(state=state, game=target["game"] if target else None, score=score)
                    )
            for k, row in observations.items():
                if row["score"] is None:
                    continue
                score = Fraction(row["score"])
                for tracker, key in [(individual, k), (position, k[:2])]:
                    total, n = tracker.get(key, (0, 0))
                    tracker[key] = total + score, n + 1
    return cases


def interval(rows, field):
    partition = defaultdict(list)
    for row in rows:
        partition[row[field]].append(row["difference"])
    blocks = [(math.fsum(v), len(v)) for _, v in sorted(partition.items())]
    if len(blocks) < 2:
        return None
    rng = random.Random(SEED)
    samples = []
    for _ in range(4000):
        selected = rng.choices(blocks, k=len(blocks))
        samples.append(math.fsum(v for v, _ in selected) / sum(n for _, n in selected))
    samples.sort()
    return [round(samples[math.floor(3999 * 0.00625)], 6), round(samples[math.ceil(3999 * 0.99375)], 6)]


def metrics(errors):
    return {
        "MAE": round(math.fsum(map(abs, errors)) / len(errors), 6),
        "RMSE": round(math.sqrt(math.fsum(x * x for x in errors) / len(errors)), 6),
        "bias": round(math.fsum(errors) / len(errors), 6),
    }


def evaluate(cases):
    groups = defaultdict(list)
    for r in cases:
        groups[r["season"], r["product"]].append(r)
    out = []
    for (season, product), issued in sorted(groups.items()):
        rows = [r for r in issued if r["state"] == "complete"]
        counts = Counter(r["state"] for r in issued)
        errs = {
            key: [float(Fraction(r[key]) - Fraction(r["score"])) for r in rows]
            for key in ("personal", "position_control")
        }
        paired = [
            r | dict(difference=abs(a) - abs(b))
            for r, a, b in zip(rows, errs["personal"], errs["position_control"], strict=True)
        ]
        out.append(
            dict(
                season=season,
                product=product,
                issued_pairs=len(issued),
                matched_complete=len(rows),
                partial=counts["partial"],
                absent=counts["absent"],
                players=len({r["player"] for r in rows}),
                games=len({r["game"] for r in rows}),
                weeks=len({r["week"] for r in rows}),
                personal=metrics(errs["personal"]),
                position=metrics(errs["position_control"]),
                paired_mae=round(math.fsum(r["difference"] for r in paired) / len(paired), 6),
                game_interval=interval(paired, "game"),
                week_interval=interval(paired, "week"),
            )
        )
    return out


def run(ledger, registration, output):
    if digest(registration.read_bytes()) != REGISTRATION:
        raise ValueError("Unexpected registration")
    raw = ledger.read_bytes()
    cases = predict(map(json.loads, gzip.decompress(raw).splitlines()))
    output.mkdir(parents=True, exist_ok=True)
    reference = write_ndjson(output / "scoring-reference-cases.ndjson.gz", cases)
    result = dict(
        id="s81a-earlier-fantasy-score-controls-v1",
        registration_sha256=REGISTRATION,
        input_ledger_sha256=digest(raw),
        case_sha256=reference,
        rows=evaluate(cases),
        first_six_results=None,
        venue_grades=0,
        prospective_issues=0,
        compatible_provider_score_forecasts=0,
    )
    emit(output / "scoring-reference.json", encode(result))


def main():
    p = argparse.ArgumentParser()
    for name in ("ledger", "registration", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    run(args.ledger, args.registration, args.output)


if __name__ == "__main__":
    main()

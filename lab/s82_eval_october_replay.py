"""Reproduce October scoring from derived anonymous cases without redistributing source offers."""

import argparse
import json
from pathlib import Path

from .s77_windows import digest, encode, gz_records, put
from .s82_eval_october import summarize


def ordinal_names(values, prefix):
    return {
        original: f"{prefix}{i:06d}" for i, original in enumerate(sorted(set(values)))
    }


def prepare(local, capsule, expected, original_edition=False):
    rows = list(gz_records(local / "october-predictions.ndjson.gz"))
    orders = list(gz_records(local / "october-orders.ndjson.gz"))
    grade_name = (
        "october-labels-edition-1.ndjson.gz"
        if original_edition
        else "october-labels.ndjson.gz"
    )
    original = {r["case"]: r for r in gz_records(local / grade_name)}
    cases = ordinal_names(original, "C")
    events = ordinal_names(
        [r["event"] for r in rows] + [r["event"] for r in orders], "G"
    )
    athletes = ordinal_names([r["athlete"] for r in rows], "A")
    # These are derived scientific inputs, without original line, native IDs, odds, prices or quotes.
    from fractions import Fraction

    compact = []
    for r in rows:
        included = {
            k: r[k]
            for k in (
                "frame",
                "week",
                "book",
                "category",
                "position",
                "period",
                "sides",
                "points",
                "laws",
                "personal_fallback",
            )
        }
        included.update(
            athlete=athletes[r["athlete"]],
            event=events[r["event"]],
            case=cases[r["case"]],
            class_count=3 if Fraction(r["law_threshold"]).denominator == 1 else 2,
            actual=original[r["case"]]["actual"],
            state=original[r["case"]]["state"],
            statistical_basis=original[r["case"]]["source"],
        )
        compact.append(included)
    slim = []
    for o in orders:
        slim.append(
            {k: o[k] for k in ("book", "week", "method", "comparison", "side")}
            | dict(
                event=events[o["event"]],
                members=[[cases[i], side] for i, side in o["members"]],
            )
        )
    capsule.mkdir(parents=True, exist_ok=True)
    put(capsule / "case-statistics.ndjson.gz", compact, immutable=True)
    put(capsule / "list-statistics.ndjson.gz", slim, immutable=True)
    locks = json.loads(expected.read_bytes())["source_locks"]
    manifest = dict(
        case_statistics=digest(capsule / "case-statistics.ndjson.gz"),
        list_statistics=digest(capsule / "list-statistics.ndjson.gz"),
        expected=digest(expected),
        source_locks=locks,
        scope="Statistical scoring and ordered-membership metrics. Reacquisition and raw source verification require the independently accessible publisher sample and the separately retained local qualification evidence.",
    )
    if original_edition:
        manifest["original_edition"] = True
    (capsule / "manifest.json").write_bytes(encode(manifest))


def replay(capsule, out):
    m = json.loads((capsule / "manifest.json").read_bytes())
    for name, d in (
        ("case-statistics", m["case_statistics"]),
        ("list-statistics", m["list_statistics"]),
    ):
        if digest(capsule / (name + ".ndjson.gz")) != d:
            raise ValueError("Changed owner scoring capsule")
    rows = []
    labels = {}
    for r in gz_records(capsule / "case-statistics.ndjson.gz"):
        i = r["case"]
        if i in labels or r["class_count"] not in (2, 3):
            raise ValueError("Malformed case identity or class count")
        labels[i] = dict(
            case=i,
            actual=r.pop("actual"),
            state=r.pop("state"),
            source=r.pop("statistical_basis"),
        )
        # Only class cardinality matters to the scorer; these markers are not estimates of original lines.
        r["law_threshold"] = "1/2" if r.pop("class_count") == 2 else "0"
        rows.append(r)
    result = summarize(
        rows,
        list(gz_records(capsule / "list-statistics.ndjson.gz")),
        labels,
        m["source_locks"],
    )
    if m.get("original_edition"):
        del result["population"]["reasons"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(encode(result))
    if digest(out) != m["expected"]:
        raise ValueError("October score differed from the source-bound edition")
    return digest(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-from-local", type=Path)
    parser.add_argument("--capsule", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--original-edition", action="store_true")
    args = parser.parse_args()
    if args.prepare_from_local:
        prepare(
            args.prepare_from_local, args.capsule, args.report, args.original_edition
        )
    else:
        print(replay(args.capsule, args.report))

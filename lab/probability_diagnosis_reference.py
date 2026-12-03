"""Independently check H1 diagnosis from C's original file, the exact Website archive and private grades."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path


def load(path, expected):
    body = path.read_bytes()
    if hashlib.sha256(body).hexdigest() != expected:
        raise ValueError("Reference input commitment mismatch")
    return json.loads(gzip.decompress(body) if path.suffix == ".gz" else body)


def verify(science, probability, selection, report, reliability):
    root = Path(__file__).resolve().parents[1]
    bindings = json.loads((root / "registry/probability-audit-inputs.json").read_bytes())

    def source(k):
        rec = bindings[k]
        return load(probability / rec["revision"] / rec["path"], rec["sha256"])

    h1 = source("pregrade/probabilities.json.gz")
    outcomes = source("outcomes.json.gz")
    web = source("H1_WEBSITE_REFERENCE.json.gz")
    provider = load(
        science / "matched-panel.json", "36f985ff6b4457d54d44f31e5198c25d3f508c10176a975e2f426b2ece7fe606"
    )
    ledger = load(selection, "c8caca272945147dae25a3d0959128ae3bbd16e11073f3c65e7ece556a416888")["crosswalk"]
    published = json.loads(report.read_bytes())
    joined = {}
    for week in web:
        if week["week"] > 8:
            continue
        for r in week["offers"]:
            ident = (week["week"], r["game"], r["player"], r["category"], r["book"], r["line"])
            if r["period"] != "player_game" or ident in joined:
                raise ValueError("Unqualified reference training identity")
            joined[ident] = None
    tables = {w: defaultdict(list) for w in (7, 8)}
    for r in provider:
        ident = (r["week"], r["event"], r["player_id"], r["category"], r["book"], r["line"])
        if ident in joined and r["actual"] is not None and r["grade"] != "dnp" and r["actual"] != r["line"]:
            for end in (7, 8):
                if 6 <= r["week"] <= end:
                    for key in ("pool", r["category"], (r["category"], r["line"])):
                        tables[end][key].append(int(r["actual"] > r["line"]))
    out = {}
    for row, grade, delta in zip(h1, outcomes, ledger, strict=True):
        if row["id"] != grade["id"] or row["id"] != delta["id"]:
            raise ValueError("Mismatched source ordinals")
        key = (
            row["week"],
            row["g"],
            row["p"],
            row["k"],
            row["book"],
            row["line"],
            row["period"],
            row["origin"],
        )
        if key != tuple(
            delta[s] for s in ("week", "event", "player", "category", "book", "line", "period", "origin")
        ):
            raise ValueError("Mismatched exact frozen external offer")
        raw = {k: (None if v is None else v[2]) for k, v in row["probs"].items()}
        for end, table in tables.items():
            p = (sum(table["pool"]) + 0.5) / (len(table["pool"]) + 1)
            subset = table[row["k"]]
            q = (sum(subset) + 0.5) / (len(subset) + 1) if subset else p
            loc = table[(row["k"], row["line"])]
            e = (sum(loc) + 20 * q) / (len(loc) + 20)
            for name, value in (("pooled", p), ("category", q), ("category_line", e)):
                raw[f"prior_w6_{end}_{name}"] = value
        yold = grade["over_result"]
        ynew = {"OVER": 1, "UNDER": 0}.get(delta["reviewed"])
        out[row["id"]] = (row["k"], raw, yold, ynew)
    panels = 0
    errmax = 0
    confidence = 0
    for r in published["score_panels"]:
        arm = r["arm"]
        cat = r["category"]
        if arm == "tactical":
            continue  # This independent check uses the frozen C law or earlier frequency.
        rows = [
            (p[arm], y1 if r["view"] == "later" else y0)
            for k, p, y0, y1 in out.values()
            if (cat == "all" or cat == k) and p.get(arm) is not None
        ]
        scored = [(p, y) for p, y in rows if y is not None]
        if r["available"] != len(rows) or r["graded"] != len(scored):
            raise ValueError("Different forecast/grade populations")
        if scored:
            brier = math.fsum((p - y) ** 2 for p, y in scored) / len(scored)
            err = abs(brier - r["binary_brier"])
            errmax = max(err, err)
            if err > 1e-12:
                raise ValueError("Binary Brier mismatch")
        panels += 1
    published_rel = load(reliability, published["reliability_digest"]["sha256"])
    interest = {
        (r["view"], r["arm"], r["low"]): r
        for r in published_rel
        if r["category"] == "all"
        and r["group"] == "at_least"
        and r["side"] == "chosen"
        and r["arm"] != "tactical"
    }
    for (view, arm, minimum), r in interest.items():
        issued = []
        for cat, p, y0, y1 in out.values():
            z = p.get(arm)
            if z is not None and z != 0.5 and max(z, 1 - z) >= minimum:
                issued.append((z, y0 if view == "original" else y1))
        graded = [(z, y) for z, y in issued if y is not None]
        expected = math.fsum(int((z > 0.5) == bool(y)) for z, y in graded) / len(graded) if graded else None
        if (r["issued"], r["graded"], r["observed_hit"]) != (len(issued), len(graded), expected):
            raise ValueError("Chosen-side confidence results differ")
        confidence += 1
    return dict(
        source_cases=len(out),
        forecast_probability_panels=panels,
        high_confidence_panels=confidence,
        original_training_counts={str(end): len(table["pool"]) for end, table in tables.items()},
        maximum_binary_brier_difference=errmax,
        registered_tactical_scores="Previously separately reproduced; omitted from this C-original-law independent calculation.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("science", "probability", "selection", "report", "reliability"):
        parser.add_argument("--" + name, type=Path, required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), sort_keys=True))

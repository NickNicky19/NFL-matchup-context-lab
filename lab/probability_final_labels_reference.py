"""Owner-side independent reconstruction from original C terms, the earlier full grade file and a delta."""

import argparse
from collections import Counter
from gzip import decompress
from hashlib import sha256
import json
from math import fsum, isclose, log
from pathlib import Path


def load(path):
    body = path.read_bytes()
    return json.loads(decompress(body) if path.suffix == ".gz" else body)


def compact_hash(fields):
    return sha256(
        json.dumps(fields, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def apply_delta(offers, old, supplement):
    replacements = {}
    for item in supplement["rows"]:
        if (
            item["id"] in replacements
            or item["previous_statistical_verdict"] != "UNKNOWN"
            or item["previous_statistic"] is not None
        ):
            raise ValueError("A delta repeats or seeks to replace a known ordinal")
        replacements[item["id"]] = item
    result = []
    for i, (entry, older) in enumerate(zip(offers, old["rows"], strict=True)):
        line = entry["line"]
        identifiers = (
            entry["week"],
            entry["origin"],
            entry["g"],
            entry["p"],
            entry["k"],
            entry["book"],
            line,
            entry["period"],
        )
        if (
            older["id"] != i
            or entry["id"] != i
            or older["offer_identity_sha256"] != compact_hash(identifiers)
            or entry["period"] != "player_game"
        ):
            raise ValueError("Recipient original does not match prior grade row")
        value, verdict = older["reviewed_stat"], older["reviewed_statistical_verdict"]
        update = replacements.pop(i, None)
        if update:
            if (value, verdict, older["offer_identity_sha256"]) != (
                update["previous_statistic"],
                update["previous_statistical_verdict"],
                update["offer_identity_sha256"],
            ):
                raise ValueError("Delta does not match earlier state and exact original offer")
            value, verdict = update["final_statistic"], update["final_statistical_verdict"]
            if (value is None and verdict != "DNP") or (
                value is not None
                and verdict != ("UNDER" if value < line else "OVER" if value > line else "PUSH")
            ):
                raise ValueError("Revised statistical grade disagrees with original half-point line")
        result.append((verdict, value))
    if replacements or len(result) != supplement["frame_rows"]:
        raise ValueError("Delta has a nonmember or an incomplete recipient frame")
    return result


def reference(probability, diagnostic_cases, selection, prior_crosswalk, delta, report):
    root = Path(__file__).resolve().parents[1]
    reg = load(root / "registry/probability-audit-inputs.json")["pregrade/probabilities.json.gz"]
    path = probability / reg["revision"] / reg["path"]
    offers = load(path)
    old = load(prior_crosswalk)
    delta_content = load(delta)
    published = load(report)
    if any(
        sha256(p.read_bytes()).hexdigest() != digest
        for p, digest in [
            (path, delta_content["original_c_pregrade_sha256"]),
            (prior_crosswalk, delta_content["previous_complete_crosswalk_sha256"]),
            (delta, published["private_delta"]["sha256"]),
            (diagnostic_cases, published["inputs"]["diagnosis-cases.json.gz"]),
            (selection, published["inputs"]["selection-private.json"]),
        ]
    ):
        raise ValueError("Original recipient input bytes differ")
    new = apply_delta(offers, old, delta_content)
    diag = load(diagnostic_cases)["evaluation"]
    sel = load(selection)["orders"]
    ordinals = [
        [
            i,
            d["offer_sha256"],
            {"UNDER": 0, "OVER": 1, "DNP": "dnp", "UNKNOWN": "unknown", "PUSH": "push"}[v],
            actual,
        ]
        for i, ((v, actual), d) in enumerate(zip(new, diag, strict=True))
    ]
    if (
        compact_hash(ordinals) != published["immutable_binding"]["final_complete_grade_sha256"]
        or compact_hash(sel) != published["immutable_binding"]["original_order_sha256"]
    ):
        raise ValueError("Different final grade ledger or orders")
    derived = []
    for i, (o, d) in enumerate(zip(offers, diag, strict=True)):
        laws = dict(d["laws"])
        for arm, p in o["probs"].items():
            if p is None:
                laws[arm] = None
            else:
                if len(p) != 3 or p[1] != 0 or not isclose(p[0] + p[2], 1, abs_tol=1e-12):
                    raise ValueError("Changed or incompatible C law")
                laws[arm] = p[2]
        derived.append((o["k"], laws, old["rows"][i]["reviewed_statistical_verdict"], new[i][0]))
    maximum = 0
    for cell in published["score_panels"]:
        values = []
        for category, laws, previous, latest in derived:
            if cell["category"] not in ("all", category):
                continue
            state = previous if cell["view"] == "earlier_corrected" else latest
            p = laws[cell["arm"]]
            if (
                p is None
                or state not in ("OVER", "UNDER")
                or (cell["view"] == "newly_decisive" and previous != "UNKNOWN")
            ):
                continue
            values.append((p, int(state == "OVER")))
        if len(values) != cell["graded"]:
            raise ValueError("Reference scored population differs")
        if not values:
            continue
        b = fsum((p - y) ** 2 for p, y in values) / len(values)
        raw = [p if y else 1 - p for p, y in values]
        infinite_count = raw.count(0.0)
        if infinite_count != cell["zero_mass_contradictions"] or abs(b - cell["binary_brier"]) > 1e-12:
            raise ValueError("Reference binary Brier or endpoint result differs")
        maximum = max(maximum, abs(b - cell["binary_brier"]))
        if not infinite_count:
            diff = abs(-fsum(log(x) for x in raw) / len(raw) - cell["natural_log_loss"])
            maximum = max(maximum, diff)
            if diff > 1e-12:
                raise ValueError("Reference natural-log loss differs")
        elif cell["natural_log_loss"] is not None:
            raise ValueError("Non-finite result treated as finite")
    for cell in published["selection_grades"]:
        relevant = [
            s
            for s in sel
            if s["method"] == cell["model"]
            and s["side"] == cell["side"]
            and cell["week"] in (None, s["week"])
        ]
        counts = Counter()
        for order in relevant:
            v = []
            for i in order["ids"][: cell["capacity"]]:
                v.append(
                    new[i][0]
                    if cell["view"] == "final"
                    else old["rows"][i][
                        "reviewed_statistical_verdict"
                        if cell["view"] == "later"
                        else "original_statistical_verdict"
                    ]
                )
            wins = v.count(cell["side"].upper())
            losses = v.count("UNDER" if cell["side"] == "over" else "OVER")
            counts.update(
                dict(
                    wins=wins,
                    losses=losses,
                    dnp=v.count("DNP"),
                    unknown=v.count("UNKNOWN"),
                    push=v.count("PUSH"),
                    selected=len(v),
                    unfilled=cell["capacity"] - len(v),
                    tickets_won=int(wins == cell["capacity"]),
                    tickets_lost=int(losses > 0 and len(v) == cell["capacity"]),
                    tickets_unresolved=int(
                        losses == 0 and wins < cell["capacity"] and len(v) == cell["capacity"]
                    ),
                )
            )
        if any(cell[k] != v for k, v in counts.items()):
            raise ValueError("Original-order fixed-prefix replay differs")
    return dict(
        reconstructed=len(new),
        change_ordinals=len(delta_content["rows"]),
        case_states=dict(Counter(v for v, _ in new)),
        producer_and_local_forecast_probability_panels=len(published["score_panels"]),
        original_order_panels=len(published["selection_grades"]),
        maximum_score_error=maximum,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("probability", "diagnostic-cases", "selection", "prior-crosswalk", "delta", "report"):
        cli.add_argument("--" + key, type=Path, required=True)
    print(json.dumps(reference(**vars(cli.parse_args())), sort_keys=True))

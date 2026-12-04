"""Stratify already issued historical recency forecasts by observable earlier snap changes."""

from collections import defaultdict
from pathlib import Path
from statistics import fmean
import argparse
import gzip
import hashlib
import json

from .s77_bands import interval, number, read_rows
from .selection_policy import encoded

REG = (
    Path(__file__).resolve().parents[1]
    / "reports/section77/recency-workload-strata-registration.json"
)


def snap_group(history):
    previous = history[-5:]
    if len(previous) != 5 or any(not number(v) for v in previous):
        return "insufficient"
    difference = fmean(previous[-2:]) - fmean(previous[:3])
    return (
        "rising" if difference >= 10 else "falling" if difference <= -10 else "stable"
    )


def forecast_index(path):
    families = ("all", "decay3", "decay6")
    arms = {
        f"window-{family}-{model}"
        for family in families
        for model in ("combined", "player")
    }
    result = defaultdict(dict)
    with gzip.open(path, "rt") as src:
        for line in src:
            row = json.loads(line)
            if row["arm_id"] in arms:
                previous = result[row["case_id"]]
                if row["arm_id"] in previous:
                    raise ValueError("Duplicate saved forecast")
                previous[row["arm_id"]] = row
    return result


def summarize(cases, label, model, family):
    compared = []
    candidate_success = base_success = common_directions = available = outcomes = 0
    for off, rows, target in cases:
        a = rows[f"window-{family}-{model}"]
        b = rows[f"window-all-{model}"]
        avail = number(a["p_over"]) and number(b["p_over"])
        known = (
            target["offensive_appearance"]
            and number(target["actual"])
            and target["actual"] != off["line"]
        )
        outcomes += bool(known)
        available += avail
        if not (known and avail):
            continue
        if a["p_push"] != 0 or b["p_push"] != 0:
            raise ValueError("Nonzero push on half-point population")
        over = int(target["actual"] > off["line"])
        risks = ((a["p_over"] - over) ** 2, (b["p_over"] - over) ** 2)
        compared.append((off, *risks))
        if a["direction"] in ("over", "under") and b["direction"] in ("over", "under"):
            actual = "over" if over else "under"
            common_directions += 1
            candidate_success += a["direction"] == actual
            base_success += b["direction"] == actual
    differences = [(r, x - y) for r, x, y in compared]

    def block(key):
        ci = interval(differences, key)
        return ci["marginal95"] if ci else None

    return dict(
        stratum=label[0],
        position=label[1],
        candidate=f"window-{family}-{model}",
        baseline=f"window-all-{model}",
        eligible=len(cases),
        both_forecasts_available=available,
        qualified_decisive_outcomes=outcomes,
        matched=len(compared),
        games=len({r["game"] for r, _, _ in compared}),
        players=len({r["gsis"] for r, _, _ in compared}),
        weeks=sorted({r["week"] for r, _, _ in compared}),
        candidate_brier=fmean(a for _, a, _ in compared) if compared else None,
        baseline_brier=fmean(b for _, _, b in compared) if compared else None,
        difference=fmean(d for _, d in differences) if compared else None,
        game_block95=block("game"),
        week_block95=block("week"),
        jointly_directed=common_directions,
        candidate_wins=candidate_success,
        baseline_wins=base_success,
    )


def run(source, forecast_path, output):
    donors = defaultdict(list)
    for r in read_rows(source / "history.ndjson.gz"):
        if r["appearance"] == "Positive offensive participation":
            donors[r["season"], r["team"], r["gsis"], r["role"]].append(
                (r["week"], r["game"], r["snaps"])
            )
    for prior in donors.values():
        prior.sort()
    assignments = []
    for r in read_rows(source / "offers.ndjson.gz"):
        if r["edition"] != "original_preslate":
            continue
        history = [
            snaps
            for w, _, snaps in donors[r["season"], r["team"], r["gsis"], r["role"]]
            if w < r["week"]
        ]
        assignments.append((r, snap_group(history)))
    predictions = forecast_index(forecast_path)
    labels = {r["offer_id"]: r for r in read_rows(source / "labels.ndjson.gz")}
    groups = defaultdict(list)
    for row, status in assignments:
        key = row["offer_id"]
        for position in ("all", row["role"]):
            groups[status, position].append((row, predictions[key], labels[key]))
    panels = [
        summarize(members, key, model, family)
        for key, members in sorted(groups.items())
        for model in ("combined", "player")
        for family in ("decay3", "decay6")
    ]
    output.write_bytes(
        encoded(
            dict(
                registration_sha256=hashlib.sha256(REG.read_bytes()).hexdigest(),
                prediction_sha256=hashlib.sha256(
                    forecast_path.read_bytes()
                ).hexdigest(),
                eligible=len(assignments),
                outcome_sha256=hashlib.sha256(
                    (source / "labels.ndjson.gz").read_bytes()
                ).hexdigest(),
                panels=panels,
                scope="Development-exposed prior snap changes. Exploratory 95% intervals. No injury, starter, committee, or personnel classification inferred.",
            )
        )
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for option in ("source", "forecasts", "output"):
        ap.add_argument("--" + option, type=Path, required=True)
    a = ap.parse_args()
    run(a.source, a.forecasts, a.output)

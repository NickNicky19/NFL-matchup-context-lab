"""Replay two prespecified H1 probability diagnostics on an immutable historical frame."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from math import exp, floor, fsum, isclose, log
from pathlib import Path

from .law_evidence import Evidence
from .probability_audit import LOCK, unpack
from .probability_diagnosis import EXCLUDED, H1_SHA, gzip_rows, load_exact, status
from .probability_final_labels import ROOT, original_frame, read
from .probability_final_labels_reference import apply_delta
from .selection_sensitivity import canonical_hash, make_lookup
from .tactical_inputs import private as private_directory, put

REGISTRATION = "lab-h1-fixed-probability-contraction-v1"
REGISTRATION_COMMIT = "24c3e6c92a3704daa30f283cf650c03008404cbd"
REGISTRATION_SHA = "858564fae11f32247e77a4fa26a20d705f6fa0acf65b6c49683df2d85649125d"
SUPPLEMENT_SHA = "65677771a5b187056203d1bacefac5c5056b4e2c2464ad67e4de01c5a0d601ab"
FIXED = "fixed_half_deviation"
CENTER = "same_issue_centered_half"
PRIVATE_FILE = "fixed-cases.json.gz"


def forecast_only(offers):
    """The allowed inputs carry the contemporaneous law and source identity only."""
    seen = make_lookup(offers, lambda r: r["id"])
    issued = defaultdict(lambda: defaultdict(list))
    for r in sorted(seen.values(), key=lambda x: x["id"]):
        p = r["probability"]
        if p is not None:
            if type(p) not in (int, float) or not 0 <= p <= 1:
                raise ValueError("Invalid source Over probability")
            for category in (r["k"], "*"):
                issued[r["origin"], category][r["g"]].append(p)
    anchors = {}
    for (origin, category), group in issued.items():
        for game in {r["g"] for r in offers if r["origin"] == origin}:
            other = [v for g, v in sorted(group.items()) if g != game]
            n = sum(map(len, other))
            if n >= 8 and len(other) >= 3:
                anchors[origin, category, game] = (fsum(fsum(v) for v in other) / n, n, len(other))
    output = {}
    for r in seen.values():
        p = r["probability"]
        if p is None:
            output[r["id"]] = (None, None, None, "unavailable", 0, 0)
            continue
        cat = (r["origin"], r["k"], r["g"])
        whole = (r["origin"], "*", r["g"])
        if cat in anchors:
            mean, count, games = anchors[cat]
            basis = "other games, same category"
        elif whole in anchors:
            mean, count, games = anchors[whole]
            basis = "other games, issue"
        else:
            mean, count, games = 0.5, 0, 0
            basis = "neutral fallback"
        q = 0.5 + 0.5 * (p - mean)
        if not 0 <= q <= 1:
            raise ValueError("Invalid bounded contraction")
        output[r["id"]] = (0.5 + 0.5 * (p - 0.5), q, mean, basis, count, games)
    return output


def check_conversion(offers, fit):
    counts = Counter()
    worst_calibration_delta = 0.0
    for r in offers:
        for strength in ("0", "0.5", "1"):
            bank = fit["banks"].get("|".join((r["k"], r["source"], strength)))
            cells = r["probs"]
            raw, smooth, calibrated = [cells.get(f"{strength}_{x}") for x in ("raw", "smooth", "cal")]
            support = bank is not None and len(bank["e_cents"]) >= 30 and bank["games"] >= 5
            if not support:
                if any(z is not None for z in (raw, smooth, calibrated)):
                    raise ValueError("Unbound residual-bank law")
                counts["unavailable"] += 1
                continue
            e = bank["e_cents"]
            if e != sorted(e) or r["line"] % 1 != 0.5:
                raise ValueError("Incompatible residual or half-point")
            n = len(e)
            # C rounds the underlying simulated integer statistic before comparing to the half-point line.
            cut = 100 * (floor(r["line"]) + 1) - 50 - round(100 * r["points"][strength])
            k = n - bisect_left(e, cut)
            expect = k / n
            s = (k + 0.5) / (n + 1)
            intercept = fit["intercepts"][r["k"] + "|" + strength]["d"]
            estimate = expect if intercept is None else 1 / (1 + exp(-(log(s / (1 - s)) + intercept)))
            for pred, v in ((raw, expect), (smooth, s), (calibrated, estimate)):
                if (
                    not pred
                    or pred[1] != 0
                    or not isclose(pred[0], 1 - v, abs_tol=2e-12)
                    or not isclose(pred[2], v, abs_tol=2e-12)
                ):
                    raise ValueError("Original Under/push/Over empirical conversion failed")
            worst_calibration_delta = max(worst_calibration_delta, abs(calibrated[2] - estimate))
            counts["raw_smooth_calibrated_verified"] += 1
            counts["raw_fallback" if intercept is None else "w8_intercept"] += 1
    return dict(
        sorted_counts=dict(counts),
        maximum_calibrated_probability_difference=worst_calibration_delta,
        ordered_classes=["Under", "push", "Over"],
        residual_unit="signed actual minus issued point, hundredths of statistic",
        positive_halfpoint_only=True,
    )


def contracted_order(offers, orders):
    """Original C gates and one slot per player, using exact order-preserving arithmetic for the monotone map."""
    checked = 0
    ties_and_sides = Counter()
    by_week = defaultdict(list)
    for r in offers:
        by_week[r["week"]].append(r)
    for s in orders:
        if s["method"] not in ("1", "1_rank_only"):
            continue
        side = s["side"]
        eligible = []
        for r in by_week[s["week"]]:
            law = r["probs"].get("1_cal")
            if law is None:
                continue
            p = Fraction.from_float(law[2])
            q = Fraction(1, 2) + (p - Fraction(1, 2)) / 2
            if s["method"] == "1":
                if (
                    not r["selector"]["arms"]["1"]
                    or q == Fraction(1, 2)
                    or (q > Fraction(1, 2)) != (side == "over")
                ):
                    continue
            elif r["selector"]["webside"] != side:
                continue
            confidence = q if side == "over" else 1 - q
            eligible.append((-confidence, r["id"], r["p"]))
        ids = []
        seen = set()
        for _, i, player in sorted(eligible):
            if player not in seen:
                seen.add(player)
                ids.append(i)
                if len(ids) == 12:
                    break
        if ids != s["ids"]:
            raise ValueError("Neutral half-contraction changed an original selected rank")
        checked += 1
        ties_and_sides[s["method"], side] += len(ids)
    return dict(
        verified_lists=checked,
        verified_slots=sum(ties_and_sides.values()),
        new_selections_issued=0,
        membership_by_source={m + "/" + s: n for (m, s), n in ties_and_sides.items()},
    )


def prepare(probability, audit3, audit4):
    evidence = Evidence(probability, registry=LOCK)
    captures = unpack(evidence, "pregrade/probabilities.json.gz")
    fit = unpack(evidence, "pregrade/fit.json.gz")
    sources = [
        dict(
            id=r["id"],
            g=r["g"],
            origin=r["origin"],
            k=r["k"],
            probability=r["probs"]["1_cal"][2] if r["probs"]["1_cal"] is not None else None,
        )
        for r in captures
    ]
    predictions = forecast_only(sources)
    conversion = check_conversion(captures, fit)
    forecast_hash = canonical_hash(sorted(predictions.items()))
    # No target outcomes have been opened or passed to either candidate at this point.
    dfile = audit4 / "probability/diagnosis-cases.json.gz"
    joint = audit3 / "supplement-selections"
    old_file = joint / "owner-grade-crosswalk-v1.json.gz"
    captures, diagnosis, orders, older, _ = original_frame(
        probability, dfile, joint / "selection-private.json", old_file
    )
    previous = read(old_file, "owner-grade-crosswalk-v1.json.gz")
    delta = read(
        audit4 / "probability/owner-h1-final-label-delta-v1.json.gz",
        "owner-h1-final-label-delta-v1.json.gz",
        SUPPLEMENT_SHA,
    )
    final = apply_delta(captures, previous, delta)
    meta = load_exact(audit3 / "result/h1_cases_private.json", H1_SHA)
    data = []
    for c, d, t, (verdict, actual) in zip(captures, diagnosis, meta, final, strict=True):
        if any(
            c[k] != t[k]
            for k in ("id", "g", "p", "k", "week", "origin", "source", "line", "book", "pos", "points")
        ):
            raise ValueError("Tactical history identity differs")
        if any(t[k] >= c["week"] for k in ("feature_week", "last_feature_week") if t.get(k) is not None):
            raise ValueError("Future opportunity entered support stratum")
        a, b, anchor, basis, n, g = predictions[c["id"]]
        label = (
            "original decisive"
            if d["original"] in (0, 1)
            else "prior numeric addition"
            if d["later"] in (0, 1)
            else "new verified zero"
            if verdict in ("UNDER", "OVER") and actual == 0
            else "final numeric addition"
            if verdict in ("UNDER", "OVER")
            else verdict.lower()
        )
        row = dict(
            id=c["id"],
            week=c["week"],
            g=c["g"],
            p=c["p"],
            k=c["k"],
            pos=c["pos"],
            source=c["source"],
            origin=c["origin"],
            offer_sha256=d["offer_sha256"],
            original=d["original"],
            later=d["later"],
            final=status(verdict),
            actual_original=d["actual_original"],
            actual_later=d["actual_later"],
            actual_final=actual,
            points=c["points"],
            laws={**d["laws"], FIXED: a, CENTER: b},
            anchor_mean=anchor,
            anchor_basis=basis,
            anchor_rows=n,
            anchor_games=g,
            label_origin=label,
            calibration=c["calibration"]["1"],
            prior_player_games=t.get("prior_player_games"),
            prior_opportunities=t.get("prior_player_opportunities"),
            prior_defense_games=t.get("prior_defense_games"),
        )
        data.append(row)
    decisive = [r for r in data if r["final"] in (0, 1)]
    if {r["id"] for r in captures} != set(predictions) or len(decisive) != 2242:
        raise ValueError("Changed eligibility or final grade edition")
    w = unpack(evidence, "H1_WEBSITE_REFERENCE.json.gz")
    clocks = [
        dict(
            week=z["week"],
            origin=z["origin"],
            source_revision=z["source"]["revision"],
            decision_utc=z["decision_at"],
        )
        for z in w
        if z["week"] >= 9
    ]
    web_keys = {k for z in w if z["week"] >= 9 for o in z["offers"] for k in o}
    if any("price" in k or "odds" in k for k in web_keys):
        raise ValueError("New price schema. Requalify exact, same-horizon market evidence.")
    certified = dict(
        forecast_hash_before_labels=forecast_hash,
        conversion=conversion,
        source_order=contracted_order(captures, orders),
        forecast_origins=clocks,
        source_roles=sorted({r["pos"] for r in captures}),
        exact_market_reference=dict(
            eligible=len(captures),
            paired_contemporaneous_prices=0,
            qualified=0,
            settled_venues=0,
            source="H1 Website reference and C probabilities. Their original fields carry the line and source book but no pair of contemporaneous prices or verified venue settlement.",
        ),
        citations={
            k: {f: v[f] for f in ("repo", "revision", "path", "sha256")}
            for k, v in evidence.records.items()
            if k
            in (
                "pregrade/probabilities.json.gz",
                "pregrade/fit.json.gz",
                "H1_WEBSITE_REFERENCE.json.gz",
                "outcomes.json.gz",
                "pregrade/ordered-lists.json.gz",
                "PROTOCOL.md",
            )
        },
    )
    return data, fit, certified


def run(probability, audit3, audit4, out, private):
    private_directory(private)
    path = ROOT / "reports/audit5/probability-registration.json"
    if sha256(path.read_bytes()).hexdigest() != REGISTRATION_SHA:
        raise ValueError("Registration has changed")
    from .a5_probability_metrics import aggregate
    from .a5_probability_report import render

    rows, fit, checks = prepare(probability, audit3, audit4)
    case_digest = gzip_rows(private / PRIVATE_FILE, rows)
    report, confidence = aggregate(rows, fit)
    report.update(
        registration=REGISTRATION,
        registration_commit=REGISTRATION_COMMIT,
        registration_sha256=REGISTRATION_SHA,
        private_case_sha256=case_digest,
        source_checks=checks,
        participants=dict(
            eligible=len(rows),
            players=len({r["p"] for r in rows}),
            games=len({r["g"] for r in rows}),
            weeks=sorted({r["week"] for r in rows}),
            season=2026,
            source_training="W6–7",
            source_calibration="W8 frozen intercept or raw fallback",
            evaluation="W9–12 pre-slate original offers; exposed historical feedback",
        ),
        unsupported=dict(EXCLUDED),
        input_digests=json.loads(path.read_bytes())["freeze"],
        dispositions=dict(
            fits=0, prospective_issues=0, selection_policies_issued=0, model_admissions=0, venue_settlements=0
        ),
    )
    put(out / "probability-confidence.json", confidence)
    report["confidence"] = {
        "file": "probability-confidence.json",
        "sha256": sha256((out / "probability-confidence.json").read_bytes()).hexdigest(),
        "rows": len(confidence),
    }
    put(out / "probability-results.json", report)
    (out / "probability.md").write_text(render(report, confidence))
    return dict(
        cases=len(rows),
        private_case_sha256=case_digest,
        primary_comparisons=len(report["primary"]),
        public_sha256=sha256((out / "probability-results.json").read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("probability", "audit3", "audit4", "out", "private"):
        cli.add_argument("--" + k, required=True, type=Path)
    print(json.dumps(run(**vars(cli.parse_args())), sort_keys=True))

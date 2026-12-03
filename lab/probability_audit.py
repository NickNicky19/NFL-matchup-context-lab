"""Reproduce and extend the pinned C/B/Website probability-first historical audit. No fits."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from .export import encoded
from .law_evidence import Evidence, ROOT
from .probability_audit_scores import close, outcome_confidence, paired_panels, panels
from .probability_audit_selectors import bind_outcomes, fixed_mask_ablation, prepare_cases, selection_tables, verify_frozen_lists

LOCK = ROOT / "registry/probability-audit-inputs.json"
CAPTURE = "probabilities.json.gz"
H1 = "W9–12 development-exposed exact half-points. Conditional on statistical participation. Book action, voids and quote-time qualification remain unknown."
VIEWS = {
    "h1_scores": ("Probability and point errors", "Binary Brier scores the Over probability. Three-state Brier sums the squared errors for Over, Under and push. Point MAE uses every matched point forecast and outcome. A missing probability reduces forecast availability. A 50% forecast can be scored even when the selector abstains on direction.", "H1-scores.json.gz"),
    "h1_strata": ("Offer and model support", "Probability availability and proper scores by source book, base type and fitted-versus-fallback treatment. These are alternate views of the same H1 observations.", "H1-strata.json.gz"),
    "h1_confidence": ("Confidence tiers and observed hit rates", "Equal-width high-confidence tiers plus the below-50% tier. Both sides of all available offers and frozen Top 12 selection cohorts are separate. Gap is observed frequency minus mean prediction on known cases. Descriptive 95% intervals resample represented games within each week (500 draws). Bins with insufficient within-week replication or constant game rates omit the interval; unknown-outcome bounds remain available.", "probabilities.json.gz"),
    "h1_paired": ("Matched probability differences", "Each candidate and control use the same cases. Binary Brier differences and extreme missing-outcome bounds were recomputed. The archived 95% intervals resample games within week (1,000 draws).", "H1-paired.json.gz"),
    "selection_capacity": ("Equal-capacity selection comparison", "Prefixes of the exact pregrade weekly order at 1, 3, 6 and 12 per side. Pool counts are direction-eligible, forecast-available source views before player deduplication. Rank-only procedures keep Website eligibility and side. Same-case direction counts resolve only known statistical outcomes.", "ordered-lists.json.gz"),
    "selection_mechanisms": ("Why the Under lists differed", "Within each Top 12 side compare cases shared with the Website, added by the challenger or unique to the Website. Means use full-strength point or calibrated-system side probability. Eligibility, scoring scale and category mix vary. Four exposed weeks support descriptive attribution.", "H1_WEBSITE_REFERENCE.json.gz"),
    "fixed_mask_ablation": ("Fixed-pool ranking diagnostics", "Hold the Website-eligible side and one-per-player capacity fixed. Reorder by original scaled gap or full-strength raw, smoothed or calibrated probabilities. This post-score diagnostic isolates changes in membership caused by ranking. Its outcomes are development exposed.", "ordered-lists.json.gz"),
    "selection_members": ("Ordered historical selections", "Saved ranks and statistical grades. The ordinal identifies the exact frozen offer, book and line in the source. Original issuer/price clocks and venue settlement remain unverified.", "WEEKLY_MEMBERSHIPS.csv"),
    "ticket_results": ("First-six ticket outcomes", "One row per week, policy and side. A known losing leg settles statistical all-hit failure even with other legs unresolved. Individual appearance-conditioned marginals do not identify the joint ticket probability.", "list-grades.json.gz"),
    "native_horizons": ("Existing native probability laws", "H2 forecast and evaluation horizons. H2's three-region Brier divides the squared-error sum by two; the adjacent sum column is converted to the Lab convention. Eligible totals overlap across methods and weeks. Bookmaker no-vig benchmarking requires contemporaneous prices.", "H2-saved-comparisons.json.gz"),
    "h1_calibration": ("Earlier calibration support", "W8 intercept support for each numerical category and strength following W6–7 residual development. Empty intercepts retain the raw estimate. Zero new fits were executed.", "fit.json.gz"),
    "selection_differences": ("Selection uncertainty", "Differences are own vs Website decided hit rate at matched weekly Top 12 capacity. Frozen whole-week percentile intervals reflect the four exposed weeks. Each prefix is ordered before joining grades.", "list-summary.json"),
}


def unpack(e, key):
    return json.loads(gzip.decompress(e.read(key)))


def verify_scope(e):
    digest = e.json("FORECAST_FREEZE.json")
    replay = e.json("PRE_GRADE_READBACK.json")
    for name, ref in replay["bodies"].items():
        source = e.records[name]
        if e.read("pregrade/" + name) != e.read(name):
            raise ValueError("Independent reads of pregrade and graded revisions differ")
        if any(ref[k] != source[k] for k in ("bytes", "git_blob", "sha256")):
            raise ValueError("Pregrade receipt does not bind saved input")
        if name in digest["files"] and source["sha256"] != digest["files"][name]["sha256"]:
            raise ValueError("Freeze digest differs")
    checks = e.json("HISTORICAL_RESULT_REVIEW_V1.json")["checks"]
    if checks["score_panels"] != 505 or checks["lists"] != 56:
        raise ValueError("Unexpected independent review scope")
    reference = e.json("C_CONSUMED_REFERENCE.json")
    if reference["exact_H1_eval_offers"] != 2303 or reference["ordered_reference_slots"] != 96:
        raise ValueError("Unexpected Website comparator receipt")
    return {"pregrade_commit": replay["commit"], "freeze_sha256": e.records["FORECAST_FREEZE.json"]["sha256"],
            "probability_rows_sha256": e.records[CAPTURE]["sha256"],
            "website_reference_sha256": e.records["H1_WEBSITE_REFERENCE.json.gz"]["sha256"],
            "externally_checked_website_ordered_slots": reference["ordered_reference_slots"]}


def native(e):
    results = unpack(e, "H2-saved-comparisons.json.gz")
    b = e.json("B_H2_REVIEW.json")["frozen_nominees"]
    out = []
    for r in results["saved_H2"]:
        method = r["method"]
        src = next((v for name, v in b.items() if name in method), None)
        wk = str(r["week"])
        n = r["three_state_n"]
        if src:
            comp = src["panels"][wk.upper()]
            close(r["conditional_decisive"]["Brier"], comp["brier"])
            close(n, comp["known"])
        out.append({"model": method, "category": r["category"], "week": wk, "season": 2026,
                    "eligible": r["conditional_decisive"]["eligible"], "available": r["conditional_decisive"]["available"],
                    "scored": n, "source_half_sum": r["three_state_Brier"],
                    "brier_ternary_sum": 2 * r["three_state_Brier"] if n else None,
                    "brier_binary": r["conditional_decisive"]["Brier"], "log_loss": r["three_state_log_loss"],
                    "fallback": r["availability"].get("fallback", 0),
                    "h1_nominal_overlap_all_weeks": src["nominal_H1_identity_book_line_overlap"] if src else None,
                    "h1_qualified": 0, "horizon": "Weekly kickoff extension" if src else "Native C historical law",
                    "status": "Different origin"})
    return out


def analysis(e):
    summary = verify_scope(e)
    rows, reference, order = [unpack(e, f) for f in (CAPTURE, "H1_WEBSITE_REFERENCE.json.gz", "ordered-lists.json.gz")]
    candidates = prepare_cases(rows, reference)
    verify_frozen_lists(rows, order, reference, candidates)
    # Outcomes are opened only after checking each outcome-free ordered list.
    bind_outcomes(rows, unpack(e, "outcomes.json.gz"))
    scores, strata = panels(rows, unpack(e, "H1-scores.json.gz"), unpack(e, "H1-strata.json.gz"))
    pairs = paired_panels(rows, unpack(e, "H1-paired.json.gz"))
    members = {(int(r["week"]), r["policy"], r["side"], int(r["rank"])): r for r in e.csv("WEEKLY_MEMBERSHIPS.csv")}
    capacity, effects, member_rows, tickets = selection_tables(rows, order, unpack(e, "list-grades.json.gz"), members, candidates)
    list_lookup = {(r["model"], r["side"]): r for r in capacity if r["week"] == "all" and r["k"] == 12}
    differences = []
    for rec in e.json("list-summary.json"):
        reference = list_lookup[(rec["method"], rec["side"])]
        for k in ("wins", "losses", "unknown", "decided"):
            close(rec["own"][k], reference[k])
        change = rec["week_cluster_matched_hit_difference"]
        close(change["delta"], reference["hit_rate"] - reference["web_wins_equal_capacity"]/reference["web_decided_equal_capacity"])
        differences.append({"model": rec["method"], "side": rec["side"], "k": 12,
                            "decided_rate_difference": change["delta"], "ci_low": change["CI95"][0], "ci_high": change["CI95"][1],
                            "weeks": rec["assessed_weeks"], "shared": reference["shared"]})
    fitted = []
    for key, data in unpack(e, "fit.json.gz")["intercepts"].items():
        category, strength = key.split("|")
        fitted.append({"season": 2026, "week": 8, "model": strength, "category": category, "n": data["n"],
                       "games": data["games"], "overs": data["overs"], "unders": data["unders"], "intercept": data["d"],
                       "status": "Earlier fitted intercept" if data["d"] is not None else "Raw fallback"})
    summary.update({
        "external_offers": len(rows), "games": len({r["g"] for r in rows}), "player_games": len({(r["g"], r["p"]) for r in rows}),
        "weeks": sorted({r["week"] for r in rows}), "source_books": dict(Counter(r["book"] for r in rows)),
        "statistical_outcomes": dict(Counter(r["verdict"] for r in rows)),
        "participation": dict(Counter(r["participation"] for r in rows)),
        "interception_known_native": sum(r["k"] == "pass_int" and o["state"] == "known" and o["outcome_source"] == "NATIVE_STRICT"
                                         for r, o in zip(rows, unpack(e, "outcomes.json.gz"))),
        "interception_known_verified_supplements": sum(r["k"] == "pass_int" and o["state"] == "known" and o["outcome_source"] == "VERIFIED_THROWN_INT"
                                                       for r, o in zip(rows, unpack(e, "outcomes.json.gz"))),
        "four_state_qualified_offers": 0, "venue_void_count": None, "reproduced_lists": len(order),
        "reproduced_memberships": len(member_rows), "independent_fits": 0,
        "confidence_interval_method": "500 seeded whole-game draws within evaluation week; descriptive",
    })
    return {
        "h1_scores": scores, "h1_strata": strata, "h1_confidence": outcome_confidence(rows, order),
        "h1_paired": pairs, "fixed_mask_ablation": fixed_mask_ablation(rows), "selection_capacity": capacity, "selection_mechanisms": effects, "selection_members": member_rows,
        "ticket_results": tickets, "native_horizons": native(e), "h1_calibration": fitted, "selection_differences": differences,
    }, summary


EXTRA_LABELS = {
    "k": "Selection capacity", "dnp": "Statistical DNP", "brier_binary": "Binary Brier",
    "brier_ternary_sum": "3-state Brier (sum)", "source_half_sum": "H2 Brier (½ sum)", "known": "Outcome known",
    "unknown": "Outcome unknown", "joint_probability": "Joint probability", "eligible": "Eligible offers",
    "model": "Procedure", "n": "Known cases", "ci_low": "95% lower", "ci_high": "95% upper",
    "available": "Forecast available", "web_wins_equal_capacity": "Website wins, matched K",
    "web_decided_equal_capacity": "Website decided, matched K", "ordinal": "Frozen offer ordinal",
    "calibration_gap": "Observed − predicted", "status": "Evidence status", "signed_bias": "Signed bias",
}


def build(cache, out, *, fetch=False):
    e = Evidence(cache, fetch, LOCK)
    for key in e.records:
        e.read(key)
    tables, summary = analysis(e)
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Use an empty output staging directory")
    out.mkdir(parents=True, exist_ok=True)
    datasets = []
    for dataset, rows in tables.items():
        title, description, source = VIEWS[dataset]
        parts = []
        # Partition large grade tables by category; range metadata never assigns a cumulative row to one week.
        categories = sorted({r["category"] for r in rows}) if len(rows) > 400 and all("category" in r for r in rows) else [None]
        for i, category in enumerate(categories):
            part = rows if category is None else [r for r in rows if r["category"] == category]
            name = dataset + (f"-{i:02d}" if category else "") + ".json"
            raw = encoded(part)
            (out / name).write_bytes(raw)
            meta = {"path": name, "rows": len(part), "sha256": hashlib.sha256(raw).hexdigest(), "source_url": e.url(source)}
            if category is not None:
                meta["category"] = category
            parts.append(meta)
        cols = [{"key": k, "label": EXTRA_LABELS.get(k, k.replace("_", " ").capitalize())} for k in rows[0]]
        datasets.append({"id": dataset, "title": title, "description": description, "status": "Retrospective",
                         "source_url": e.url(source), "columns": cols, "row_count": len(rows), "partitions": parts})
    manifest = {"schema_version": 1, "season": 2026, "as_of": e.json("FORECAST_FREEZE.json")["UTC"],
                "as_of_scope": "H1 historical replay freeze", "revision": e.records[CAPTURE]["revision"], "scope": H1,
                "datasets": datasets, "summary": summary}
    (out / "manifest.json").write_bytes(encoded(manifest))
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--fetch", action="store_true")
    a = p.parse_args()
    result = build(a.cache, a.out, fetch=a.fetch)
    print(json.dumps(result["summary"], indent=2))

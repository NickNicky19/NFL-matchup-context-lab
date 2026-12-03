"""Append-only statistical replay of C's frozen H1 distributions."""
from __future__ import annotations

from collections import Counter, defaultdict
from math import fsum, isclose
from random import Random
from statistics import mean

from .evaluate import BINARY_DECISIVE, c_action_law, probability_scores

STRENGTHS = ("0", "0.5", "1")
CONFIDENCE = (0., .5, .6, .7, .8, .9, 1.)


def ratio(x, n):
    return x / n if n else None


def close(value, expected):
    if value is None or expected is None:
        if value is expected:
            return
    elif isclose(value, expected, rel_tol=1e-10, abs_tol=1e-10):
        return
    raise ValueError(f"Saved numerical receipt differs: {value} versus {expected}")


def direction(p):
    return "over" if p > .5 else "under" if p < .5 else "abstain"


def score_panel(rows, method):
    stats = Counter()
    laws, full, residuals = [], [], []
    for r in rows:
        law = c_action_law(r["probs"].get(method))
        laws.append((r["id"], r["verdict"], law))
        stats[r["verdict"]] += 1
        if r["verdict"] in ("OVER", "UNDER"):
            strength = method.split("_")[0]
            if strength in STRENGTHS:
                point = r["points"].get(strength)
                if point is not None:
                    residuals.append(point - r["actual"])
        if law is None:
            continue
        if law.push != 0:
            raise ValueError("The H1 half-point panel contains positive push mass")
        pick = direction(law.over)
        stats[pick] += 1
        if r["y"] is not None:
            full.append((law.over, r["y"]))
            if pick != "abstain":
                stats[pick + ("_wins" if (pick == "over") == bool(r["y"]) else "_losses")] += 1
    score = probability_scores(laws, convention=BINARY_DECISIVE)
    return {
        "eligible": len(rows), "available": score["forecast_available"], "unavailable": score["forecast_unavailable"],
        "known": score["scoreable_outcomes"], "scored": score["graded"], "unknown": stats["UNKNOWN"],
        "dnp": stats["DNP"], "push": stats["PUSH"], "venue_void": None, "qualified_venue_action": None,
        "forecast_coverage": score["forecast_coverage"], "outcome_coverage": score["outcome_coverage"],
        "games": len({r["g"] for r in rows}), "scored_games": len({r["g"] for r in rows if r["y"] is not None and r["probs"].get(method) is not None}),
        "brier_binary": score["brier"], "brier_ternary_sum": 2 * score["brier"] if full else None,
        "log_loss": score["log_loss"] if score["log_loss_state"] == "finite" else None,
        "log_state": score["log_loss_state"], "zero_actual_mass": score["zero_actual_mass"],
        "mean_over": mean(p for p, _ in full) if full else None,
        "observed_over": mean(y for _, y in full) if full else None,
        "over_wins": stats["over_wins"], "over_losses": stats["over_losses"],
        "under_wins": stats["under_wins"], "under_losses": stats["under_losses"],
        "ties_abstained": stats["abstain"], "point_mae": mean(map(abs, residuals)) if residuals else None,
    }


def verify_panel(calc, expected):
    for key, other in (("eligible", "eligible"), ("available", "available"), ("scored", "known"),
                       ("unknown", "eligible_unknown"), ("brier_binary", "Brier"), ("log_loss", "log_loss"),
                       ("zero_actual_mass", "endpoint_contradictions")):
        close(calc[key], expected[other])
    for side in ("over", "under"):
        for state in ("wins", "losses"):
            close(calc[side + "_" + state], expected[side][state])


def panels(all_rows, prior, strata):
    groups = defaultdict(list)
    for r in all_rows:
        groups[r["k"]].append(r)
    scores = []
    for e in prior:
        method, category, w = e["method"], e["category"], e["week"]
        rows = [r for r in groups[category] if w == "all" or r["week"] == w]
        s = score_panel(rows, method)
        verify_panel(s, e)
        scores.append({"season": 2026, "week": str(w), "category": category, "model": method, **s})
    stratum_scores = []
    for e in strata:
        method, cat, split, val = e["method"], e["category"], e["split"], e["value"]
        rows = [r for r in groups[cat] if (r["calibration"][method.split("_")[0]] if split == "contribution"
                                          else r[split]) == val]
        s = score_panel(rows, method)
        verify_panel(s, e)
        stratum_scores.append({"season": 2026, "period": "W9–12", "category": cat, "model": method,
                               "context_type": split, "group": val, **s})
    return scores, stratum_scores


def paired_panels(all_rows, previous):
    """Calculate pairwise point and missing-outcome bounds; retain B-reviewed C cluster intervals."""
    out = []
    for rec in previous:
        a, b, cat = rec["candidate"], rec["control"], rec["category"]
        differences, lows, highs = [], [], []
        for r in all_rows:
            if r["k"] != cat or r["probs"].get(a) is None or r["probs"].get(b) is None:
                continue
            p, q = c_action_law(r["probs"][a]).over, c_action_law(r["probs"][b]).over
            d = [(p-y)**2 - (q-y)**2 for y in (0, 1)]
            if r["y"] is not None:
                differences.append(d[r["y"]])
            elif r["verdict"] == "UNKNOWN":
                lows.append(min(d))
                highs.append(max(d))
        n = len(differences)
        delta = ratio(fsum(differences), n)
        lo, hi = [ratio(fsum(differences + v), n + len(v)) for v in (lows, highs)]
        close(n, rec["n"])
        close(delta, rec["delta_Brier"])
        close(lo, rec["Brier_sensitivity"][0])
        close(hi, rec["Brier_sensitivity"][1])
        ci = rec["Brier_CI95"] or (None, None)
        out.append({"category": cat, "model": a, "control": b, "scored": n, "games": rec["games"],
                    "delta_brier": delta, "ci_low": ci[0], "ci_high": ci[1], "paired_unknown": len(lows),
                    "unknown_bound_low": lo, "unknown_bound_high": hi, "delta_log_loss": rec["delta_log_loss"],
                    "direction_difference": rec["delta_hit_rate"], "disagreements": rec["direction_disagreements"]})
    return out


def cluster_interval(cells, replicates=500):
    """Resample whole represented games within week. Report descriptive percentile bounds."""
    if len(cells) < 2:
        return None, None
    strata = defaultdict(list)
    for (week, _), v in sorted(cells.items()):
        strata[week].append(v)
    if (all(len(games) == 1 for games in strata.values()) or
            len({hit / n for hit, n in cells.values()}) < 2):
        return None, None
    rng = Random(20261203)
    boots = []
    for _ in range(replicates):
        hits = n = 0
        for games in strata.values():
            for h, k in rng.choices(games, k=len(games)):
                hits += h
                n += k
        if n:
            boots.append(hits/n)
    boots.sort()
    return (boots[int(.025*(len(boots)-1))], boots[int(.975*(len(boots)-1))]) if boots else (None, None)


def confidence_groups(groups):
    """Groups contain (case, side probability, side truth or None). Empty bins remain visible."""
    result = []
    for (cohort, method, side, cat), cases in sorted(groups.items()):
        buckets = [[] for _ in CONFIDENCE[1:]]
        for case in cases:
            p = case[1]
            idx = next((i for i, upper in enumerate(CONFIDENCE[1:]) if p < upper), len(buckets)-1)
            buckets[idx].append(case)
        for i, bucket in enumerate(buckets):
            evaluated = [(r, p, y) for r, p, y in bucket if y is not None]
            counts = Counter(r["verdict"] for r, _, _ in bucket)
            cells = defaultdict(lambda: [0, 0])
            for r, _, y in evaluated:
                cell = cells[(r["week"], r["g"])]
                cell[0] += y
                cell[1] += 1
            hits, n = sum(y for _, _, y in evaluated), len(evaluated)
            observed = ratio(hits, n)
            expected = mean(p for _, p, _ in evaluated) if n else None
            lo, hi = cluster_interval(cells)
            result.append({
                "cohort": cohort, "model": method, "side": side, "category": cat,
                "lower": CONFIDENCE[i], "upper": CONFIDENCE[i+1], "n": n, "available": len(bucket),
                "hits": hits, "unknown": counts["UNKNOWN"], "dnp": counts["DNP"],
                "games": len({r["g"] for r, _, _ in bucket}), "weeks": len({r["week"] for r, _, _ in bucket}),
                "scored_games": len(cells), "scored_weeks": len({w for w, _ in cells}), "mean_probability": expected,
                "observed_rate": observed, "calibration_gap": observed - expected if n else None,
                "ci_low": lo, "ci_high": hi,
                "ci_state": "Game-cluster percentile" if lo is not None else "Insufficient cluster variation",
                "resolution_bound_low": ratio(hits, n + counts["UNKNOWN"]),
                "resolution_bound_high": ratio(hits + counts["UNKNOWN"], n + counts["UNKNOWN"]),
                "status": "Exposed replay" if bucket else "Empty bin",
            })
    return result


def outcome_confidence(all_rows, selected):
    groups = defaultdict(list)
    for r in all_rows:
        for method in [s + "_" + level for s in STRENGTHS for level in ("cal", "raw")]:
            for side in ("under", "over"):
                group = groups["All available external offers", method, side, r["k"]]
                if (probs := r["probs"].get(method)) is not None:
                    truth = None if r["y"] is None else int(r["y"] == int(side == "over"))
                    group.append((r, getattr(c_action_law(probs), side), truth))
    for item in selected:
        if item["method"] == "website":
            continue
        for i in item["ids"]:
            r = all_rows[i]
            side = item["side"]
            prob = getattr(c_action_law(r["probs"][item["method"].split("_")[0] + "_cal"]), side)
            truth = None if r["y"] is None else int(r["y"] == int(side == "over"))
            groups["Frozen Top 12 selections", item["method"], side, "All"].append((r, prob, truth))
    return confidence_groups(groups)

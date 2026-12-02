"""Matched, development-exposed evaluations for immutable Website research panels."""
from __future__ import annotations

from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
import random
from statistics import fmean
from zipfile import ZipFile

from .reproduce_inputs import PANEL_REF, REVIEW_REF
from .reproduce_rates import EXPOSURES, numeric


def alpha_point(category, base, factor, alpha):
    if category not in EXPOSURES:
        raise ValueError("the Classic multiplier applies only to ordinary numerical categories")
    if type(alpha) not in (int, float) or alpha not in (0, .5, 1):
        raise ValueError("unregistered strength")
    if not numeric(base) or not numeric(factor):
        return None
    if not .75 <= factor <= 1.25 or round(factor, 3) != factor:
        raise ValueError("unqualified saved Classic factor")
    if category in ("pass_att", "pass_cmp", "pass_td", "pass_int", "rush_att", "rec") and base < 0:
        return None
    effective = round(max(.75, min(1.25, 1 + alpha * (factor - 1))), 3)
    return round(base * effective, 2)


def metrics(rows, arm):
    known = [r for r in rows if numeric(r["actual"]) and numeric(r[arm])]
    errors = [r[arm] - r["actual"] for r in known]
    return {
        "eligible": len(rows), "known": len(known), "games": len({r["event"] for r in known}),
        "missing_actual": sum(r["actual"] is None and r["grade"] != "dnp" for r in rows),
        "dnp": sum(r["grade"] == "dnp" for r in rows),
        "abstained": sum(r[arm] is None for r in rows),
        "mae": fmean(map(abs, errors)) if errors else None,
        "rmse": math.sqrt(fmean(e * e for e in errors)) if errors else None,
        "bias": fmean(errors) if errors else None,
    }


def cluster_mae_interval(rows, arm, baseline, draws=1000, seed=20261202):
    groups = defaultdict(list)
    for row in rows:
        y = row["actual"]
        if numeric(y) and numeric(row[arm]) and numeric(row[baseline]):
            groups[row["event"]].append(abs(row[arm] - y) - abs(row[baseline] - y))
    if len(groups) < 2:
        return None
    game_sums = [(sum(groups[k]), len(groups[k])) for k in sorted(groups)]
    rng = random.Random(seed)
    values = []
    for _ in range(draws):
        sample = rng.choices(game_sums, k=len(game_sums))
        values.append(sum(x for x, _ in sample) / sum(n for _, n in sample))
    values.sort()
    return {"games": len(groups), "draws": draws, "seed": seed,
            "low": values[math.floor(.025 * (draws - 1))],
            "high": values[math.ceil(.975 * (draws - 1))]}


def settlement(side, actual, line, state):
    if state == "dnp":
        return "dnp"
    if not numeric(actual) or not numeric(line):
        return "unresolved"
    if actual == line:
        return "push"
    return "hit" if (actual > line) == (side == "over") else "miss"


def statistical_tickets(inputs, artifact):
    review = inputs.read(REVIEW_REF, "NATIVE_LIST_REVIEW.json")
    published = {(p["week"], p["arm"], p["side"]): p for p in review["snapshots"]
                 if p["lane"] == "COMMON" and p["tier"] == "ORIGINAL_INPUT"
                 and p["arm"] in ("0", "0.5", "1") and 9 <= p["week"] <= 12}
    if len(published) != 24:
        raise ValueError("incomplete reviewed lists")
    counts = []
    if artifact:
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != review["artifact_SHA256"]:
            raise ValueError("invalid workflow artifact")
        with ZipFile(artifact) as archive:
            for name, digest in review["member_hashes"].items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise ValueError("review member digest mismatch")
            def unpack(name):
                return json.loads(gzip.decompress(archive.read(name + ".json.gz")))
            lists, graded, cases = unpack("lists"), unpack("graded-lists"), unpack("graded-cases")
        def list_key(r):
            return r["origin"], r["arm"], r["side"]
        def point_key(r):
            return r["origin"], r["g"], r["p"], r["k"]
        frozen = {list_key(r): r for r in lists}
        lookup = {point_key(r): r for r in cases}
        if len(lookup) != len(cases) or len(frozen) != len(lists):
            raise ValueError("duplicate opportunity or list")
        for row in graded:
            key = row["week"], row["arm"], row["side"]
            if key not in published or row["lane"] != "COMMON" or row["tier"] != "ORIGINAL_INPUT":
                continue
            original = frozen[list_key(row)]["picks"]
            grades = []
            for saved, pick in zip(original, row["picks"], strict=True):
                if any(pick[k] != v for k, v in saved.items()):
                    raise ValueError("graded list differs from the frozen order, identity or terms")
                case = lookup[(row["origin"], pick["game_id"], pick["player_id"], pick["key"])]
                if (case["line"] != pick["line"] or case["book"] != pick["line_from"]
                        or pick["direction"] != row["side"]):
                    raise ValueError("selected offer mismatch")
                grade = settlement(row["side"], case["actual"], case["line"], case["participation"])
                if grade != pick["result"]:
                    raise ValueError("selected statistical grade mismatch")
                grades.append(grade)
            ref = published[key]
            # The B artifact sometimes uses uppercase DNP in descriptive text only.
            if dict(Counter(grades)) != ref["record"] or len(grades) != 12:
                raise ValueError("weekly controls differ from independent review")
            if row["side"] == "under" and grades[:6] != ref["first_six"]:
                raise ValueError("first-six order or outcome mismatch")
            counts.append(ticket_row(*key, grades, "verified from frozen ticket and graded NFL cases", ref))
    else:
        for key, ref in published.items():
            row = dict(week=key[0], strength=key[1], side=key[2], **ref["record"],
                       selected=ref["selected"], membership_sha256=ref["order_sha256"],
                       status="independent review aggregate")
            if "first_six" in ref:
                prefix = ref["first_six"]
                row.update(first_six_hit=prefix.count("hit"), all_six_hit=all(g == "hit" for g in prefix))
            counts.append(row)
    if len(counts) != 24:
        raise ValueError("incomplete completed ticket review")
    return sorted(counts, key=lambda r: (r["week"], r["strength"], r["side"]))


def ticket_row(week, strength, side, grades, status, ref):
    tally = Counter(grades)
    return dict(week=week, strength=strength, side=side, selected=len(grades),
                **{g: tally[g] for g in ("hit", "miss", "push", "unresolved", "dnp")},
                first_six_hit=grades[:6].count("hit"),
                first_six_miss=grades[:6].count("miss"),
                first_six_unresolved=grades[:6].count("unresolved"), first_six_dnp=grades[:6].count("dnp"),
                first_six_push=grades[:6].count("push"),
                all_six_hit=all(g == "hit" for g in grades[:6]), status=status,
                membership_sha256=ref["order_sha256"])


def model_for(week):
    if week <= 7:
        return "unknown tag · build e69198517438"
    return "sleeper-matchup-classic-fg-identity-v1" if week == 8 else "sleeper-matchup-classic-presence-strict-v2"


def provider_panels(inputs, factor_lookup):
    """Return literal provider + factor rows. Keep rejected opportunities in the receipt."""
    adjudications = inputs.read(PANEL_REF, "OUTCOME_BINDINGS.json")
    panel, counts = [], Counter()
    for week in range(6, 13):
        points = inputs.read(PANEL_REF, f"W{week:02}_POINTS.json")
        native = inputs.read(PANEL_REF, f"W{week:02}_NATIVE.json")
        bound = {}
        for source in adjudications[str(week)].values():
            for binding in source["bindings"]:
                key = tuple(binding["key"])
                if key in bound:
                    raise ValueError("duplicate adjudication")
                bound[key] = binding
        seen = set()
        for point, answer in zip(points, native, strict=True):
            key = tuple(point[:3])
            if key != tuple(answer[:3]) or key in seen:
                raise ValueError("misaligned or duplicate provider case")
            seen.add(key)
            event, player, category = key
            counts["frame"] += 1
            if point[3] != "ok":
                counts["nonliteral"] += 1
                continue
            p0, ph, pf = [alpha_point(category, point[4], point[5], alpha) for alpha in (0, .5, 1)]
            if [p0, ph, pf] != point[6:9]:
                raise ValueError("strength arithmetic failed pinned point parity")
            counts["literal"] += 1
            raw = answer[4] if answer[3] == "explicit_native" and numeric(answer[4]) else None
            if raw is not None:
                counts["native_known"] += 1
            actual, grade = raw, "native" if raw is not None else "unknown"
            binding = bound.get(key)
            if binding:
                if raw != binding["native"]:
                    raise ValueError("verified supplement conflicts with native outcome")
                value = binding["verified"]
                if value == "dnp":
                    actual, grade = None, "dnp"
                elif numeric(value):
                    actual, grade = value, "verified"
                else:
                    raise ValueError("unrecognized verified outcome state")
            counts["adjudicated_known" if actual is not None else grade] += 1
            oar, v0 = factor_lookup.get((week, *key), (None, None))
            pilot = math.floor(point[4] * oar * 100 + .5) / 100 if oar is not None and category == "pass_yd" else None
            panel.append(dict(week=week, event=event, player_id=player, category=category, grade=grade,
                              book=point[9], line=point[10], none=p0, half=ph, full=pf, actual=actual,
                              native=raw, pilot=pilot, v0=round(point[4] * v0, 2) if v0 is not None else p0,
                              v0_supported=v0 is not None, pilot_factor=oar if category == "pass_yd" else None))
        if set(bound) - seen:
            raise ValueError("adjudication outside the original frame")
    return panel, dict(counts)


def evaluation_tables(panel):
    metrics_table = []
    for cohort, picks, arms in (
        ("Literal provider · adjudicated", panel, ("none", "half", "full")),
        ("v0 native W9–12 · provider fallback", [dict(p, actual=p["native"], grade="native" if p["native"] is not None else "unknown")
                                                  for p in panel if p["week"] >= 9], ("none", "half", "full", "v0")),
    ):
        groups = defaultdict(list)
        for row in picks:
            groups[(model_for(row["week"]), row["week"], row["category"])].append(row)
            groups[(model_for(row["week"]), None, row["category"])].append(row)
        for (model, week, category), rows in groups.items():
            for arm in arms:
                metrics_table.append(dict(cohort=cohort, model=model, arm=arm, category=category,
                                          week=week, **metrics(rows, arm),
                                          fallback=sum(not x["v0_supported"] for x in rows) if arm == "v0" else None))
    possible = [dict(p, actual=p["native"], grade="native" if p["native"] is not None else "unknown")
                for p in panel if p["category"] == "pass_yd"]
    pilot = [r for r in possible if r["pilot"] is not None]
    matched = [r for r in pilot if r["actual"] is not None]
    info = dict(eligible_literal=len(possible), candidate_supported=len(pilot), matched_known=len(matched),
                unsupported=len(possible)-len(pilot), missing_supported_actual=len(pilot)-len(matched),
                denominator="Supported passing-yard point and explicit native outcome",
                game_cluster_interval_pilot_minus_raw=cluster_mae_interval(matched, "pilot", "none"))
    for arm in ("none", "half", "full", "pilot"):
        m = metrics(matched, arm)
        metrics_table.append(dict(cohort="W6–12 passing yards · matched pilot", model="OAR-DIAG-v1",
                                  arm=arm, category="pass_yd", week=None, **m))
        info[arm] = m
    return metrics_table, info


def ordinary_sides(inputs, panel, board_categories):
    """Recompute both own-side decision policies across the complete retained frame."""
    ref = inputs.read(PANEL_REF, "ADJUDICATED_METRICS.json")
    lookup = {(p["week"], p["event"], p["player_id"], p["category"]): p for p in panel}
    groups = defaultdict(Counter)
    for week in range(6, 13):
        for point in inputs.read(PANEL_REF, f"W{week:02}_POINTS.json"):
            event, player, category, _, _, _, _, _, _, book, line = point
            case = lookup.get((week, event, player, category))
            for arm in ("none", "half", "full"):
                for policy, margin in (("strict", 0), ("margin", board_categories[category]["lean"])):
                    if book not in ("dk", "sleeper") or not numeric(line):
                        state = "no_external_line"
                    elif case is None or not numeric(case[arm]):
                        state = "unavailable"
                    else:
                        delta = case[arm] - line
                        side = "over" if delta > margin else "under" if -delta > margin else None
                        if side:
                            grade = settlement(side, case["actual"], line, case["grade"])
                            state = side + "." + ("unknown" if grade == "unresolved" else grade)
                        else:
                            state = "abstain"
                    groups[week, category, arm, policy][state] += 1
    summaries = []
    for documented in ref:
        for source_arm, arm in (("0", "none"), ("0.5", "half"), ("1", "full")):
            for policy in ("strict", "margin"):
                counts = sum((groups[w, documented["category"], arm, policy] for w in documented["weeks"]), Counter())
                if dict(counts) != documented["arms"][source_arm]["directions"][policy]:
                    raise ValueError(f"historical side controls differ: {documented['weeks']} {documented['category']} {arm} {policy}")
                for side in ("over", "under"):
                    row = dict(season=2026, week=documented["week"], period="W" + "–".join(
                               str(x) for x in sorted({min(documented["weeks"]), max(documented["weeks"])})),
                               category=documented["category"], model=model_for(documented["weeks"][0]), arm=arm, policy=policy, side=side,
                               eligible=documented["expected"], literal=documented["available"],
                               abstained=counts["abstain"], missing_external_line=counts["no_external_line"],
                               unavailable=counts["unavailable"], status="retrospective statistical grading")
                    for grade in ("hit", "miss", "push", "dnp", "unknown"):
                        row[grade] = counts[side + "." + grade]
                    row["decided"] = row["hit"] + row["miss"]
                    row["observed_hit_rate"] = row["hit"] / row["decided"] if row["decided"] else None
                    summaries.append(row)
    return summaries

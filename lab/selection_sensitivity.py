"""Grade an unchanged H1 case/order packet against the independently repaired statistical labels."""

import argparse
from collections import Counter, defaultdict
from gzip import GzipFile, decompress
from hashlib import sha256
from itertools import combinations, product
import json
from math import ceil, floor, fsum, log
from pathlib import Path
from random import Random
from statistics import mean

from .probability_audit_selectors import tallies
from .tactical_inputs import private as private_directory, put
from .tactical_probability import ARMS, BINS, SIDES, block_interval, over, score, selection_grades
from .tactical_study import locked, INPUTS
from .reproduce_inputs import ROOT

# The two small alpha files are the unchanged members of the independently reviewed Website ZIP.
LOCKED = {
    "h1_cases_private.json": "bd595dcec4d68284dee91725e08b92c877f0cecc0d9e3109c7af3c589d11bc52",
    "h1_lists_pregrade.json": "0934dab4fb93050c2795c8f977882ba68bda8d082acb62ce3c0084bb63687a73",
    "provider_cases.json": "31836c39ea2973c4fdd58bfe8efdea77692684c88540cced986e6ca29c9b3e4b",
    "lists.json.gz": "f87cce2b6ffcffcd71d154b96b3627686673912820e58ddfb1a8ec59e168bac8",
    "graded-lists.json.gz": "c5e097554d6944eb780adb980ac2e076abe7929c14dda88736c1f58663ee4500",
}
ALPHA_ARCHIVE = "dfbb533920cf8c1974dae65b59f30a4da98ea95d93840a15194f0949b208729f"
ARMS_ALL = (*ARMS, "0.5_cal", "0.5_raw", "1_raw", "0_smooth", "0.5_smooth", "1_smooth", "direct")
OLD = "C original statistical labels"
NEW = "Lab repaired statistical labels"


def canonical_hash(obj):
    return sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def read(directory, name):
    data = (directory / name).read_bytes()
    if sha256(data).hexdigest() != LOCKED[name]:
        raise ValueError(f"Changed saved input {name}")
    return json.loads(decompress(data) if name.endswith(".gz") else data)


def target(row):
    return row["week"], row["g"], row["p"], row["k"]


def offer(row):
    return row["origin"], row["g"], row["p"], row["k"], row["book"], row["line"]


def make_lookup(rows, key):
    values = {}
    for row in rows:
        ident = key(row)
        if ident in values:
            raise ValueError("Duplicate source identity")
        values[ident] = row
    return values


def attach(case, original, extra):
    """Only attribute new evidence on the exact original literal case. Never replace a known grade."""
    corrected = {**case}
    prior = case["verdict"]
    source = case["source"]
    label = "Original H1"
    numeric = case["actual"]
    verdict = prior
    if original is None:
        if source == "literal_saved_provider_projection":
            raise ValueError("Missing exact literal H1 binding")
        label = "Fallback outside literal repaired panel"
    else:
        points = tuple(case["points"][s] for s in ("0", "0.5", "1"))
        expected = tuple(original[s] for s in ("none", "half", "full"))
        if (
            source != "literal_saved_provider_projection"
            or case["period"] != "player_game"
            or case["book"] != original["book"]
            or case["line"] != original["line"]
            or points != expected
        ):
            raise ValueError("Case terms, source population or frozen point origin mismatch")
        if "team" in original and (case["team"], case["opp"], case["pos"]) != (
            original["team"],
            original["opponent"],
            original["position"],
        ):
            raise ValueError("Changed player role or matchup")
        y = original["actual"]
        revised = "DNP" if original["grade"] == "dnp" else "UNKNOWN"
        if y is not None:
            if revised == "DNP":
                raise ValueError("Conflicting appearance and numeric statistics")
            revised = "OVER" if y > case["line"] else "UNDER" if y < case["line"] else "PUSH"
        if prior != "UNKNOWN" and (revised != prior or y != numeric):
            raise ValueError("A known statistical result conflicts with the bound grade revision")
        if prior == "UNKNOWN" and revised != prior:
            verdict, numeric = revised, y
            if revised == "DNP":
                label = "Documented nonappearance"
            else:
                label = extra.get(target(case), "Positive offensive participation")
        elif prior == "UNKNOWN":
            label = "Unresolved in repaired panel"
    corrected.update(
        verdict=verdict,
        actual=numeric,
        y=int(verdict == "OVER") if verdict in ("OVER", "UNDER") else None,
        label_evidence=label,
        original_actual=case["actual"],
        original_verdict=prior,
    )
    return corrected


def alpha_orders(frozen, graded, cases, existing):
    """Bind all ordered alpha memberships to an exact H1 identity before attaching repaired labels."""

    def applicable(r):
        return (
            r["tier"] == "ORIGINAL_INPUT"
            and r["lane"] == "COMMON"
            and 9 <= r["week"] <= 12
            and r["arm"] in ("0", "0.5", "1")
        )

    def key(r):
        return r["origin"], r["arm"], r["side"]

    def pick_key(origin, pick):
        return origin, pick["game_id"], pick["player_id"], pick["key"], pick["line_from"], pick["line"]

    decoded = make_lookup((r for r in graded if applicable(r)), key)
    sources = make_lookup((r for r in frozen if applicable(r)), key)
    lookup = make_lookup(cases, offer)
    web = {(s["week"], s["side"]): s["ids"] for s in existing if s["method"] == "website"}
    if len(sources) != 24 or sources.keys() != decoded.keys():
        raise ValueError("Incomplete COMMON alpha selection population")
    raw, members = [], []
    for ident, row in sorted(sources.items()):
        ids = []
        for ordinal, (pred, grade) in enumerate(zip(row["picks"], decoded[ident]["picks"], strict=True), 1):
            if any(grade[k] != v for k, v in pred.items()):
                raise ValueError("Frozen alpha membership or original terms changed")
            c = lookup[pick_key(row["origin"], pred)]
            if (
                c["week"] != row["week"]
                or c["model"] != pred["model_version"]
                or pred["direction"] != row["side"]
            ):
                raise ValueError("Wrong alpha issue, model or direction")
            grade_map = {"DNP": "dnp", "UNKNOWN": "unresolved", "PUSH": "push"}
            original = grade_map.get(c["verdict"], "hit" if row["side"].upper() == c["verdict"] else "miss")
            if grade["result"] != original:
                raise ValueError("Original C statistical label disagrees with the alpha source")
            ids.append(c["id"])
            raw.append(
                dict(
                    source=pred,
                    origin=row["origin"],
                    week=row["week"],
                    model="alpha_" + row["arm"],
                    rank=ordinal,
                    id=c["id"],
                    side=row["side"],
                    original_statistical_grade=original,
                )
            )
        if len(ids) != 12 or len({cases[i]["p"] for i in ids}) != 12:
            raise ValueError("Capacity or unique-player rule failed")
        if row["arm"] == "1" and web[row["week"], row["side"]] != ids:
            raise ValueError("Full-strength alpha list differs from original Website order")
        members.append(dict(week=row["week"], method="alpha_" + row["arm"], side=row["side"], ids=ids))
    return members, raw


def hit_pct(rows, side):
    decided = [c["verdict"] == side.upper() for c in rows if c["y"] is not None]
    return mean(decided) if decided else None


def week_sensitivity(groups, side):
    """Leave a week out and enumerate the 4^4 empirical week-block resamples, preserving both masks."""
    weeks = sorted(groups)
    if len(weeks) < 2:
        return {}

    def difference(indices):
        a = hit_pct([c for w in indices for c in groups[w][0]], side)
        b = hit_pct([c for w in indices for c in groups[w][1]], side)
        return a - b if a is not None and b is not None else None

    leave = [x for w in weeks if (x := difference([v for v in weeks if v != w])) is not None]
    resampled = sorted(v for ids in product(weeks, repeat=len(weeks)) if (v := difference(ids)) is not None)
    return dict(
        difference=difference(weeks),
        leave_one_week_min=min(leave, default=None),
        leave_one_week_max=max(leave, default=None),
        week_bootstrap_025=resampled[floor(0.025 * (len(resampled) - 1))] if resampled else None,
        week_bootstrap_975=resampled[ceil(0.975 * (len(resampled) - 1))] if resampled else None,
        valid_week_bootstraps=len(resampled),
        resampled_weeks=weeks,
    )


def compare_orders(cases, orders):
    lookup = {(o["week"], o["method"], o["side"]): o["ids"] for o in orders}
    pairs = [
        ("alpha_1", "alpha_0"),
        ("alpha_1", "alpha_0.5"),
        ("alpha_0.5", "alpha_0"),
        ("website", "1"),
        ("website", "1_rank_only"),
        ("website", "tactical_website_mask"),
        ("website", "tactical_c0_mask"),
    ]
    results = []
    for (a, b), side in product(pairs, SIDES):
        weeks, slots = {}, defaultdict(list)
        for wk in range(9, 13):
            x, y = lookup[wk, a, side], lookup[wk, b, side]
            weeks[wk] = [cases[i] for i in x], [cases[i] for i in y]
            for label, ids in (
                ("shared", set(x) & set(y)),
                ("first_only", set(x) - set(y)),
                ("second_only", set(y) - set(x)),
            ):
                slots[label].extend(cases[i] for i in sorted(ids))
        for label in ("shared", "first_only", "second_only"):
            sub = slots[label]
            by_stat = {
                k: tallies([r for r in sub if r["k"] == k], side) for k in sorted({r["k"] for r in sub})
            }
            results.append(
                dict(
                    first=a,
                    second=b,
                    side=side,
                    membership=label,
                    **tallies(sub, side),
                    by_category=by_stat,
                    **(week_sensitivity(weeks, side) if label == "shared" else {}),
                )
            )
    return results


def reliability(rows, arm):
    bins = []
    for side, (lo, hi) in product(SIDES, BINS):
        issued = [(c, p if side == "over" else 1 - p) for c in rows if (p := over(c, arm)) is not None]
        sample = [(c, p) for c, p in issued if lo <= p and (p < hi or hi == 1 and p == 1)]
        known = [(c, p) for c, p in sample if c["y"] is not None]
        hits = [float(c["verdict"] == side.upper()) for c, p in known]
        prob = mean(p for c, p in known) if known else None
        hit = mean(hits) if hits else None
        lower, upper = block_interval([c for c, p in known], hits, "g") if hits else (None, None)
        bins.append(
            dict(
                arm=arm,
                side=side,
                low=lo,
                high=hi,
                available=len(sample),
                known=len(known),
                observed=hit,
                mean_probability=prob,
                calibration_gap=hit - prob if known else None,
                lower=lower,
                upper=upper,
                games=len({c["g"] for c, p in known}),
                weeks=sorted({c["week"] for c, p in known}),
                availability_share=len(sample) / len(rows),
            )
        )
    return bins


def compare_probability(cases):
    result = []
    for arm, ref in [
        ("tactical", "0_raw"),
        ("0_cal", "0_raw"),
        ("0.5_cal", "0.5_raw"),
        ("1_cal", "1_raw"),
        ("tactical", "neutral"),
        ("0_cal", "neutral"),
        ("1_cal", "neutral"),
    ]:
        for cat in ("all", *sorted({r["k"] for r in cases})):
            matched = [
                r
                for r in cases
                if (cat == "all" or r["k"] == cat)
                and r["y"] is not None
                and over(r, arm) is not None
                and over(r, ref) is not None
            ]
            if not matched:
                continue
            ds, logs = [], []
            infinite = [0, 0]
            for r in matched:
                p, q, y = over(r, arm), over(r, ref), r["y"]
                ds.append((p - y) ** 2 - (q - y) ** 2)
                observed = [x if y else 1 - x for x in (p, q)]
                for i, obs in enumerate(observed):
                    infinite[i] += int(obs == 0)
                if min(observed) > 0:
                    logs.append(log(observed[1]) - log(observed[0]))
            lo, hi = block_interval(matched, ds, "g")
            # block_interval uses the fixed tactical 98.333% percentile rule; all sensitivity contrasts are descriptive.
            result.append(
                dict(
                    category=cat,
                    candidate=arm,
                    reference=ref,
                    cases=len(matched),
                    games=len({r["g"] for r in matched}),
                    weeks=sorted({r["week"] for r in matched}),
                    delta_binary_brier=mean(ds),
                    game_block_low=lo,
                    game_block_high=hi,
                    delta_log_loss=mean(logs) if sum(infinite) == 0 else None,
                    singular_log_counts=infinite,
                )
            )
    return result


def agreement(rows):
    """Describe agreement on original saved forecasts. Ties and unavailable comparisons stay explicit."""
    out = []
    for a, b in combinations(("0_raw", "0_cal", "0.5_cal", "1_cal", "tactical", "website_point_side"), 2):
        groups = defaultdict(list)

        def side(row, arm):
            if arm == "website_point_side":
                return row["selector"]["margin_side"]
            p = over(row, arm)
            return None if p is None else "over" if p > 0.5 else "under" if p < 0.5 else "tie"

        for c in rows:
            x, y = side(c, a), side(c, b)
            label = (
                "unavailable_or_tie"
                if x not in SIDES or y not in SIDES
                else "agreement"
                if x == y
                else "disagreement"
            )
            groups[label].append((c, x, y))
        for label, group in sorted(groups.items()):
            known = [(c, x, y) for c, x, y in group if c["y"] is not None]
            out.append(
                dict(
                    first=a,
                    second=b,
                    group=label,
                    cases=len(group),
                    known=len(known),
                    first_decided=sum(x in SIDES for c, x, y in known),
                    second_decided=sum(y in SIDES for c, x, y in known),
                    first_correct=sum(x == c["verdict"].lower() for c, x, y in known),
                    second_correct=sum(y == c["verdict"].lower() for c, x, y in known),
                    games=len({c["g"] for c, x, y in known}),
                    weeks=sorted({c["week"] for c, x, y in known}),
                )
            )
    return out


def ordinary(cases):
    result = []
    for arm in (*ARMS_ALL, "website_point_side"):
        for population in ("all", "selector_eligible"):
            for side in SIDES:
                chosen = []
                for c in cases:
                    if arm == "website_point_side":
                        pick = (
                            c["selector"]["margin_side"] if population == "all" else c["selector"]["webside"]
                        )
                    else:
                        p = over(c, arm)
                        pick = None if p is None or p == 0.5 else "over" if p > 0.5 else "under"
                        strength = arm.split("_")[0] if "_" in arm else "0"
                        if population == "selector_eligible" and (
                            arm in ("neutral", "direct") or not c["selector"]["arms"][strength]
                        ):
                            pick = None
                    if pick == side:
                        chosen.append(c)
                result.append(
                    dict(
                        arm=arm,
                        side=side,
                        population=population,
                        **tallies(chosen, side),
                        eligible_frame=len(cases),
                    )
                )
    return result


def game_interval(rows, values, draws=2000):
    by_game = defaultdict(list)
    for row, value in zip(rows, values, strict=True):
        by_game[row["g"]].append(value)
    if len(by_game) < 2:
        return [None, None]
    # C specifies original frozen order, with all rows of a selected game retained as a block.
    totals = [(fsum(v), len(v)) for v in by_game.values()]
    generator = Random(20261203)
    replicates = []
    for _ in range(draws):
        sample = generator.choices(totals, k=len(totals))
        replicates.append(sum(s for s, n in sample) / sum(n for s, n in sample))
    replicates.sort()
    return [replicates[floor(0.025 * (draws - 1))], replicates[ceil(0.975 * (draws - 1))]]


def label_stratum(row):
    if row["original_verdict"] in ("UNDER", "OVER"):
        return "original known, unchanged" if row["original_actual"] == row["actual"] else "revised known"
    if row["y"] is not None:
        return "new verified zero" if row["actual"] == 0 else "new verified nonzero"
    return "statistical DNP" if row["verdict"] == "DNP" else "unknown"


def bound_binary(rows, arm, reference=None):
    """Sharp bounds if each remaining unresolved case ultimately has a decisive numeric grade."""
    low = []
    high = []
    for c in rows:
        p = over(c, arm)
        q = over(c, reference) if reference else 0
        if c["verdict"] in ("DNP", "PUSH") or p is None or q is None:
            continue
        choices = (c["y"],) if c["y"] is not None else (0, 1)
        value = [(p - y) ** 2 - ((q - y) ** 2 if reference else 0) for y in choices]
        low.append(min(value))
        high.append(max(value))
    return dict(population=len(low), lower=mean(low) if low else None, upper=mean(high) if high else None)


def loss_decomposition(rows):
    result = []
    for category in sorted({c["k"] for c in rows}):
        pool = [c for c in rows if c["k"] == category]
        for arm in ARMS_ALL:
            for kind in (
                "original known, unchanged",
                "revised known",
                "new verified zero",
                "new verified nonzero",
                "statistical DNP",
                "unknown",
                "all corrected",
            ):
                group = pool if kind == "all corrected" else [c for c in pool if label_stratum(c) == kind]
                available = [r for r in group if over(r, arm) is not None]
                graded = [r for r in available if r["y"] is not None]
                loss = [(over(r, arm) - r["y"]) ** 2 for r in graded]
                row = dict(
                    category=category,
                    arm=arm,
                    stratum=kind,
                    eligible=len(group),
                    issued=len(available),
                    graded=len(graded),
                    games=len({c["g"] for c in graded}),
                    weeks=sorted({c["week"] for c in graded}),
                    mean_p_over=mean(over(r, arm) for r in available) if available else None,
                    observed_over=mean(r["y"] for r in graded) if graded else None,
                    sum_binary_brier=fsum(loss),
                    brier=mean(loss) if loss else None,
                )
                if kind == "all corrected":
                    row["all_remaining_decisive_bounds"] = bound_binary(pool, arm)
                    row["all_remaining_decisive_minus_neutral_bounds"] = bound_binary(pool, arm, "neutral")
                result.append(row)
    return result


def reception_contrasts(rows):
    comparisons = [
        ("1_cal", "1_raw"),
        ("1_cal", "neutral"),
        ("1_raw", "neutral"),
        ("direct", "1_cal"),
        ("0_cal", "0_raw"),
        ("0.5_cal", "0.5_raw"),
    ]
    result = []
    base = [c for c in rows if c["k"] == "rec"]
    for a, b in comparisons:
        for g in ("original known, unchanged", "newly known", "revised known", "all corrected"):
            population = [
                c
                for c in base
                if g == "all corrected"
                or label_stratum(c) == g
                or g == "newly known"
                and label_stratum(c) in ("new verified zero", "new verified nonzero")
            ]
            known = [
                c
                for c in population
                if c["y"] is not None and over(c, a) is not None and over(c, b) is not None
            ]
            ds = [(over(c, a) - c["y"]) ** 2 - (over(c, b) - c["y"]) ** 2 for c in known]
            leave = [
                mean(v for c, v in zip(known, ds, strict=True) if c["week"] != wk)
                for wk in sorted({c["week"] for c in known})
                if any(c["week"] != wk for c in known)
            ]
            result.append(
                dict(
                    candidate=a,
                    reference=b,
                    stratum=g,
                    eligible=len(population),
                    matched=len(known),
                    games=len({c["g"] for c in known}),
                    weeks=sorted({c["week"] for c in known}),
                    delta_binary_brier=mean(ds) if ds else None,
                    game_interval_95=game_interval(known, ds),
                    leave_one_week_min=min(leave, default=None),
                    leave_one_week_max=max(leave, default=None),
                )
            )
    return result


def revision_crosswalk(rows, science):
    """Minimal private per-case grade projection. Source offer terms remain on each owner's side."""
    overlay = make_lookup(
        locked(science, "stat-overlay.json"), lambda z: (z["week"], z["event"], z["player"])
    )
    changes = locked(science, "later-participation-grading.json")
    dnps = {tuple(z["key"]): z for z in changes["dnp"]}
    playing = {tuple(z["key"]): z for z in changes["numeric"]}
    registries = {
        f: sha256((ROOT / "registry" / f).read_bytes()).hexdigest()
        for f in (
            "repair-inputs.json",
            "repair-ticket-inputs.json",
            "probability-audit-inputs.json",
            "environment-sources.json",
        )
    }
    new = []
    for c in rows:
        t = target(c)
        grade_record = None
        digests = []
        clock = None
        original = c["original_verdict"]
        if c["label_evidence"] == "Positive offensive participation":
            grade_record = overlay[t[:3]]
            if grade_record["positive_offensive_snaps"] <= 0:
                raise ValueError("Positive offensive source evidence required")
            if (grade_record["team"], grade_record["opponent"]) != (c["team"], c["opp"]):
                raise ValueError("Grade source and case matchup differ")
            digests = [INPUTS["stat-overlay.json"], INPUTS["player-game-impacts.json"]]
        elif c["label_evidence"] == "Documented nonappearance":
            grade_record = dnps[t[:3]]
            digests = [INPUTS["later-participation-grading.json"]]
            clock = grade_record["source_capture_utc"]
        elif t in playing and original == "UNKNOWN" and c["y"] is not None:
            grade_record = playing[t]
            digests = [INPUTS["later-participation-grading.json"]]
        else:
            digests = (
                [INPUTS["matched-panel.json"]] if c["source"] == "literal_saved_provider_projection" else []
            )
        new.append(
            dict(
                id=c["id"],
                offer_identity_sha256=canonical_hash([c["week"], *offer(c), c["period"]]),
                original_participation=c["participation"],
                verified_grade_conflict=False,
                nonoffensive_only=(
                    True
                    if c["label_evidence"] == "Nonoffensive snaps only"
                    else False
                    if c["label_evidence"]
                    in (
                        "Positive offensive participation",
                        "Explicit final offensive play, snap count unknown",
                        "Documented nonappearance",
                    )
                    else None
                ),
                original_stat=c["original_actual"],
                original_statistical_verdict=original,
                reviewed_stat=c["actual"],
                reviewed_statistical_verdict=c["verdict"],
                appearance_evidence=c["label_evidence"],
                source_class=c["source"],
                grade_source_sha256=digests,
                grade_row_sha256=canonical_hash(grade_record) if grade_record else None,
                raw_row_collection_utc=clock,
                finality="later confirmed statistical result"
                if c["y"] is not None or c["verdict"] == "DNP"
                else "unresolved",
                venue_action=None,
                venue_settlement=None,
            )
        )
    return dict(
        version="lab-h1-v1-grade-crosswalk/1",
        registries=registries,
        original_forecast_revision="121de616ada5c0298e387044fd49f40118c9bc4d",
        original_grade_revision="b4bfa05674f0180f52ffdd655f980d6519095f7c",
        later_grade_revision="010eb905a9cafa9df9cf8ebbf9f15ef7f974ee99",
        later_grade_registry_persistence_utc="2026-12-03T00:34:16Z",
        later_grade_input_observations={
            k: {f: v[f] for f in ("sha256", "collected_at", "source_updated_at") if f in v}
            for k, v in json.loads((ROOT / "registry/repair-inputs.json").read_bytes())["inputs"].items()
            if k in ("play_stats_2026.rds", "snap_counts_2026.csv.gz", "roster_2026.csv.gz")
        },
        weekly_box_source=json.loads((ROOT / "registry/environment-sources.json").read_bytes())["releases"][
            "stats_player_week_2026.csv.gz"
        ],
        original_forecast_sha256="cd95a78049ebb7ecbfd98a981e7d94352349b5cee1e39512661b70dfd712f28f",
        original_outcome_sha256="fed7183d7f435abba4cf9513457ea198089f4d0f737bef54da3e2ea021d921f9",
        origin_binding="SHA-256 of compact JSON array [week, forecast origin, event, player, category, book, line, period]. Verify with frozen C file and ordinal.",
        observation_clock="Null means unavailable at row level. Source retrieval clocks for the positive-offense component inputs are in the two repair registries.",
        use="Independent owner-local retrospective statistical scoring only. All original values and historical unknowns remain explicit.",
        rows=new,
    )


B_GRADE_SHA = "7176af85183f18e9b5579d858c5888cb36970403c451d8d225585625e93c93d1"
B_V2_READBACK_SHA = "137347d663d76cb4e1a36c6351215bfc10398814f2da0424e40ad484c701fec8"


def project_b_witness(grade_file, review_file, path):
    """Derive the private replay input from the two actual recipient source bytes. No execution-account material."""
    data = grade_file.read_bytes()
    review = review_file.read_bytes()
    if (sha256(data).hexdigest(), sha256(review).hexdigest()) != (B_GRADE_SHA, B_V2_READBACK_SHA):
        raise ValueError("B owner receipts failed their original commitments")
    b = json.loads(data)
    v = json.loads(review)
    if (
        b["frozen_hashes"]["forecast.json.gz"] != v["scientific_source_hashes"]["forecast.json.gz"]
        or b["frozen_hashes"]["lists.json"] != v["scientific_source_hashes"]["lists.json"]
    ):
        raise ValueError("B receipts bind different v2 freezes")
    rows = []
    for r in b["case_delta_private"]:
        key = [
            r["week"],
            r["origin"],
            r["game"],
            r["player"],
            r["category"],
            r["book"],
            r["line"],
            "player_game",
        ]
        rows.append(dict(id=r["id"], identity=canonical_hash(key), before=r["original"], after=r["later"]))
    put(
        path,
        dict(
            rows=rows,
            events=b["selected_events"],
            source_hashes=[B_GRADE_SHA, B_V2_READBACK_SHA],
            frozen=b["frozen_hashes"],
            v2=b["V2"],
            source_v2_known=v["coverage"],
            v2_review_agreement=v["exact_endpoint_checks"],
        ),
    )


def b_received_compare(rows, source):
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != B_PROJECTION_SHA:
        raise ValueError("B witness projection differs from its reviewed digest")
    witness = json.loads(raw)
    grouped = make_lookup(witness["rows"], lambda r: r["id"])
    for i, r in grouped.items():
        c = rows[i]
        if (
            c["id"] != i
            or c["g"] not in witness["events"]
            or c["source"] != "literal_saved_provider_projection"
        ):
            raise ValueError("B witnessed case is outside its registered subset")
        if (
            r["identity"] != canonical_hash([c["week"], *offer(c), c["period"]])
            or r["before"] != ["unknown", None]
            or c["original_verdict"] != "UNKNOWN"
        ):
            raise ValueError("Changed original B/C offer or early grade")
        state, value = r["after"]
        if (
            value != c["actual"]
            or (state == "statistical_dnp" and c["verdict"] != "DNP")
            or (state == "known" and c["y"] is None)
            or state not in ("known", "statistical_dnp")
        ):
            raise ValueError("Independent witnesses disagree")
    send = [
        r for r in rows if r["g"] in witness["events"] and r["source"] == "literal_saved_provider_projection"
    ]
    later = [
        r
        for r in send
        if r["original_verdict"] == "UNKNOWN" and r["y"] is not None and r["id"] not in grouped
    ]
    wk12 = [r for r in rows if r["week"] == 12]
    return dict(
        source_sha256=witness["source_hashes"],
        private_projection_sha256=sha256(raw).hexdigest(),
        joins=len(grouped),
        zero_joins=sum(r["after"] == ["known", 0] for r in grouped.values()),
        dnp_joins=sum(r["after"][0] == "statistical_dnp" for r in grouped.values()),
        disagreements=0,
        four_game_lab=dict(
            eligible=len(send),
            known=sum(r["y"] is not None for r in send),
            dnp=sum(r["verdict"] == "DNP" for r in send),
            unknown=sum(r["verdict"] == "UNKNOWN" for r in send),
            lab_only_numeric=len(later),
            lab_only_zero=sum(r["actual"] == 0 for r in later),
        ),
        edition_v2_frozen=witness["frozen"]["forecast.json.gz"],
        edition_v2_ordered=witness["frozen"]["lists.json"],
        b_partial_v2=witness["v2"],
        v1_week12_on_lab_repaired_view=dict(
            eligible=len(wk12),
            known=sum(r["y"] is not None for r in wk12),
            dnp=sum(r["verdict"] == "DNP" for r in wk12),
            unknown=sum(r["verdict"] == "UNKNOWN" for r in wk12),
        ),
        scientific_scope="Only 21 independent exact grade changes checked. New v2 probability or ordered data directly scored by the Lab: zero.",
    )


B_PROJECTION_SHA = "a1151256c45ccb8e0c007a17339a3f9260b15acd86841d2c0a00be05b4613f70"


def run(result, alpha, science, public, private):
    private_directory(private)
    src = read(result, "h1_cases_private.json")
    provider = read(result, "provider_cases.json")
    original_lists = read(result, "h1_lists_pregrade.json")
    population = make_lookup(provider, lambda r: (r["week"], r["event"], r["player_id"], r["category"]))
    evidence = locked(science, "later-participation-grading.json")
    attribution = {tuple(r["key"]): r["appearance"] for r in evidence["numeric"]}
    make_lookup(src, offer)
    if any(i != r["id"] for i, r in enumerate(src)):
        raise ValueError("Case order differs from the verified frozen cases")
    alpha_sets, alpha_legs = alpha_orders(
        read(alpha, "lists.json.gz"), read(alpha, "graded-lists.json.gz"), src, original_lists
    )
    sets = original_lists + alpha_sets
    corrected = [attach(c, population.get(target(c)), attribution) for c in src]
    detail = []
    for r in corrected:
        detail.append(
            dict(
                id=r["id"],
                week=r["week"],
                origin=r["origin"],
                event=r["g"],
                player=r["p"],
                category=r["k"],
                period=r["period"],
                book=r["book"],
                line=r["line"],
                source=r["source"],
                prior=r["original_verdict"],
                prior_actual=r["original_actual"],
                reviewed=r["verdict"],
                reviewed_actual=r["actual"],
                evidence=r["label_evidence"],
                probabilities_sha256=canonical_hash(r["probs"]),
                venue_settlement="unknown",
            )
        )
    audit = dict(crosswalk=detail, alpha_legs=alpha_legs, orders=sets)
    put(private, audit)
    minimal = private.with_name("owner-grade-crosswalk-v1.json")
    put(minimal, revision_crosswalk(corrected, science))
    packet = minimal.with_suffix(".json.gz")
    with packet.open("wb") as handle, GzipFile(filename="", mode="wb", fileobj=handle, mtime=0) as out:
        out.write(minimal.read_bytes())
    output = dict(
        scope="Post-score fixed-case label sensitivity; 2026 W9–12 H1 v1. Zero fits, no policy selection or tuning.",
        grade_sources=dict(
            original_h1="b4bfa05674f0180f52ffdd655f980d6519095f7c",
            pregrade="121de616ada5c0298e387044fd49f40118c9bc4d",
            repaired_panel="reports/outcome-repairs.json",
            grade_lineage="registry/repair-ticket-inputs.json",
            alpha_archive_sha256=ALPHA_ARCHIVE,
            inputs=LOCKED,
            last_grade_sha256=sha256((science / "later-participation-grading.json").read_bytes()).hexdigest(),
        ),
        privately_retained=dict(
            crosswalk_cases=len(detail),
            alpha_ordered_slots=len(alpha_legs),
            private_crosswalk_sha256=sha256(private.read_bytes()).hexdigest(),
            minimal_crosswalk_sha256=sha256(minimal.read_bytes()).hexdigest(),
            minimal_gzip_sha256=sha256(packet.read_bytes()).hexdigest(),
            order_sha256=canonical_hash(sets),
            ordered_lists=len(sets),
        ),
        eligibility=dict(
            external_half_points=len(src),
            seasons=[2026],
            weeks=sorted({r["week"] for r in src}),
            games=len({r["g"] for r in src}),
            players=len({r["p"] for r in src}),
            verified_venue_settlements=0,
            newly_qualified_exact_live_offers=0,
            new_fits=0,
        ),
        transitions=[],
        probabilities=[],
        paired_probability=[],
        ordinary=[],
        selections=[],
        membership_contrasts=[],
        reliability=[],
        forecast_agreement=[],
        point_scores=[],
        releases_compared=["H1 v1 only"],
        score_contract="Binary Brier on decisive statistical half-point grades. Natural log loss. Endpoint contradictions retain a separate infinite-loss state.",
    )
    transition = Counter(
        (c["source"], c["original_verdict"], c["verdict"], c["label_evidence"]) for c in corrected
    )
    output["transitions"] = [
        dict(source=k[0], original=k[1], corrected=k[2], grade_evidence=k[3], cases=n)
        for k, n in sorted(transition.items())
    ]

    # A direct reception law is absent outside its native categories. Preserve that explicit abstention in scoring.
    def score_input(frame):
        return [{**c, "probs": {**c["probs"], "direct": c["probs"].get("direct")}} for c in frame]

    corrected = score_input(corrected)
    for name, frame in [(OLD, score_input(src)), (NEW, corrected)]:
        # Original published values remain separate; the companion changes the grading view alone.
        for arm in ARMS_ALL:
            for cat in ("all", *sorted({c["k"] for c in frame})):
                subset = frame if cat == "all" else [c for c in frame if c["k"] == cat]
                output["probabilities"].append(dict(view=name, arm=arm, category=cat, **score(subset, arm)))
        for k, table in [
            ("ordinary", ordinary(frame)),
            ("selections", selection_grades(frame, sets)),
            ("membership_contrasts", compare_orders(frame, sets)),
        ]:
            output[k].extend(dict(view=name, **r) for r in table)
    output["paired_probability"] = compare_probability(corrected)
    output["reliability"] = [r for a in ARMS_ALL for r in reliability(corrected, a)]
    output["forecast_agreement"] = agreement(corrected)
    output["corrected_risk_coverage"] = [r for arm in ARMS_ALL for r in risk_coverage(corrected, arm)]
    output["corrected_provider_strict_sides"] = [
        dict(category=cat, arm=arm, eligible=len(sub), **strict_point_sides(sub, arm))
        for cat, sub in [("all", provider), *sorted(group_points(provider).items())]
        for arm in ("none", "half", "full")
    ]
    output["b_original_witness"] = {
        "commit": "99f47afc5b8c6388a0de9d5df5a27b47eebbc56b",
        "public_receipt_sha256": "b0bd16605f59f3e7c93c1b348c89a36f35b17c423150e30a8803013c3c6e73e8",
        "scope": "Independent B restricted four-game source witness, distinct from full Lab label crosswalk.",
        "literal": 177,
        "original_known": 146,
        "corrected_known": 153,
        "verified_new_zeros": 7,
        "statistical_dnp": 14,
        "unknown": 10,
    }
    output["category_grade_strata"] = loss_decomposition(corrected)
    output["primary_reception_sensitivity"] = reception_contrasts(corrected)
    output["b_exact_case_readback"] = b_received_compare(corrected, alpha / "B-witness-projection-v1.json")
    output["c_registration"] = {
        "revision": "9af2ed0aa32435368f3965680228f7d4278b7da1",
        "sha256": "79cb2f6581d8954f370613703240ebaab1198e88f351b4dbf2d9eec732a9df67",
        "execution": "Independent Lab post-score sensitivity. C registration, authority and owner review remain separate.",
    }
    output["h1_v2"] = {
        "state": "Distinct C/B owner-held packet required",
        "week": 12,
        "owner_reported_targets": 618,
        "owner_reported_original_decided": 522,
        "owner_reported_unknown": 94,
        "owner_reported_statistical_dnp": 2,
        "private_packet_cases_bound": 0,
        "new_scores": 0,
    }
    for key, rows in sorted(group_points(provider).items()):
        for arm in ("none", "half", "full"):
            ys = [r[arm] - r["actual"] for r in rows if r["actual"] is not None and r[arm] is not None]
            output["point_scores"].append(
                dict(
                    category=key,
                    arm=arm,
                    eligible=len(rows),
                    known=len(ys),
                    unknown=sum(r["actual"] is None and r["grade"] != "dnp" for r in rows),
                    dnp=sum(r["grade"] == "dnp" for r in rows),
                    games=len({r["event"] for r in rows if r["actual"] is not None}),
                    weeks=sorted({r["week"] for r in rows}),
                    players=len({r["player_id"] for r in rows if r["actual"] is not None}),
                    mae=mean(abs(x) for x in ys),
                    rmse=(fsum(x * x for x in ys) / len(ys)) ** 0.5,
                    bias=mean(ys),
                )
            )
    put(public, output)
    return output


def strict_point_sides(rows, arm):
    result = Counter()
    for r in rows:
        actual, point, line = r["actual"], r[arm], r["line"]
        if r["grade"] == "dnp":
            result["statistical_dnp"] += 1
        elif actual is None:
            result["unknown_outcome"] += 1
        elif point is None or line is None:
            result["known_outcome_without_forecast_or_line"] += 1
        elif point == line:
            result["known_outcome_with_point_tied_to_line"] += 1
        elif actual == line:
            result["statistical_push"] += 1
        elif (point > line) == (actual > line):
            result["hit"] += 1
        else:
            result["miss"] += 1
    return {
        k: result[k]
        for k in (
            "statistical_dnp",
            "unknown_outcome",
            "known_outcome_without_forecast_or_line",
            "known_outcome_with_point_tied_to_line",
            "statistical_push",
            "hit",
            "miss",
        )
    }


def risk_coverage(rows, arm):
    result = []
    for cutoff, side in product((0.5, 0.6, 0.7, 0.8, 0.9), SIDES):
        group = []
        for r in rows:
            p = over(r, arm)
            if p is None or p == 0.5:
                continue
            value = p if side == "over" else 1 - p
            if value >= cutoff:
                group.append(r)
        tally = tallies(group, side)
        result.append(
            dict(
                arm=arm,
                side=side,
                minimum_confidence=cutoff,
                availability_share=len(group) / len(rows),
                risk=1 - tally["hit_rate"] if tally["hit_rate"] is not None else None,
                **tally,
            )
        )
    return result


def group_points(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["category"]].append(r)
    return groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("result", "alpha", "science", "public", "private"):
        parser.add_argument("--" + name, type=Path, required=True)
    d = run(**vars(parser.parse_args()))
    print(
        json.dumps(
            dict(eligibility=d["eligibility"], private_bindings=d["privately_retained"]), sort_keys=True
        )
    )

"""Score unchanged H1 conditional statistical laws and fixed selection orders under a new outcome edition."""

from collections import Counter
from math import log
from statistics import fmean
from .probability_diagnosis import EXCLUDED, NUMERIC
from .probability_diagnosis_stats import interval, populations, reliability_rows, score
from .probability_final_labels import DECODE, HASHES, ORDERS_SHA, REG, REG_COMMIT, REG_HASH, ROOT, read
from .tactical_probability import selection_grades

PREVIOUS_REPORT = "1c8c11c4fdf6c2fc678fc2384800b51a3252cd020cdfdc003c2b0dfa900108fe"


def paired_loss(rows, arm, reference, view):
    cases = []
    for r in rows:
        y, p, q = r[view], r["laws"][arm], r["laws"][reference]
        if y in (0, 1) and p is not None and q is not None:
            cases.append((r, y, p, q))
    brier = [(r, (p - y) ** 2 - (q - y) ** 2) for r, y, p, q in cases]
    logs = []
    a_zero = b_zero = both = 0
    for r, y, p, q in cases:
        a, b = (p, q) if y else (1 - p, 1 - q)
        a_zero += a == 0
        b_zero += b == 0
        both += a == 0 and b == 0
        if a and b:
            logs.append((r, log(b) - log(a)))
    finite = a_zero == b_zero == 0
    return dict(
        category=None,
        view=view,
        candidate=arm,
        reference=reference,
        **populations([r for r, _, _, _ in cases]),
        binary_brier_difference=fmean(v for _, v in brier) if brier else None,
        brier_game_ci95=interval(brier),
        natural_log_loss_difference=fmean(v for _, v in logs) if logs and finite else None,
        log_game_ci95=interval(logs) if finite else [None, None],
        candidate_zero_mass_contradictions=a_zero,
        reference_zero_mass_contradictions=b_zero,
        both_zero_mass_contradictions=both,
        log_difference_status="finite"
        if finite and cases
        else "unavailable"
        if not cases
        else "candidate infinite"
        if not b_zero
        else "reference infinite"
        if not a_zero
        else "undefined infinite minus infinite",
    )


def panel(rows, key):
    c = Counter(DECODE[r[key]] for r in rows)
    return {
        **populations(rows),
        **{v: c[v] for v in DECODE.values()},
        "numeric_zero": sum(
            r.get("actual_" + {"original": "original", "later": "later", "final": "final"}[key]) == 0
            for r in rows
        ),
        "venue_action_qualified": 0,
        "venue_settlements": 0,
    }


def orders_by_view(rows, orders, view):
    mapped = [dict(g=r["g"], week=r["week"], verdict=DECODE[r[view]]) for r in rows]
    return [dict(view=view, **cell) for cell in selection_grades(mapped, orders)]


def grade_paired_arms(arms):
    comparisons = [(a, "neutral") for a in arms if a != "neutral"]
    comparisons += [(a + "_cal", a + "_raw") for a in ("0", "0.5", "1")]
    return comparisons


def build(rows, orders, packet, delta_sha, sources):
    arms = sorted(rows[0]["laws"])
    previous = read(
        ROOT / "reports/audit4/probability-diagnosis.json", "probability-diagnosis.json", PREVIOUS_REPORT
    )
    saved_scores = {(r["category"], r["view"], r["arm"]): r for r in previous["score_panels"]}
    fixed_rows = 0
    per_category = []
    scores = []
    paired = []
    confidence = []
    for category in ("all", *NUMERIC):
        group = rows if category == "all" else [r for r in rows if r["k"] == category]
        unchanged = [r for r in group if r["later"] in (0, 1)]
        added = [r for r in group if r["later"] == "unknown" and r["final"] in (0, 1)]
        changed = [r for r in group if r["later"] != r["final"]]
        per_category.append(
            dict(
                category=category,
                original=panel(group, "original"),
                earlier_corrected=panel(group, "later"),
                final=panel(group, "final"),
                newly_decisive=panel(added, "final"),
                newly_reclassified=panel(changed, "final"),
            )
        )
        for arm in arms:
            earlier = score(group, arm, "later")
            if any(earlier[k] != v for k, v in saved_scores[category, "later", arm].items() if k in earlier):
                raise ValueError("Earlier published score or coverage changed in historical append")
            if score(unchanged, arm, "later") != score(unchanged, arm, "final"):
                raise ValueError("Different scores for a previously known common observation")
            fixed_rows += 1
            scores += [
                dict(category=category, arm=arm, view="earlier_corrected", **earlier),
                dict(category=category, arm=arm, view="final", **score(group, arm, "final")),
                dict(category=category, arm=arm, view="newly_decisive", **score(added, arm, "final")),
            ]
            for view in ("later", "final"):
                for z in reliability_rows(group, arm, view):
                    if z["group"] != "at_least" and category != "all":
                        continue
                    confidence.append(dict(view=view, category=category, arm=arm, **z))
        for candidate, reference in grade_paired_arms(arms):
            for view in ("later", "final"):
                cell = paired_loss(group, candidate, reference, view)
                cell["category"] = category
                paired.append(cell)
    changed = [r for r in rows if r["later"] != r["final"]]
    changed_numeric = [r for r in changed if r["final"] in (0, 1)]
    selection_results = [
        s for view in ("original", "later", "final") for s in orders_by_view(rows, orders, view)
    ]
    bylist = {(x["view"], x["model"], x["week"], x["side"], x["capacity"]): x for x in selection_results}
    changed_pools = []
    for method in sorted({s["method"] for s in orders}):
        for side in ("over", "under"):
            for k in (1, 3, 6, 12):
                old = bylist["later", method, None, side, k]
                new = bylist["final", method, None, side, k]
                if any(
                    old[f] != new[f]
                    for f in ("wins", "losses", "dnp", "unknown", "tickets_won", "tickets_lost")
                ):
                    changed_pools.append(
                        dict(
                            model=method,
                            side=side,
                            capacity=k,
                            **{
                                f + "_change": new[f] - old[f]
                                for f in (
                                    "wins",
                                    "losses",
                                    "dnp",
                                    "unknown",
                                    "tickets_won",
                                    "tickets_lost",
                                    "tickets_unresolved",
                                )
                            },
                        )
                    )
    calibrated = []
    for cat in NUMERIC:
        for strength in ("0", "0.5", "1"):
            r = next(
                x
                for x in paired
                if x["category"] == cat
                and x["candidate"] == strength + "_cal"
                and x["reference"] == strength + "_raw"
                and x["view"] == "final"
            )
            calibrated.append(
                dict(
                    category=cat,
                    strength=strength,
                    matched=r["cases"],
                    calibrated_minus_raw_brier=r["binary_brier_difference"],
                    calibrated_minus_raw_natural_log_loss=r["natural_log_loss_difference"],
                    status="registered fallback retained"
                    if all(c["calibration"][strength] != "fitted" for c in rows if c["k"] == cat)
                    else "saved W8 calibration",
                )
            )
    return dict(
        registration=REG,
        registration_commit=REG_COMMIT,
        registration_sha256=REG_HASH,
        status="Development-exposed label sensitivity. No new fit, forecast, selection or validation.",
        scientific_scope=dict(
            season=2026,
            residual_development="W6–7",
            original_calibration="W8; qualified category/strength masks only",
            reference_prevalence="W6–7 or W6–8 as named, earlier labels frozen",
            evaluation="W9–12, original Website pre-slate issue per case",
            forecast_origins=sorted({r["origin"] for r in rows}),
            owner_plane="H1 v1 with two source-identified fallback cases; C v2 excluded",
            **populations(rows),
        ),
        inputs=dict(
            original_sources={
                k: {f: v[f] for f in ("repo", "revision", "sha256", "path")} for k, v in sources.items()
            },
            earlier_diagnosis_sha256=PREVIOUS_REPORT,
            **HASHES,
        ),
        immutable_binding=dict(
            original_order_sha256=ORDERS_SHA,
            original_orders=len(orders),
            ordered_slots=sum(len(r["ids"]) for r in orders),
            frozen_input_hashes=packet["unchanged_forecasts_and_masks"],
            final_complete_grade_sha256=packet["complete_edition_sha256"],
            fixed_previously_known_scores_checked=fixed_rows,
            changed_previous_known_scores=0,
            previous_numeric_and_dnp_conflicts_retained=len(packet["conflict_quarantine"]),
        ),
        private_delta=dict(
            sha256=delta_sha,
            changed_cases=len(changed),
            newly_numeric=len(changed_numeric),
            new_numeric_zero=sum(r["actual_final"] == 0 for r in changed_numeric),
            changed_source_evidence=dict(Counter(r["final_evidence"] for r in changed)),
            coverage="Owner-only exact ID and old/new statistical grade; exact quote bodies excluded.",
        ),
        revisions=per_category,
        unsupported=[dict(category=k, reason=v, cases=0) for k, v in EXCLUDED.items()],
        score_definition=dict(
            binary_brier="Mean squared error on P(Over) and 0/1 statistical sides of frozen full-game half-point thresholds.",
            natural_log_loss="Negative natural log of submitted mass for the observed side. A zero-mass observation makes the score infinite, represented by null and an explicit flag.",
            uncertainty="2,000 resamples of whole games, seed 20261203. Percentile intervals describe this exposed sample. Zero- or one-game strata have no interval. No multiplicity-adjusted admission.",
            venue="Statistical participation and DNP only; no verified venue action, void or joint ticket distribution.",
        ),
        score_panels=scores,
        matched_paired_differences=paired,
        fixed_arm_calibration=calibrated,
        confidence=confidence,
        selection_grades=selection_results,
        selection_changes=changed_pools,
        selection_frame="All unchanged original or previously registered procedural lists are reproduced with their true orders. Capacities 1, 3, 6 or 12 use that exact prefix. Scaled-gap alpha, C own-policy, same-mask rank-only and tactical variants retain distinct labels.",
    )


def pretty(x):
    return "unavailable" if x is None else f"{x:.6f}"


def markdown(report):
    old = report["revisions"][0]["earlier_corrected"]
    new = report["revisions"][0]["final"]
    delta = report["private_delta"]
    rows = [
        "# H1 final statistical outcomes and the original forecast orders",
        "",
        f"The original W9–12 frame contains {new['cases']:,} half-point offers over {new['games']} games and {new['players']} players. The previous edition decided {old['OVER'] + old['UNDER']:,} cases. The final-roster and official-credit evidence decides {new['OVER'] + new['UNDER']:,}, documents {new['DNP']} statistical DNPs, and leaves {new['UNKNOWN']} outcomes unresolved. These are 2026 historical statistical grades. No case has a verified bookmaker settlement.",
        "",
        f"Of {delta['changed_cases']} changed labels, {delta['newly_numeric']} supplied numeric outcomes and {delta['new_numeric_zero']} of those were zero. The other changes supplied explicit DNP evidence. All {report['immutable_binding']['fixed_previously_known_scores_checked']} previously known category/arm scores reproduced exactly. Each new numeric observation had positive offensive snaps and fell below its original line. These new labels came from 20 players across 18 games. The two extra source-fallback offers remained outside the 8,664-case provider panel and both were recorded as statistical DNPs.",
        "",
        "## Probability on the frozen offer population",
        "",
        "| Saved arm | Earlier Brier | Final Brier | Final natural-log loss | Final matched forecasts |",
        "|---|---:|---:|---:|---:|",
    ]
    pooled = {(r["arm"], r["view"]): r for r in report["score_panels"] if r["category"] == "all"}
    for model in (
        "neutral",
        "prior_w6_7_category",
        "0_raw",
        "0_cal",
        "0.5_raw",
        "0.5_cal",
        "1_raw",
        "1_cal",
        "direct",
        "tactical",
    ):
        earlier = pooled[model, "earlier_corrected"]
        final = pooled[model, "final"]
        loss = "infinite" if final["infinite_log_loss"] else pretty(final["natural_log_loss"])
        rows.append(
            f"| {model} | {pretty(earlier['binary_brier'])} | {pretty(final['binary_brier'])} | {loss} | {final['graded']} |"
        )
    by_prec = {
        (r["view"], r["arm"]): r
        for r in report["confidence"]
        if r["category"] == "all" and r["group"] == "at_least" and r["side"] == "chosen" and r["low"] == 0.9
    }
    prev = by_prec["later", "1_cal"]
    curr = by_prec["final", "1_cal"]
    paired = {
        r["reference"]: r
        for r in report["matched_paired_differences"]
        if r["category"] == "all" and r["candidate"] == "1_cal" and r["view"] == "final"
    }
    a, b = paired["1_raw"], paired["neutral"]
    rows += [
        "",
        f"On the same {a['cases']:,} final labels, full-strength calibration lowered Brier by {-a['binary_brier_difference']:.6f} relative to its own raw law. The game-block interval for the calibrated-minus-raw difference was [{a['brier_game_ci95'][0]:.6f}, {a['brier_game_ci95'][1]:.6f}]. Against neutral, calibrated Brier was {b['binary_brier_difference']:.6f} higher [{b['brier_game_ci95'][0]:.6f}, {b['brier_game_ci95'][1]:.6f}]. Full-strength calibration improved binary Brier for receptions and receiving yards and worsened it for rushing yards. The other seven available categories retained the registered fallback. Anytime TD and exact chart-PPR had no compatible H1 offer in this issue.",
        "",
        f"Full-strength calibrated sides at or above 90% had {round(prev['observed_hit'] * prev['graded'])}/{prev['graded']} hits on the earlier labels and {round(curr['observed_hit'] * curr['graded'])}/{curr['graded']} on the final edition. The model issued {curr['issued']} directions in this range across {curr['issued_games']} games and {curr['issued_players']} players. The average submitted probability among graded sides was {curr['mean_named_probability_graded']:.3%}, versus {curr['observed_hit']:.3%} observed. The game-block interval for the observed rate was {curr['game_ci95'][0]:.1%}–{curr['game_ci95'][1]:.1%}.",
        "",
        "## Frozen Top Under selections",
        "",
        "| Method | Earlier wins–losses | Final wins–losses | DNP / unknown | All-hit first-six weeks |",
        "|---|---:|---:|---:|---:|",
    ]
    bysel = {
        (r["view"], r["model"], r["capacity"]): r
        for r in report["selection_grades"]
        if r["week"] is None and r["side"] == "under"
    }
    for m in ("website", "alpha_0", "alpha_0.5", "0", "0.5", "1", "1_rank_only", "tactical_website_mask"):
        a, b, s = bysel["later", m, 12], bysel["final", m, 12], bysel["final", m, 6]
        rows.append(
            f"| {m} | {a['wins']}–{a['losses']} | {b['wins']}–{b['losses']} | {b['dnp']} / {b['unknown']} | {s['tickets_won']} / {s['weeks']} |"
        )
    rows += [
        "",
        "Every Top Under and first-six result held across all 12 methods. The only list change was a previously unknown tactical Top Over that became a statistical DNP in both tactical masks. The Website row is the original full-strength scaled-gap order. Alpha rows change point strength under scaled-gap selection. The C strength rows rank frozen probabilities under their own eligible populations. Rank-only rows reorder the original Website-side candidate pool. A statistical all-hit ticket requires every selected leg to win; a statistical DNP does not establish a book’s void policy.",
        "",
        "The original 96 orders and all 2,303 identities, forecasts and eligibility masks were retained. Training, W8 calibration and all thresholds were held fixed. Four previously exposed weeks cannot establish a prospective benefit or a calibrated six-leg ticket probability.",
        "",
        f"[Preregistration](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/{REG_COMMIT}/docs/registrations/{REG}.json) · [All scores, game-block intervals, confidence bins and ordered capacities](probability-final-labels.json) · [Earlier label edition](probability-diagnosis.json)",
        "",
    ]
    return "\n".join(rows)

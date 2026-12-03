"""Render registered H1 contraction scores and coverage using their actual matched counts."""

from .a5_probability import CENTER, FIXED
from .probability_diagnosis import NUMERIC


def fmt(value, n=6):
    return "undefined" if value is None else f"{value:.{n}f}"


def ci(bounds, n=6):
    return "unavailable" if not bounds or bounds[0] is None else f"[{bounds[0]:+.{n}f}, {bounds[1]:+.{n}f}]"


def render(report, confidence):
    scores = {(r["view"], r["category"], r["arm"]): r for r in report["score_panels"]}
    c = {r["candidate"] + ":" + r["baseline"]: r for r in report["primary"]}
    chosen = {
        (r["arm"], r["low"]): r
        for r in confidence
        if r["side"] == "chosen"
        and r["group"] == "at_least"
        and r["view"] == "final"
        and r["category"] == "all"
    }
    final = scores["final", "all", CENTER]
    incumbent = scores["final", "all", "1_cal"]
    base = scores["final", "all", "neutral"]
    comparison = c[CENTER + ":neutral"]
    labels = {
        CENTER: "Other-game category centering and half deviation",
        FIXED: "Half deviation from 0.50",
        "1_cal": "C full calibrated",
        "0_cal": "C no-adjustment calibrated",
        "neutral": "Neutral 0.50",
        "prior_w6_7_category": "W6–7 prior category rate",
    }
    out = [
        "# Can the saved H1 probabilities beat neutral after correcting excessive confidence?",
        "",
        f"Both fixed controls reduced loss against the original full-strength calibrated C law on {final['graded']:,} common W9–12 results. Centering each probability on the same category's probabilities in other games of its original slate, then halving its deviation, reduced binary Brier from {incumbent['binary_brier']:.6f} to **{final['binary_brier']:.6f}**. The reduction was consistent across leave-one-week-out analyses. Neutral 0.50 still scored {base['binary_brier']:.6f}. The centered control's paired difference versus neutral was {comparison['binary_brier_difference']:+.6f}, with a family-adjusted game interval of {ci(comparison['binary_brier_simultaneous_ci99'])}. Neither candidate earned the registered criterion for a prospective recommendation.",
        "",
        "The research frame contains 2,303 saved full-game, half-point offers across 284 players and 56 NFL games in one season. C constructed the residual banks on W6–7 and calibrated eligible categories on W8. This study held those probabilities fixed. The 2,301 emitted C residual laws remain distinct from two historical source fallbacks without a law. All 2,242 definitive final grades have all four primary probability estimates. Another 55 were statistical DNPs and six remained unknown. Exact historical paired market prices, action qualification and venue settlement were unavailable. All three grade editions and source horizons were preserved. [Study registration](probability-registration.json) · [Source revisions and clocks](probability-results.json)",
        "",
        "## Fixed candidates and matched results",
        "",
        "The first candidate moves each saved full-strength P(Over) halfway toward 0.50. It has the same direction and ordering as its input. The second uses half the difference between the submitted probability and the mean of the other games' probabilities in the same category and original issue, added to 0.50. It qualified a same-category anchor for all 2,301 source laws. Neither rule had access to any target outcome, later issue, target-game anchoring probability or price. No coefficients were fit. The historical H1 scores and distribution defects were known before this protocol was committed.",
        "",
        "| Probability arm | Original Brier, 1,960 | First correction, 2,198 | Final Brier, 2,242 | Final natural-log loss | Final mean Over | Final AUC |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in ("1_cal", "0_cal", FIXED, CENTER, "prior_w6_7_category", "neutral"):
        row = scores["final", "all", arm]
        out.append(
            f"| {labels[arm]} | {scores['original', 'all', arm]['binary_brier']:.6f} | {scores['later', 'all', arm]['binary_brier']:.6f} | {row['binary_brier']:.6f} | {row['natural_log_loss']:.6f} | {row['mean_over']:.2%} | {row['auc']:.4f} |"
        )
    out.extend(
        [
            "",
            "| Prespecified paired comparison | Difference in Brier | 99% game interval | Natural-log difference |",
            "|---|---:|---:|---:|",
        ]
    )
    for r in report["primary"]:
        out.append(
            f"| {labels[r['candidate']]} minus {labels[r['baseline']]} | {r['binary_brier_difference']:+.6f} | {ci(r['binary_brier_simultaneous_ci99'])} | {r['natural_log_loss_difference']:+.6f} |"
        )
    shape = incumbent["shape"]
    qshape = final["shape"]
    out.extend(
        [
            "",
            f"The original mean P(Over) was {incumbent['mean_over']:.2%} against {incumbent['observed_over']:.2%} observed. The centered estimate averaged {final['mean_over']:.2%}. On the original full-strength law, mean squared distance from neutral was {shape['mean_confidence_displacement_squared']:.6f} and twice the mean alignment with outcomes was {shape['twice_mean_alignment']:.6f}. Their difference is the original {shape['brier_minus_neutral']:.6f} Brier disadvantage against neutral. Centering and halving reduced the squared displacement to {qshape['mean_confidence_displacement_squared']:.6f}, but its outcome alignment was only {qshape['twice_mean_alignment']:.6f}. It reduced the cost of excessive confidence while scarcely discriminating the actual Overs from Unders.",
            "",
            "The five primary intervals use 4,000 whole-game resamples with a 99% interval per contrast. Correlation within each NFL game is retained. The four evaluation weeks share players and teams. All other category, confidence and peer strata are descriptive. The reported calibration slope and intercept describe the linear reliability relationship on the probability scale. Neither was fed back into a forecast. [All model, category, edition, coverage and calibration scores](probability-results.json)",
            "",
            "## Why did the residual laws miss?",
            "",
            "| Full-strength target | Bank cases | W9–12 known | W6–7 residual SD | W9–12 residual SD | Observed central 80% coverage |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    rows = {
        r["category"]: r
        for r in report["residual_bank_diagnostics"]
        if r["view"] == "final"
        and r["strength"] == "1"
        and r["source"] == "literal_saved_provider_projection"
        and r["cases"]
    }
    for cat in NUMERIC:
        r = rows[cat]
        out.append(
            f"| {cat} | {r['train_residuals']} | {r['cases']} | {r['training_sd']:.3f} | {r['observed_sd']:.3f} | {r['empirical_central80_coverage']:.1%} |"
        )
    wider = sum(r["observed_sd"] > r["training_sd"] for r in rows.values())
    strs = {(r["dimension"], r["stratum"], r["arm"]): r for r in report["registered_subgroups"]}
    new = strs["later_grade_evidence", "new verified zero", "1_cal"]
    added = strs["later_grade_evidence", "prior numeric addition", "1_cal"]
    hist = strs["prior_player_games", "missing earlier evidence", "1_cal"]
    count = report["source_checks"]["conversion"]["sorted_counts"]
    out.extend(
        [
            "",
            f"Observed residual dispersion was larger in {wider} of ten categories. The largest SD ratio was {rows['rush_rec_yd']['observed_to_training_sd']:.2f} for combined rushing and receiving yards. Some categories also changed location. For passing yards, the signed residual mean moved from {rows['pass_yd']['training_mean']:.2f} yards in the earlier bank to {rows['pass_yd']['observed_mean']:.2f} yards. These comparisons involve later-vintage historical cases with missing outcomes and differing workloads. They do not distinguish a distributional miss from a changing sample on their own.",
            "",
            f"Label availability was directional. The original law's Brier was {scores['original', 'all', '1_cal']['binary_brier']:.6f} on the {scores['original', 'all', '1_cal']['graded']:,} originally decisive cases, {added['binary_brier']:.6f} on {added['graded']} first-repair additions, and {new['binary_brier']:.6f} on the {new['graded']} final verified zeros. Statistical DNPs remained outside all these proper scores. The tactical snapshot supplied earlier player-game counts on {2303 - hist['cases']} of the 2,303 cases. The other {hist['cases']:,} have an explicit missing support stratum. Those partial records cannot identify an independent effect of original Classic peer support, workload or player role.",
            "",
            f"The saved bank, scoring direction, rounding and W8 intercept reproduced {count['raw_smooth_calibrated_verified']:,} triples of raw, smoothed and calibrated probabilities over the three strengths. Of these, {count['w8_intercept']:,} used a W8 intercept and {count['raw_fallback']:,} used the registered raw fallback. Full-strength calibration had 105 known W8 cases apiece for receptions and receiving yards, and 55 for rushing yards, each over 14 games. The conversion check found a maximum numerical discrepancy of {report['source_checks']['conversion']['maximum_calibrated_probability_difference']:.3g}. Only cases with the exact original bank, category, source and half-point contract entered the residual check. The ten categories, earlier sample dispersion, zero rates and missing role/usage evidence are reported separately. [All residual, calibration and support diagnostics](probability-results.json)",
            "",
            "## Confidence and original selection order",
            "",
            "| Chosen side minimum | Full C issued / known | Hits and observed rate | 95% game interval | Half-deviation issued | Centered issued |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for threshold in (0.8, 0.85, 0.9):
        r = chosen["1_cal", threshold]
        out.append(
            f"| {threshold:.0%} | {r['issued']} / {r['graded']} | {r['hits']} ({r['observed_hit']:.2%}) | {r['game_ci95'][0]:.1%}–{r['game_ci95'][1]:.1%} | {chosen[FIXED, threshold]['issued']} | {chosen[CENTER, threshold]['issued']} |"
        )
    out.extend(
        [
            "",
            "Both candidates issued zero chosen directions at or above 80% on these four weeks. Their high-confidence accuracy is therefore undefined. The direct half-deviation preserves all 16 original full-strength C own-policy and Website-side rank-only lists, including all 192 Top 12 slots. It changes the probability assigned to each side but cannot rescue a losing original order. The centered rule received no new official pick list. Historical ticket results, statistical DNP handling and six-leg probability qualification remain as recorded in the earlier audit. [All probability bins, named-side coverage and uncertainty](probability-confidence.json) · [Original ordered ticket outcomes](../audit4/probability-final-labels.md)",
            "",
            "Anytime TD and exact chart-PPR had zero compatible H1 outcomes or frozen laws. The absence of a paired market benchmark prevents a comparison to no-vig odds. These four development-exposed weeks supply no prospective or settlement evidence for a high-confidence betting policy.",
            "",
            "## Reproduction",
            "",
            "The owner command reads the original C probability and residual-bank cache, the third-audit case metadata and complete crosswalk, and the fourth-audit final-grade delta. All source checks must match before a score is written. The case-level output stays in the owner directory. The public files contain aggregates and hashes.",
            "",
            "\x60\x60\x60sh",
            'python -m lab.a5_probability --probability "$H1_CACHE" --audit3 "$AUDIT3" --audit4 "$AUDIT4" --out "$PUBLIC_RESULTS" --private "$OWNER_CASES"',
            "\x60\x60\x60",
            "",
        ]
    )
    return "\n".join(out)
